from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Literal

from anvesh.app.config.settings import Settings
from anvesh.app.models.research_result import ResearchResult
from anvesh.app.services.research.cache import ResearchCache
from anvesh.app.services.research.crossref_client import CrossrefClient
from anvesh.app.services.research.openalex_client import OpenAlexClient
from anvesh.app.services.research.query_expander import QueryExpander
from anvesh.app.services.research.reranker import Reranker
from anvesh.app.services.research.scopus_client import ScopusClient
from anvesh.app.services.research.search_stats import SearchStats
from anvesh.app.services.research.semantic_scholar_client import SemanticScholarClient
from anvesh.app.services.research.unpaywall_client import UnpaywallClient

logger = logging.getLogger(__name__)

SourceName = Literal["All Providers", "OpenAlex", "Crossref", "Semantic Scholar"]
SearchMode = Literal["standard", "deep", "maximum"]


DOI_REGEX = re.compile(
    r"(?:doi(?:\.org)?[:/\s]*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+[A-Za-z0-9])",
    re.IGNORECASE,
)

# Configurable search parameters
MINIMUM_RELEVANCE_SCORE = 0.70
MAX_CANDIDATES_PER_PROVIDER = 200
MAX_TOTAL_CANDIDATES = 500
MAX_EXPANDED_QUERIES = 4
RESULTS_PAGE_SIZE = 30

_MODE_LIMITS: dict[str, int] = {
    "standard": 60,
    "deep": 150,
    "maximum": 200,
}

_DOC_TYPE_PRIORITY: dict[str, int] = {
    "journal-article": 1,
    "review": 2,
    "conference-paper": 3,
    "book-chapter": 4,
    "preprint": 5,
    "other": 6,
    "": 7,
}


