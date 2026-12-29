from __future__ import annotations

import logging
import time
from typing import Any, Callable

import requests

from anvesh.app.models.research_result import ResearchResult

logger = logging.getLogger(__name__)

SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1"
REQUEST_TIMEOUT = 15
MIN_REQUEST_INTERVAL_PUBLIC = 1.2  # Polite rate limit for unauthenticated tier
MIN_REQUEST_INTERVAL_AUTH = 0.15   # With API key

_PUB_TYPE_MAP: dict[str, str] = {
    "JournalArticle": "journal-article",
    "Review": "review",
    "Conference": "conference-paper",
    "CaseReport": "other",
    "ClinicalTrial": "other",
    "Dataset": "other",
    "Editorial": "other",
    "LettersAndComments": "other",
    "MetaAnalysis": "review",
    "News": "other",
    "Study": "journal-article",
    "Book": "other",
    "BookSection": "book-chapter",
}


class SemanticScholarClient:
    """Client for the Semantic Scholar Academic Graph API with deep pagination support."""

    def __init__(self, api_key: str = ""):
        self.api_key = api_key.strip()
        self._last_request_time = 0.0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "DRISHTI-Research/0.5 (Scientific Workspace)",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    def _throttle(self) -> None:
        interval = MIN_REQUEST_INTERVAL_AUTH if self.api_key else MIN_REQUEST_INTERVAL_PUBLIC
        elapsed = time.time() - self._last_request_time
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_request_time = time.time()

    def search(
        self,
        query: str,
        limit: int = 20,
        year_range: str = "",
        fields_of_study: list[str] | None = None,
        open_access_pdf_only: bool = False,
    ) -> list[ResearchResult]:
        """Original single-page search (kept for backward compatibility)."""
        return self.search_deep(
            query,
            max_candidates=min(limit, 100),
            year_range=year_range,
            fields_of_study=fields_of_study,
            open_access_pdf_only=open_access_pdf_only,
        )

    def search_deep(
        self,
        query: str,
        max_candidates: int = 200,
        year_range: str = "",
        fields_of_study: list[str] | None = None,
        open_access_pdf_only: bool = False,
        progress_callback: Callable[[str], None] | None = None,
    ) -> list[ResearchResult]:
        """Deep paginated search collecting up to max_candidates results using offset pagination."""
        if not query.strip():
            return []

        if progress_callback:
            progress_callback("Searching Semantic Scholar...")

        # S2 allows max 100 per request; cap accordingly
        per_request = 100 if self.api_key else 50
        fields = (
            "paperId,title,authors,year,publicationDate,abstract,venue,publicationVenue,"
            "citationCount,referenceCount,openAccessPdf,fieldsOfStudy,publicationTypes,"
            "tldr,externalIds,isOpenAccess"
        )
        base_params: dict[str, Any] = {
            "query": query,
            "limit": min(per_request, 100),
            "fields": fields,
        }
        if year_range:
            base_params["year"] = year_range
        if fields_of_study:
            base_params["fieldsOfStudy"] = ",".join(fields_of_study)
        if open_access_pdf_only:
            base_params["openAccessPdf"] = "true"

        results: list[ResearchResult] = []
        offset = 0
        max_pages = 5 if self.api_key else 1  # 1 page is plenty without API key and avoids 429 cascade

        for _ in range(max_pages):
            if len(results) >= max_candidates:
                break
            params = dict(base_params)
            params["offset"] = offset
            data = self._request_with_retry(f"{SEMANTIC_SCHOLAR_API}/paper/search", params)
            if not data:
                break
            batch = data.get("data", [])
            if not batch:
                break
            for item in batch:
                if item:
                    results.append(self._parse_paper(item))
            offset += len(batch)
            total = data.get("total", 0)
            if offset >= total:
                break

        logger.debug("S2 search_deep returned %d results for: %s", len(results), query[:60])
        return results[:max_candidates]

    def get_paper_by_id(self, paper_id: str) -> ResearchResult | None:
        """Fetch details for a paper by DOI, S2 Paper ID, or ArXiv ID."""
        if not paper_id.strip():
            return None
        fields = (
            "paperId,title,authors,year,publicationDate,abstract,venue,publicationVenue,"
            "citationCount,referenceCount,openAccessPdf,fieldsOfStudy,publicationTypes,"
            "tldr,externalIds,isOpenAccess"
        )
        data = self._request_with_retry(f"{SEMANTIC_SCHOLAR_API}/paper/{paper_id}", {"fields": fields})
        if not data:
            return None
        return self._parse_paper(data)

    def get_citations(self, paper_id: str, limit: int = 15) -> list[dict[str, Any]]:
        """Get citing papers for a given paper."""
        fields = "paperId,title,authors,year,venue,citationCount,externalIds,openAccessPdf"
        data = self._request_with_retry(
            f"{SEMANTIC_SCHOLAR_API}/paper/{paper_id}/citations",
            {"fields": fields, "limit": min(limit, 50)},
        )
        if not data:
            return []
        citations = []
        for item in data.get("data", []):
            citing = item.get("citingPaper")
            if citing and citing.get("title"):
                authors = [a.get("name", "") for a in (citing.get("authors") or []) if a.get("name")]
                ext = citing.get("externalIds") or {}
                doi = ext.get("DOI") or ""
                oa = citing.get("openAccessPdf") or {}
                oa_url = oa.get("url") if isinstance(oa, dict) else None
                citations.append({
                    "id": citing.get("paperId", ""),
                    "title": citing.get("title", ""),
                    "authors": authors,
                    "year": citing.get("year"),
                    "venue": citing.get("venue", ""),
                    "citation_count": citing.get("citationCount", 0),
                    "doi": doi,
                    "open_access_url": oa_url,
                    "source": "Semantic Scholar",
                })
        return citations

    def get_references(self, paper_id: str, limit: int = 15) -> list[dict[str, Any]]:
        """Get referenced papers for a given paper."""
        fields = "paperId,title,authors,year,venue,citationCount,externalIds,openAccessPdf"
        data = self._request_with_retry(
            f"{SEMANTIC_SCHOLAR_API}/paper/{paper_id}/references",
            {"fields": fields, "limit": min(limit, 50)},
        )
        if not data:
            return []
        references = []
        for item in data.get("data", []):
            cited = item.get("citedPaper")
            if cited and cited.get("title"):
                authors = [a.get("name", "") for a in (cited.get("authors") or []) if a.get("name")]
                ext = cited.get("externalIds") or {}
                doi = ext.get("DOI") or ""
                oa = cited.get("openAccessPdf") or {}
                oa_url = oa.get("url") if isinstance(oa, dict) else None
                references.append({
                    "id": cited.get("paperId", ""),
                    "title": cited.get("title", ""),
                    "authors": authors,
                    "year": cited.get("year"),
                    "venue": cited.get("venue", ""),
                    "citation_count": cited.get("citationCount", 0),
                    "doi": doi,
                    "open_access_url": oa_url,
                    "source": "Semantic Scholar",
                })
        return references

    def _request_with_retry(self, url: str, params: dict[str, Any], max_retries: int = 2) -> dict[str, Any] | None:
        for attempt in range(max_retries + 1):
            self._throttle()
            try:
                response = requests.get(
                    url,
                    params=params,
                    headers=self._headers(),
                    timeout=REQUEST_TIMEOUT,
                )
                if response.status_code == 404:
                    logger.debug("Semantic Scholar resource not found: %s", url)
                    return None
                if response.status_code == 429:
                    if not self.api_key:
                        logger.warning("Semantic Scholar public rate limit (429) hit. Skipping S2 for this query.")
                        return None
                    wait_sec = 2.0 * (attempt + 1)
                    logger.warning("Semantic Scholar rate limited (429). Backing off for %.1fs", wait_sec)
                    time.sleep(wait_sec)
                    continue
                response.raise_for_status()
                return response.json()
            except requests.exceptions.Timeout:
                logger.warning("Semantic Scholar timeout on attempt %d: %s", attempt + 1, url)
                if attempt == max_retries:
                    return None
            except requests.exceptions.ConnectionError:
                logger.warning("Semantic Scholar connection error on attempt %d: %s", attempt + 1, url)
                if attempt == max_retries:
                    return None
            except requests.exceptions.HTTPError as exc:
                if exc.response is not None and exc.response.status_code in (500, 502, 503, 504):
                    time.sleep(1.0 * (attempt + 1))
                    continue
                return None
        return None

    def _parse_paper(self, paper: dict[str, Any]) -> ResearchResult:
        title = paper.get("title") or "Untitled"
        authors = [a.get("name", "") for a in (paper.get("authors") or []) if a.get("name")]
        year = paper.get("year")
        pub_date = paper.get("publicationDate") or ""
        abstract = paper.get("abstract") or ""

        # TLDR if available
        tldr_obj = paper.get("tldr") or {}
        tldr = tldr_obj.get("text", "") if isinstance(tldr_obj, dict) else ""

        # External IDs
        ext_ids = paper.get("externalIds") or {}
        doi = (ext_ids.get("DOI") or "").lower().strip()
        if doi and not doi.startswith("10."):
            doi = ""

        arxiv_id = ext_ids.get("ArXiv") or ""
        pubmed_id = ext_ids.get("PubMed") or ""

        venue = paper.get("venue") or ""
        if not venue:
            pub_venue = paper.get("publicationVenue") or {}
            if isinstance(pub_venue, dict):
                venue = pub_venue.get("name", "")

        concepts = paper.get("fieldsOfStudy") or []
        cited_by = paper.get("citationCount") or 0
        ref_count = paper.get("referenceCount") or 0

        # OA detection
        oa_pdf = paper.get("openAccessPdf") or {}
        oa_url = oa_pdf.get("url") if isinstance(oa_pdf, dict) else None
        is_oa_flag = bool(paper.get("isOpenAccess"))

        oa_source_type = ""
        oa_label = ""
        if oa_url:
            if "arxiv.org" in oa_url.lower() or arxiv_id:
                oa_source_type = "arXiv"
                oa_label = "Preprint"
            else:
                oa_source_type = "Semantic Scholar Open Access"
                oa_label = "Open Access"
        elif is_oa_flag:
            oa_label = "Open Access"
        else:
            oa_label = "Paywalled"

        oa_status = "Open Access" if (oa_url or is_oa_flag) else "Publisher Access Required"

        # Document type from publicationTypes
        pub_types = paper.get("publicationTypes") or []
        doc_type = "other"
        for pt in pub_types:
            mapped = _PUB_TYPE_MAP.get(pt)
            if mapped:
                doc_type = mapped
                break
        if doc_type == "other" and not pub_types:
            doc_type = "journal-article"  # default assumption

        paper_id = paper.get("paperId", "")
        source_url = f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else ""

        prov = {
            "title": {"source": "Semantic Scholar", "confidence": "High"},
            "authors": {"source": "Semantic Scholar", "confidence": "High"},
            "year": {"source": "Semantic Scholar", "confidence": "High"},
            "doi": {"source": "Semantic Scholar", "confidence": "High" if doi else "Low"},
            "journal": {"source": "Semantic Scholar", "confidence": "High"},
            "citations": {"source": "Semantic Scholar", "confidence": "High"},
            "abstract": {"source": "Semantic Scholar", "confidence": "High" if abstract else "Low"},
        }

        return ResearchResult(
            title=title,
            authors=authors,
            year=year,
            publication_date=pub_date,
            journal=venue,
            doi=doi,
            abstract=abstract,
            concepts=concepts[:8],
            cited_by_count=cited_by,
            reference_count=ref_count,
            open_access_status=oa_status,
            open_access_url=oa_url,
            open_access_source_type=oa_source_type,
            oa_label=oa_label,
            doc_type=doc_type,
            external_id=paper_id,
            semantic_scholar_id=paper_id,
            arxiv_id=arxiv_id,
            pubmed_id=pubmed_id,
            source="Semantic Scholar",
            sources=["Semantic Scholar"],
            source_url=source_url,
            tldr=tldr,
            field_provenance=prov,
        )