class ResearchService:
    """Deep scholarly discovery engine: OpenAlex + Crossref + Semantic Scholar + optional Scopus,
    Unpaywall OA enrichment, query expansion, deduplication, and optional OpenRouter reranking."""

    def __init__(self, settings: Settings):
        self.openalex = OpenAlexClient(email=settings.openalex_email)
        self.crossref = CrossrefClient(mailto=settings.crossref_mailto)
        self.semantic_scholar = SemanticScholarClient(api_key=settings.semantic_scholar_api_key)
        self.cache = ResearchCache()

        self.scopus = ScopusClient(
            api_key=settings.scopus_api_key,
            inst_token=settings.scopus_inst_token,
        )
        self.unpaywall = UnpaywallClient(
            email=settings.openalex_email or settings.crossref_mailto or "research@drishti.local"
        )

        openrouter_client = None
        if settings.openrouter_api_key:
            try:
                from anvesh.app.services.ai.openrouter_client import OpenRouterClient
                fallbacks = [m.strip() for m in settings.openrouter_fallback_models.split(",") if m.strip()]
                openrouter_client = OpenRouterClient(
                    api_key=settings.openrouter_api_key,
                    primary_model=settings.openrouter_primary_model,
                    fallback_models=fallbacks,
                )
            except Exception as exc:
                logger.warning("Could not initialize OpenRouterClient: %s", exc)

        self.query_expander = QueryExpander(openrouter_client=openrouter_client)
        self.reranker = Reranker(openrouter_client=openrouter_client, blend_weight=0.20)

    @staticmethod
    def extract_and_normalize_doi(text: str) -> str:
        """Extract canonical DOI from raw query or URL."""
        if not text:
            return ""
        clean = text.strip()
        # Direct regex match
        m = DOI_REGEX.search(clean)
        if m:
            doi = m.group(1).rstrip(".,;)>")
            return doi.strip().lower()
        if clean.lower().startswith("10.") and "/" in clean:
            return clean.strip().lower()
        return ""

    def search(
        self,
        query: str,
        source: SourceName = "All Providers",
        per_page: int = RESULTS_PAGE_SIZE,
        year_range: str = "",
        open_access_only: bool = False,
        author: str = "",
        topic: str = "",
        min_citations: int = 0,
        search_mode: SearchMode = "deep",
        doc_type_filter: str = "",
        access_filter: str = "",
        scopus_filter: str = "",
        progress_callback: Callable[[str], None] | None = None,
    ) -> tuple[list[ResearchResult], SearchStats]:
        """Deep scholarly search pipeline. Returns (results, SearchStats) tuple."""

        def _progress(msg: str) -> None:
            if progress_callback:
                try:
                    progress_callback(msg)
                except Exception:
                    pass

        clean_query = query.strip()
        if not clean_query and not author and not topic:
            return [], SearchStats()

        # DOI shortcut
        detected_doi = self.extract_and_normalize_doi(clean_query)
        if detected_doi and len(clean_query.split()) == 1:
            logger.info("Detected DOI '%s' â€” routing to DOI resolution", detected_doi)
            _progress("Resolving DOI...")
            results = self.resolve_doi(detected_doi)
            stats = SearchStats(
                sources_searched=["Crossref", "OpenAlex", "Semantic Scholar"],
                queries_used=1,
                total_candidates=len(results),
                after_deduplication=len(results),
                relevant_count=len(results),
                open_access_count=sum(1 for r in results if r.open_access_url or r.oa_repository_url),
                search_mode=search_mode,
                threshold_used=MINIMUM_RELEVANCE_SCORE,
            )
            return results, stats

        augmented_query = clean_query
        if author:
            augmented_query = f"{augmented_query} {author}".strip()
        if topic:
            augmented_query = f"{augmented_query} {topic}".strip()

        cache_key = f"v3|{search_mode}|{augmented_query}|{year_range}|{open_access_only}|{author}|{topic}|{min_citations}|{doc_type_filter}|{access_filter}|{scopus_filter}"
        cached = self.cache.get(cache_key, source)
        if cached is not None:
            logger.info("Cache hit for %s query: %s", source, augmented_query[:60])
            results_c = [self._dict_to_result(item) for item in cached]
            stats = SearchStats(
                sources_searched=[source],
                queries_used=0,
                total_candidates=len(results_c),
                after_deduplication=len(results_c),
                relevant_count=len(results_c),
                open_access_count=sum(1 for r in results_c if r.open_access_url or r.oa_repository_url),
                search_mode=search_mode,
                threshold_used=MINIMUM_RELEVANCE_SCORE,
            )
            return results_c, stats

        # Step 1: Query expansion
        _progress("Expanding query...")
        expansion = self.query_expander.expand(augmented_query)
        all_queries = ([expansion.original] + expansion.expanded)[:MAX_EXPANDED_QUERIES]
        logger.info("Query expansion: %d queries for '%s'", len(all_queries), augmented_query[:60])

        # Step 2: Provider candidate collection
        mode_limit = _MODE_LIMITS.get(search_mode, 150)
        per_query_limit = max(30, mode_limit // max(len(all_queries), 1))

        sources_searched: list[str] = []
        all_candidates: list[ResearchResult] = []

        if source == "All Providers":
            providers_to_search = ["OpenAlex", "Semantic Scholar", "Crossref"]
        else:
            providers_to_search = [source]

        def _fetch_provider(provider_name: str, q: str, limit: int) -> list[ResearchResult]:
            try:
                if provider_name == "OpenAlex":
                    return self.openalex.search_deep(
                        q, max_candidates=limit,
                        year_range=year_range, open_access_only=open_access_only,
                    )
                elif provider_name == "Semantic Scholar":
                    return self.semantic_scholar.search_deep(
                        q, max_candidates=limit,
                        year_range=year_range, open_access_pdf_only=open_access_only,
                    )
                elif provider_name == "Crossref":
                    return self.crossref.search_deep(q, max_candidates=limit)
            except Exception as exc:
                logger.warning("%s search error for '%s': %s", provider_name, q[:40], exc)
            return []

        for provider_name in providers_to_search:
            if len(all_candidates) >= MAX_TOTAL_CANDIDATES:
                break
            _progress(f"Searching {provider_name}...")
            provider_candidates: list[ResearchResult] = []
            for q in all_queries:
                if len(provider_candidates) >= mode_limit:
                    break
                provider_candidates.extend(_fetch_provider(provider_name, q, per_query_limit))
            all_candidates.extend(provider_candidates[:mode_limit])
            if provider_name not in sources_searched and provider_candidates:
                sources_searched.append(provider_name)

        total_candidates = len(all_candidates)
        logger.info("Total raw candidates: %d", total_candidates)

        # Step 3: Deduplication + fusion
        _progress("Deduplicating and merging metadata...")
        fused_results = self._deduplicate_and_fuse(all_candidates)
        after_dedup = len(fused_results)

        # Step 4: OA enrichment
        _progress("Enriching open access information...")
        fused_results = self._enrich_oa(fused_results)

        # Step 5: Scopus enrichment
        scopus_verified_count = 0
        if self.scopus.is_configured():
            _progress("Verifying Scopus indexing...")
            fused_results, scopus_verified_count = self._enrich_scopus(fused_results)
        else:
            fused_results = [self._set_scopus_unverified(r) for r in fused_results]

        # Step 6: Relevance scoring
        _progress("Calculating relevance scores...")
        scored: list[ResearchResult] = []
        for r in fused_results:
            score = self._calculate_relevance_score_v2(clean_query, all_queries[1:], r)
            scored.append(self._replace_score(r, score))

        # Step 7: Optional reranking (maximum mode)
        if search_mode == "maximum":
            _progress("AI reranking (Maximum Discovery mode)...")
            try:
                top = scored[:80]
                paper_dicts = [
                    {"id": r.external_id or r.openalex_id or r.semantic_scholar_id or r.title,
                     "title": r.title, "abstract": r.abstract, "venue": r.journal, "year": r.year}
                    for r in top
                ]
                llm_scores = self.reranker.rerank(clean_query, paper_dicts)
                if llm_scores:
                    reranked = []
                    for r in top:
                        rid = r.external_id or r.openalex_id or r.semantic_scholar_id or r.title
                        blended = self.reranker.blend_score(r.relevance_score, llm_scores.get(rid))
                        reranked.append(self._replace_score(r, blended))
                    scored = reranked + scored[80:]
            except Exception as exc:
                logger.warning("Reranking failed (continuing without): %s", exc)

        # Step 8: Apply filters
        filtered = self._apply_all_filters(
            scored,
            year_range=year_range,
            open_access_only=open_access_only,
            author_filter=author,
            topic_filter=topic,
            min_citations=min_citations,
            doc_type_filter=doc_type_filter,
            access_filter=access_filter,
            scopus_filter=scopus_filter,
        )

        # Step 9: Threshold + sort
        relevant = [r for r in filtered if r.relevance_score >= MINIMUM_RELEVANCE_SCORE]
        irrelevant = [r for r in filtered if r.relevance_score < MINIMUM_RELEVANCE_SCORE]

        def _sort_key(r: ResearchResult):
            return (
                0 if r.scopus_indexed == "Verified" else 1,
                _DOC_TYPE_PRIORITY.get(r.doc_type, 6),
                -r.relevance_score,
            )

        relevant.sort(key=_sort_key)

        relevant_count = len(relevant)
        oa_count = sum(1 for r in relevant if r.open_access_url or r.oa_repository_url)

        logger.info(
            "Search complete: %d -> %d deduped -> %d relevant (>=%.0f%%) | %d OA | %d Scopus",
            total_candidates, after_dedup, relevant_count,
            MINIMUM_RELEVANCE_SCORE * 100, oa_count, scopus_verified_count,
        )
        _progress("Search complete.")

        stats = SearchStats(
            sources_searched=sources_searched,
            queries_used=len(all_queries),
            total_candidates=total_candidates,
            after_deduplication=after_dedup,
            relevant_count=relevant_count,
            open_access_count=oa_count,
            scopus_verified_count=scopus_verified_count,
            search_mode=search_mode,
            threshold_used=MINIMUM_RELEVANCE_SCORE,
        )

        final_results = relevant if relevant else irrelevant[:10]

        if final_results:
            self.cache.put(cache_key, source, [r.to_dict() for r in final_results])

        return final_results, stats

    def resolve_doi(self, raw_doi: str) -> list[ResearchResult]:
        """Direct DOI resolution across Crossref, OpenAlex, and Semantic Scholar."""
        doi = self.extract_and_normalize_doi(raw_doi)
        if not doi:
            return []

        cache_key = f"doi:{doi}"
        cached = self.cache.get(cache_key, "All Providers")
        if cached is not None:
            return [self._dict_to_result(item) for item in cached]

        cr_res: ResearchResult | None = None
        oa_res: ResearchResult | None = None
        s2_res: ResearchResult | None = None

        try:
            cr_res = self.crossref.get_work_by_doi(doi)
        except Exception as exc:
            logger.debug("Crossref lookup failed for DOI %s: %s", doi, exc)

        try:
            oa_res = self.openalex.get_work_by_doi(doi)
        except Exception as exc:
            logger.debug("OpenAlex lookup failed for DOI %s: %s", doi, exc)

        try:
            s2_res = self.semantic_scholar.get_paper_by_id(f"DOI:{doi}")
        except Exception as exc:
            logger.debug("Semantic Scholar lookup failed for DOI %s: %s", doi, exc)

        if not s2_res and ("arxiv" in doi or "10.48550" in doi):
            arxiv_id = ""
            if "arxiv." in doi:
                arxiv_id = doi.split("arxiv.")[-1].strip()
            elif "10.48550/" in doi:
                arxiv_id = doi.split("10.48550/")[-1].replace("arxiv.", "").strip()
            if arxiv_id:
                try:
                    s2_res = self.semantic_scholar.get_paper_by_id(f"ARXIV:{arxiv_id}")
                except Exception as exc:
                    logger.debug("Semantic Scholar arXiv lookup failed: %s", exc)

        available_records = [r for r in (cr_res, oa_res, s2_res) if r is not None]

        if not available_records:
            try:
                r_list = self.openalex.search_deep(raw_doi, max_candidates=1)
                if r_list:
                    available_records.append(r_list[0])
            except Exception:
                pass
            try:
                r_list = self.semantic_scholar.search_deep(raw_doi, max_candidates=1)
                if r_list:
                    available_records.append(r_list[0])
            except Exception:
                pass

        if not available_records:
            return []

        fused = self._fuse_cluster(f"doi:{doi}", available_records)
        self.cache.put(cache_key, "All Providers", [fused.to_dict()])
        return [fused]

    def get_related_research(self, doi: str = "", title: str = "", s2_id: str = "") -> list[dict[str, Any]]:
        """Fetch related papers via Semantic Scholar citations/references."""
        related: list[dict[str, Any]] = []
        target_id = s2_id or (f"DOI:{doi}" if doi else "")

        if target_id:
            try:
                for item in self.semantic_scholar.get_citations(target_id, limit=12):
                    item["relationship"] = "Cited By"
                    related.append(item)
            except Exception as exc:
                logger.debug("Failed to fetch citations: %s", exc)
            try:
                for item in self.semantic_scholar.get_references(target_id, limit=12):
                    item["relationship"] = "References"
                    related.append(item)
            except Exception as exc:
                logger.debug("Failed to fetch references: %s", exc)

        if not related and title:
            try:
                for r in self.semantic_scholar.search_deep(title, max_candidates=6):
                    if r.title.lower() != title.lower():
                        related.append({
                            "id": r.external_id,
                            "title": r.title,
                            "authors": r.authors,
                            "year": r.year,
                            "venue": r.journal,
                            "citation_count": r.cited_by_count or 0,
                            "relationship": "Related Topic",
                            "doi": r.doi,
                            "open_access_url": r.open_access_url,
                        })
            except Exception:
                pass

        return related

    # â”€â”€ Deduplication + Fusion â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _deduplicate_and_fuse(self, records: list[ResearchResult]) -> list[ResearchResult]:
        clusters: dict[str, list[ResearchResult]] = defaultdict(list)
        for r in records:
            clusters[self._dedup_key(r)].append(r)
        return [
            cluster[0] if len(cluster) == 1 else self._fuse_cluster(key, cluster)
            for key, cluster in clusters.items()
        ]

    @staticmethod
    def _dedup_key(r: ResearchResult) -> str:
        if r.canonical_doi:
            return f"doi:{r.canonical_doi}"
        norm_title = re.sub(r"\W+", "", r.title.lower())[:60]
        first_author = ""
        if r.authors:
            parts = r.authors[0].split()
            first_author = re.sub(r"\W+", "", parts[-1].lower()) if parts else ""
        return f"title:{norm_title}:{first_author}:{r.year or ''}"

    @staticmethod
    def _fuse_cluster(key: str, cluster: list[ResearchResult]) -> ResearchResult:
        """Merge multiple provider records into the richest single record."""
        sources = sorted({s for r in cluster for s in (r.sources or ([r.source] if r.source else []))})
        affs = list({a for r in cluster for a in r.author_affiliations})
        concepts: list[str] = []
        for r in cluster:
            for c in r.concepts:
                if c not in concepts:
                    concepts.append(c)

        def _best(*vals: str) -> str:
            return next((v for v in vals if v), "")

        def _longest(*vals) -> str:
            return max((v for v in vals if v), key=len, default="")

        title = _longest(*(r.title for r in cluster)) or "Untitled"
        authors = max((r.authors for r in cluster if r.authors), key=len, default=[])
        abstract = _longest(*(r.abstract for r in cluster))
        journal = _best(*(r.journal for r in cluster))
        publisher = _best(*(r.publisher for r in cluster))
        doi = _best(*(r.doi for r in cluster))
        issn = _best(*(r.issn for r in cluster))
        year = next((r.year for r in cluster if r.year), None)
        pub_date = _best(*(r.publication_date for r in cluster))
        volume = _best(*(r.volume for r in cluster))
        issue = _best(*(r.issue for r in cluster))
        pages = _best(*(r.pages for r in cluster))
        cited_by = max((r.cited_by_count or 0 for r in cluster), default=0)
        ref_count = max((r.reference_count or 0 for r in cluster), default=0)
        tldr = _best(*(r.tldr for r in cluster))
        subtitle = _best(*(r.subtitle for r in cluster))
        article_number = _best(*(r.article_number for r in cluster))
        isbn = _best(*(r.isbn for r in cluster))
        doc_type = _best(*(r.doc_type for r in cluster))

        oa_url = next((r.open_access_url for r in cluster if r.open_access_url), None)
        oa_repo = next((r.oa_repository_url for r in cluster if r.oa_repository_url), None)
        oa_src_type = _best(*(r.open_access_source_type for r in cluster))
        oa_label = _best(*(r.oa_label for r in cluster))
        oa_status = "Open Access" if (oa_url or oa_repo) else _best(*(r.open_access_status for r in cluster))

        openalex_id = _best(*(r.openalex_id for r in cluster))
        s2_id = _best(*(r.semantic_scholar_id for r in cluster))
        arxiv_id = _best(*(r.arxiv_id for r in cluster))
        pubmed_id = _best(*(r.pubmed_id for r in cluster))
        crossref_id = _best(*(r.crossref_id for r in cluster))
        external_id = openalex_id or s2_id or doi
        source_url = _best(*(r.source_url for r in cluster))

        prov: dict[str, Any] = {}
        for r in cluster:
            for k, v in r.field_provenance.items():
                if k not in prov:
                    prov[k] = v

        return ResearchResult(
            title=title,
            subtitle=subtitle,
            authors=authors,
            author_affiliations=affs[:6],
            year=year,
            publication_date=pub_date,
            journal=journal,
            publisher=publisher,
            volume=volume,
            issue=issue,
            pages=pages,
            article_number=article_number,
            doi=doi,
            isbn=isbn,
            issn=issn,
            abstract=abstract,
            concepts=concepts[:12],
            cited_by_count=cited_by,
            reference_count=ref_count,
            open_access_status=oa_status or "Access Status Unknown",
            open_access_url=oa_url,
            open_access_source_type=oa_src_type,
            oa_label=oa_label,
            oa_repository_url=oa_repo,
            doc_type=doc_type,
            external_id=external_id,
            openalex_id=openalex_id,
            semantic_scholar_id=s2_id,
            crossref_id=crossref_id,
            arxiv_id=arxiv_id,
            pubmed_id=pubmed_id,
            source=" + ".join(sources),
            sources=sources,
            source_url=source_url,
            tldr=tldr,
            relevance_score=0.0,
            field_provenance=prov,
        )

    # â”€â”€ OA enrichment â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _enrich_oa(self, results: list[ResearchResult]) -> list[ResearchResult]:
        """Query Unpaywall for papers with DOI but no confirmed OA URL."""
        dois_to_check = [
            r.canonical_doi for r in results
            if r.canonical_doi and not r.open_access_url and not r.oa_repository_url
        ]
        if not dois_to_check:
            return results

        oa_map = self.unpaywall.lookup_batch(dois_to_check, max_lookups=40)
        enriched = []
        for r in results:
            doi = r.canonical_doi
            if doi and doi in oa_map:
                info = oa_map[doi]
                oa_url = info.best_oa_url if not r.open_access_url else r.open_access_url
                repo_url = info.repository_url if not r.oa_repository_url else r.oa_repository_url
                oa_label = info.oa_label if (not r.oa_label or r.oa_label == "Paywalled") else r.oa_label
                oa_status = "Open Access" if info.is_oa else r.open_access_status
                enriched.append(self._replace_oa(r,
                    open_access_url=oa_url or r.open_access_url,
                    oa_repository_url=repo_url or r.oa_repository_url,
                    oa_label=oa_label,
                    open_access_status=oa_status,
                    open_access_source_type=r.open_access_source_type or "Unpaywall",
                ))
            else:
                enriched.append(r)
        return enriched

    # â”€â”€ Scopus enrichment â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _enrich_scopus(self, results: list[ResearchResult]) -> tuple[list[ResearchResult], int]:
        verified_count = 0
        enriched = []
        for r in results:
            doi = r.canonical_doi
            if doi:
                scopus_data = self.scopus.verify_doi(doi)
                if scopus_data:
                    verified_count += 1
                    enriched.append(self._replace_scopus(r,
                        scopus_id=scopus_data.get("scopus_id", ""),
                        scopus_indexed="Verified",
                        issn=r.issn or scopus_data.get("issn", ""),
                        journal=r.journal or scopus_data.get("source_title", ""),
                    ))
                    continue
            enriched.append(self._set_scopus_unverified(r))
        return enriched, verified_count

    @staticmethod
    def _set_scopus_unverified(r: ResearchResult) -> ResearchResult:
        if r.scopus_indexed:
            return r
        return ResearchResult(
            title=r.title, subtitle=r.subtitle, authors=r.authors,
            author_affiliations=r.author_affiliations, year=r.year,
            publication_date=r.publication_date, journal=r.journal,
            publisher=r.publisher, volume=r.volume, issue=r.issue,
            pages=r.pages, article_number=r.article_number, doi=r.doi,
            isbn=r.isbn, issn=r.issn, abstract=r.abstract,
            concepts=r.concepts, cited_by_count=r.cited_by_count,
            reference_count=r.reference_count,
            open_access_status=r.open_access_status,
            open_access_url=r.open_access_url,
            open_access_source_type=r.open_access_source_type,
            oa_label=r.oa_label, oa_repository_url=r.oa_repository_url,
            doc_type=r.doc_type, scopus_id=r.scopus_id,
            scopus_indexed="Not verified",
            external_id=r.external_id, openalex_id=r.openalex_id,
            semantic_scholar_id=r.semantic_scholar_id,
            crossref_id=r.crossref_id, arxiv_id=r.arxiv_id,
            pubmed_id=r.pubmed_id, source=r.source, sources=r.sources,
            source_url=r.source_url, tldr=r.tldr,
            relevance_score=r.relevance_score,
            field_provenance=r.field_provenance,
        )

    @staticmethod
    def _replace_scopus(
        r: ResearchResult,
        scopus_id: str = "",
        scopus_indexed: str = "",
        issn: str = "",
        journal: str = "",
    ) -> ResearchResult:
        return ResearchResult(
            title=r.title, subtitle=r.subtitle, authors=r.authors,
            author_affiliations=r.author_affiliations, year=r.year,
            publication_date=r.publication_date, journal=journal or r.journal,
            publisher=r.publisher, volume=r.volume, issue=r.issue,
            pages=r.pages, article_number=r.article_number, doi=r.doi,
            isbn=r.isbn, issn=issn or r.issn, abstract=r.abstract,
            concepts=r.concepts, cited_by_count=r.cited_by_count,
            reference_count=r.reference_count,
            open_access_status=r.open_access_status,
            open_access_url=r.open_access_url,
            open_access_source_type=r.open_access_source_type,
            oa_label=r.oa_label, oa_repository_url=r.oa_repository_url,
            doc_type=r.doc_type,
            scopus_id=scopus_id or r.scopus_id,
            scopus_indexed=scopus_indexed or r.scopus_indexed,
            external_id=r.external_id, openalex_id=r.openalex_id,
            semantic_scholar_id=r.semantic_scholar_id,
            crossref_id=r.crossref_id, arxiv_id=r.arxiv_id,
            pubmed_id=r.pubmed_id, source=r.source, sources=r.sources,
            source_url=r.source_url, tldr=r.tldr,
            relevance_score=r.relevance_score,
            field_provenance=r.field_provenance,
        )

    @staticmethod
    def _replace_oa(
        r: ResearchResult,
        open_access_url: str | None = None,
        oa_repository_url: str | None = None,
        oa_label: str = "",
        open_access_status: str = "",
        open_access_source_type: str = "",
    ) -> ResearchResult:
        return ResearchResult(
            title=r.title, subtitle=r.subtitle, authors=r.authors,
            author_affiliations=r.author_affiliations, year=r.year,
            publication_date=r.publication_date, journal=r.journal,
            publisher=r.publisher, volume=r.volume, issue=r.issue,
            pages=r.pages, article_number=r.article_number, doi=r.doi,
            isbn=r.isbn, issn=r.issn, abstract=r.abstract,
            concepts=r.concepts, cited_by_count=r.cited_by_count,
            reference_count=r.reference_count,
            open_access_status=open_access_status or r.open_access_status,
            open_access_url=open_access_url if open_access_url is not None else r.open_access_url,
            open_access_source_type=open_access_source_type or r.open_access_source_type,
            oa_label=oa_label or r.oa_label,
            oa_repository_url=oa_repository_url if oa_repository_url is not None else r.oa_repository_url,
            doc_type=r.doc_type, scopus_id=r.scopus_id,
            scopus_indexed=r.scopus_indexed,
            external_id=r.external_id, openalex_id=r.openalex_id,
            semantic_scholar_id=r.semantic_scholar_id,
            crossref_id=r.crossref_id, arxiv_id=r.arxiv_id,
            pubmed_id=r.pubmed_id, source=r.source, sources=r.sources,
            source_url=r.source_url, tldr=r.tldr,
            relevance_score=r.relevance_score,
            field_provenance=r.field_provenance,
        )

    # â”€â”€ Relevance scoring v2 â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @staticmethod
    def _calculate_relevance_score_v2(
        query: str,
        expanded_queries: list[str],
        paper: ResearchResult,
    ) -> float:
        """Multi-signal relevance scoring. Citation count is NOT the primary signal.

        Weights: 30% lexical | 25% title | 15% concepts | 10% abstract | 10% expansion | 10% doc_type
        Secondary: provider consensus (+0.04 max), recency (+0.03)
        Citation count: max 0.05 (logarithmic tiebreaker only)
        """
        if not query.strip():
            return 0.50

        q_lower = query.lower().strip()
        q_tokens = set(re.findall(r"\b\w{3,}\b", q_lower))

        t_lower = paper.title.lower()
        t_tokens = set(re.findall(r"\b\w{3,}\b", t_lower))
        ab_lower = (paper.abstract or "").lower()
        ab_tokens = set(re.findall(r"\b\w{3,}\b", ab_lower))
        combined_tokens = t_tokens | ab_tokens

        score = 0.0

        # 1. Lexical similarity title+abstract (30%)
        if q_tokens:
            score += len(q_tokens & combined_tokens) / len(q_tokens) * 0.30

        # 2. Title relevance (25%)
        title_score = 0.0
        if q_tokens:
            title_score = len(q_tokens & t_tokens) / len(q_tokens) * 0.18
        if q_lower in t_lower or t_lower in q_lower:
            title_score += 0.07
        elif q_tokens and len(q_tokens & t_tokens) >= len(q_tokens) * 0.8:
            title_score += 0.05
        score += min(title_score, 0.25)

        # 3. Concept/topic overlap (15%)
        concept_tokens = set(re.findall(r"\b\w{3,}\b", " ".join(paper.concepts).lower()))
        if q_tokens and concept_tokens:
            score += len(q_tokens & concept_tokens) / len(q_tokens) * 0.15

        # 4. Abstract query depth (10%)
        if ab_tokens and q_tokens:
            score += len(q_tokens & ab_tokens) / len(q_tokens) * 0.10

        # 5. Expanded query match bonus (10%)
        if expanded_queries and q_tokens:
            best_exp = 0.0
            for eq in expanded_queries[:4]:
                eq_tokens = set(re.findall(r"\b\w{3,}\b", eq.lower()))
                if eq_tokens:
                    best_exp = max(best_exp, len(eq_tokens & combined_tokens) / len(eq_tokens))
            score += best_exp * 0.10

        # 6. Document-type relevance (10%)
        score += {"journal-article": 0.10, "review": 0.10, "conference-paper": 0.07,
                  "book-chapter": 0.05, "preprint": 0.04}.get(paper.doc_type or "", 0.03)

        # Secondary: provider consensus
        provider_count = len(paper.sources) if paper.sources else 1
        if provider_count > 1:
            score += min(provider_count * 0.02, 0.04)

        # Secondary: recency
        if paper.year and paper.year >= 2022:
            score += 0.03
        elif paper.year and paper.year >= 2018:
            score += 0.02

        # Citation count: secondary tiebreaker only (max 0.05)
        cites = paper.cited_by_count or 0
        if cites > 0:
            score += min(math.log10(cites + 1) / 5.0, 1.0) * 0.05

        return min(round(score, 4), 1.0)

    # â”€â”€ Filter helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _apply_all_filters(
        self,
        results: list[ResearchResult],
        year_range: str = "",
        open_access_only: bool = False,
        author_filter: str = "",
        topic_filter: str = "",
        min_citations: int = 0,
        doc_type_filter: str = "",
        access_filter: str = "",
        scopus_filter: str = "",
    ) -> list[ResearchResult]:
        filtered = []
        for r in results:
            if open_access_only and not (r.open_access_url or r.oa_repository_url):
                continue
            if min_citations > 0 and (r.cited_by_count or 0) < min_citations:
                continue
            if year_range and not self._matches_year_range(r.year, year_range):
                continue
            if author_filter and not self._matches_author(r.authors, author_filter):
                continue
            if topic_filter and not self._matches_topic(r.concepts, topic_filter):
                continue
            if doc_type_filter and doc_type_filter not in ("All Scholarly Works", ""):
                if not self._matches_doc_type(r.doc_type, doc_type_filter):
                    continue
            if access_filter and access_filter not in ("All Access Types", ""):
                if not self._matches_access(r, access_filter):
                    continue
            if scopus_filter and scopus_filter not in ("All", ""):
                if not self._matches_scopus(r, scopus_filter):
                    continue
            filtered.append(r)
        return filtered

    @staticmethod
    def _matches_doc_type(doc_type: str, filter_val: str) -> bool:
        mapping = {
            "Journal Articles": "journal-article",
            "Review Articles": "review",
            "Conference Papers": "conference-paper",
            "Book Chapters": "book-chapter",
            "Preprints": "preprint",
            "Systematic Reviews": "review",
            "Meta-Analyses": "review",
            "Other": "other",
        }
        expected = mapping.get(filter_val)
        return expected is None or doc_type == expected

    @staticmethod
    def _matches_access(r: ResearchResult, filter_val: str) -> bool:
        has_oa = bool(r.open_access_url or r.oa_repository_url)
        label = (r.oa_label or "").lower()
        if filter_val == "Open Access":
            return has_oa and "preprint" not in label
        if filter_val == "Repository Copy":
            return "repository" in label or "accepted" in label or "preprint" in label
        if filter_val == "Paywalled":
            return not has_oa
        return True

    @staticmethod
    def _matches_scopus(r: ResearchResult, filter_val: str) -> bool:
        if filter_val == "Verified Scopus":
            return r.scopus_indexed == "Verified"
        if filter_val == "Unverified":
            return r.scopus_indexed != "Verified"
        return True

    @staticmethod
    def _matches_year_range(year: int | None, year_range: str) -> bool:
        if not year:
            return True
        clean = year_range.strip()
        if "-" in clean:
            parts = clean.split("-")
            try:
                start = int(parts[0]) if parts[0] else 1900
                end = int(parts[1]) if len(parts) > 1 and parts[1] else 2030
                return start <= year <= end
            except ValueError:
                return True
        try:
            return year == int(clean)
        except ValueError:
            return True

    @staticmethod
    def _matches_author(authors: list[str], author_filter: str) -> bool:
        if not author_filter.strip():
            return True
        target = author_filter.strip().lower()
        return any(target in a.lower() for a in authors)

    @staticmethod
    def _matches_topic(concepts: list[str], topic_filter: str) -> bool:
        if not topic_filter.strip():
            return True
        target = topic_filter.strip().lower()
        return any(target in c.lower() for c in concepts)

    # â”€â”€ Utilities â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @staticmethod
    def _replace_score(r: ResearchResult, score: float) -> ResearchResult:
        return ResearchResult(
            title=r.title, subtitle=r.subtitle, authors=r.authors,
            author_affiliations=r.author_affiliations, year=r.year,
            publication_date=r.publication_date, journal=r.journal,
            publisher=r.publisher, volume=r.volume, issue=r.issue,
            pages=r.pages, article_number=r.article_number, doi=r.doi,
            isbn=r.isbn, issn=r.issn, abstract=r.abstract,
            concepts=r.concepts, cited_by_count=r.cited_by_count,
            reference_count=r.reference_count,
            open_access_status=r.open_access_status,
            open_access_url=r.open_access_url,
            open_access_source_type=r.open_access_source_type,
            oa_label=r.oa_label, oa_repository_url=r.oa_repository_url,
            doc_type=r.doc_type, scopus_id=r.scopus_id,
            scopus_indexed=r.scopus_indexed,
            external_id=r.external_id, openalex_id=r.openalex_id,
            semantic_scholar_id=r.semantic_scholar_id,
            crossref_id=r.crossref_id, arxiv_id=r.arxiv_id,
            pubmed_id=r.pubmed_id, source=r.source, sources=r.sources,
            source_url=r.source_url, tldr=r.tldr,
            relevance_score=min(round(score, 4), 1.0),
            field_provenance=r.field_provenance,
        )

    @staticmethod
    def _dict_to_result(d: dict[str, Any]) -> ResearchResult:
        return ResearchResult(
            title=d.get("title", ""),
            subtitle=d.get("subtitle", ""),
            authors=d.get("authors") or [],
            author_affiliations=d.get("author_affiliations") or [],
            year=d.get("year"),
            publication_date=d.get("publication_date", ""),
            journal=d.get("journal", ""),
            publisher=d.get("publisher", ""),
            volume=d.get("volume", ""),
            issue=d.get("issue", ""),
            pages=d.get("pages", ""),
            article_number=d.get("article_number", ""),
            doi=d.get("doi", ""),
            isbn=d.get("isbn", ""),
            issn=d.get("issn", ""),
            abstract=d.get("abstract", ""),
            concepts=d.get("concepts") or [],
            cited_by_count=d.get("cited_by_count"),
            reference_count=d.get("reference_count"),
            open_access_status=d.get("open_access_status", ""),
            open_access_url=d.get("open_access_url"),
            open_access_source_type=d.get("open_access_source_type", ""),
            oa_label=d.get("oa_label", ""),
            oa_repository_url=d.get("oa_repository_url"),
            doc_type=d.get("doc_type", ""),
            scopus_id=d.get("scopus_id", ""),
            scopus_indexed=d.get("scopus_indexed", ""),
            external_id=d.get("external_id", ""),
            openalex_id=d.get("openalex_id", ""),
            semantic_scholar_id=d.get("semantic_scholar_id", ""),
            crossref_id=d.get("crossref_id", ""),
            arxiv_id=d.get("arxiv_id", ""),
            pubmed_id=d.get("pubmed_id", ""),
            source=d.get("source", ""),
            sources=d.get("sources") or [],
            source_url=d.get("source_url", ""),
            tldr=d.get("tldr", ""),
            relevance_score=d.get("relevance_score", 0.0),
            field_provenance=d.get("field_provenance") or {},
        )
