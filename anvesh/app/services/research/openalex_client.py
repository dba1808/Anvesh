from __future__ import annotations

import logging
import time
from typing import Any, Callable

import requests

from anvesh.app.models.research_result import ResearchResult

logger = logging.getLogger(__name__)

OPENALEX_API = "https://api.openalex.org"
REQUEST_TIMEOUT = 15
MIN_REQUEST_INTERVAL = 0.12  # ~8 req/s polite pool

# OpenAlex work type → canonical doc_type
_WORK_TYPE_MAP: dict[str, str] = {
    "journal-article": "journal-article",
    "article": "journal-article",
    "review-article": "review",
    "review": "review",
    "conference-paper": "conference-paper",
    "proceedings-article": "conference-paper",
    "book-chapter": "book-chapter",
    "preprint": "preprint",
    "dissertation": "other",
    "book": "other",
    "report": "other",
    "dataset": "other",
    "editorial": "other",
    "letter": "other",
    "erratum": "other",
    "paratext": "other",
}

# OA status → canonical oa_label
_OA_STATUS_LABEL_MAP: dict[str, str] = {
    "gold": "Open Access",
    "hybrid": "Open Access",
    "green": "Repository Copy",
    "bronze": "Free Full Text",
    "closed": "Paywalled",
    "diamond": "Open Access",
}


class OpenAlexClient:
    """Client for the OpenAlex scholarly metadata API with deep pagination support."""

    def __init__(self, email: str = ""):
        self.email = email.strip()
        self._last_request_time = 0.0

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.email:
            headers["User-Agent"] = f"DRISHTI-Research/0.5 (mailto:{self.email})"
        return headers

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    def search(
        self,
        query: str,
        per_page: int = 20,
        year_range: str = "",
        open_access_only: bool = False,
    ) -> list[ResearchResult]:
        """Original single-page search (kept for backward compatibility)."""
        return self.search_deep(
            query,
            max_candidates=min(per_page, 50),
            year_range=year_range,
            open_access_only=open_access_only,
        )

    def search_deep(
        self,
        query: str,
        max_candidates: int = 200,
        year_range: str = "",
        open_access_only: bool = False,
        progress_callback: Callable[[str], None] | None = None,
    ) -> list[ResearchResult]:
        """Deep paginated search collecting up to max_candidates results."""
        if not query.strip():
            return []

        if progress_callback:
            progress_callback("Searching OpenAlex...")

        results: list[ResearchResult] = []
        per_page = 50  # OpenAlex max per page
        cursor = "*"
        safety_limit = 6  # max pages to avoid runaway requests

        params: dict[str, Any] = {
            "search": query,
            "per_page": per_page,
            "select": (
                "id,doi,title,authorships,publication_year,publication_date,"
                "primary_location,biblio,open_access,best_oa_location,locations,"
                "concepts,topics,cited_by_count,referenced_works,ids,type,"
                "abstract_inverted_index"
            ),
        }
        if self.email:
            params["mailto"] = self.email

        filters = []
        if year_range:
            if "-" in year_range:
                parts = year_range.split("-")
                yr_from = f"{parts[0]}-01-01" if parts[0] else ""
                yr_to = f"{parts[1]}-12-31" if len(parts) > 1 and parts[1] else ""
                if yr_from and yr_to:
                    filters.append(f"from_publication_date:{yr_from},to_publication_date:{yr_to}")
                elif yr_from:
                    filters.append(f"from_publication_date:{yr_from}")
            else:
                filters.append(f"publication_year:{year_range}")
        if open_access_only:
            filters.append("is_oa:true")
        if filters:
            params["filter"] = ",".join(filters)

        pages_fetched = 0
        while len(results) < max_candidates and pages_fetched < safety_limit:
            params["cursor"] = cursor
            data = self._request_with_retry(f"{OPENALEX_API}/works", params)
            if not data:
                break
            batch = data.get("results", [])
            if not batch:
                break
            for work in batch:
                results.append(self._parse_work(work))
            pages_fetched += 1

            meta = data.get("meta", {})
            next_cursor = meta.get("next_cursor")
            if not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor

        logger.debug("OpenAlex search_deep returned %d results in %d pages for: %s", len(results), pages_fetched, query[:60])
        return results[:max_candidates]

    def get_work_by_doi(self, doi: str) -> ResearchResult | None:
        """Fetch OpenAlex metadata for a specific DOI."""
        if not doi.strip():
            return None
        clean_doi = doi.replace("https://doi.org/", "").strip()
        try:
            data = self._request_with_retry(f"{OPENALEX_API}/works/https://doi.org/{clean_doi}", {})
            if not data:
                return None
            return self._parse_work(data)
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return None
            raise
        except Exception:
            logger.debug("OpenAlex DOI lookup failed for %s", doi, exc_info=True)
            return None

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
                    return None
                if response.status_code == 429:
                    wait = 1.5 * (attempt + 1)
                    logger.warning("OpenAlex 429 rate limit. Waiting %.1fs", wait)
                    time.sleep(wait)
                    continue
                response.raise_for_status()
                return response.json()
            except requests.exceptions.Timeout:
                if attempt == max_retries:
                    raise
            except requests.exceptions.ConnectionError:
                if attempt == max_retries:
                    raise
            except requests.exceptions.HTTPError as exc:
                if exc.response is not None and exc.response.status_code in (500, 502, 503):
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise
        return None

    def _parse_work(self, work: dict) -> ResearchResult:
        title = work.get("title") or "Untitled"

        authorships = work.get("authorships") or []
        authors = []
        author_affiliations = []
        for authorship in authorships:
            author = authorship.get("author", {})
            name = author.get("display_name", "")
            if name:
                authors.append(name)
            institutions = authorship.get("institutions") or []
            for inst in institutions:
                inst_name = inst.get("display_name", "")
                if inst_name and inst_name not in author_affiliations:
                    author_affiliations.append(inst_name)

        year = work.get("publication_year")
        pub_date = work.get("publication_date") or ""

        # Abstract
        abstract = ""
        abstract_index = work.get("abstract_inverted_index")
        if abstract_index:
            abstract = self._reconstruct_abstract(abstract_index)

        raw_doi = work.get("doi") or ""
        doi = raw_doi.replace("https://doi.org/", "").strip().lower()

        # Source / journal / publisher
        source_info = work.get("primary_location", {}) or {}
        source_obj = source_info.get("source", {}) or {}
        journal = source_obj.get("display_name", "")
        publisher = source_obj.get("host_organization_name", "") or work.get("publisher", "")

        # Biblio (volume, issue, pages)
        biblio = work.get("biblio") or {}
        volume = str(biblio.get("volume") or "")
        issue = str(biblio.get("issue") or "")
        first_page = str(biblio.get("first_page") or "")
        last_page = str(biblio.get("last_page") or "")
        pages = f"{first_page}-{last_page}" if first_page and last_page else first_page

        # ISSN
        issn_list = source_obj.get("issn") or []
        issn = ", ".join(issn_list) if isinstance(issn_list, list) else str(issn_list)

        # Concepts / topics
        concepts = []
        for concept in (work.get("concepts") or [])[:8]:
            name = concept.get("display_name", "")
            if name:
                concepts.append(name)
        if not concepts:
            for topic in (work.get("topics") or [])[:5]:
                name = topic.get("display_name", "")
                if name:
                    concepts.append(name)

        cited_by = work.get("cited_by_count", 0)
        ref_count = len(work.get("referenced_works") or [])

        # ── Enhanced OA detection ──
        oa = work.get("open_access", {}) or {}
        is_oa = bool(oa.get("is_oa"))
        oa_status_raw = (oa.get("oa_status") or "").lower()  # gold, green, hybrid, bronze, closed, diamond
        oa_url = oa.get("oa_url") or ""

        # Check best_oa_location first
        best_oa_loc = work.get("best_oa_location") or {}
        best_oa_url = (
            best_oa_loc.get("url_for_pdf")
            or best_oa_loc.get("url")
            or ""
        )
        best_oa_host = best_oa_loc.get("host_type", "")  # "publisher" or "repository"
        best_oa_version = best_oa_loc.get("version", "")  # "publishedVersion", "acceptedVersion", "submittedVersion"

        # Collect all OA locations
        repo_url: str | None = None
        all_locations = work.get("locations") or []
        for loc in all_locations:
            loc_src = loc.get("source", {}) or {}
            if loc.get("host_type") == "repository" and (loc.get("is_oa") or loc.get("pdf_url")):
                candidate = loc.get("pdf_url") or loc.get("landing_page_url") or ""
                if candidate:
                    repo_url = candidate
                    break

        # Best OA URL resolution priority: best_oa_location > oa.oa_url > primary_location > repo
        final_oa_url = best_oa_url or oa_url
        if not final_oa_url and is_oa:
            landing = source_info.get("landing_page_url", "")
            final_oa_url = landing if landing else ""

        # Canonical OA label
        oa_label = _OA_STATUS_LABEL_MAP.get(oa_status_raw, "")
        oa_source_type = ""
        if final_oa_url or repo_url:
            check_url = (final_oa_url or repo_url or "").lower()
            if "arxiv.org" in check_url:
                oa_source_type = "arXiv"
                oa_label = "Preprint"
            elif best_oa_host == "repository" or best_oa_version in ("acceptedVersion", "submittedVersion"):
                oa_source_type = "Institutional Repository"
                if best_oa_version == "submittedVersion":
                    oa_label = "Preprint"
                elif best_oa_version == "acceptedVersion":
                    oa_label = "Accepted Manuscript"
                else:
                    oa_label = "Repository Copy"
            elif "gold" in oa_status_raw or "hybrid" in oa_status_raw or "diamond" in oa_status_raw:
                oa_source_type = "Publisher Open Access"
            elif "bronze" in oa_status_raw:
                oa_source_type = "Free at Publisher"
            else:
                oa_source_type = "Open Access Repository"

        if not oa_label:
            if is_oa and (final_oa_url or repo_url):
                oa_label = "Open Access"
            elif is_oa:
                oa_label = "Open Access"
            else:
                oa_label = "Paywalled"

        oa_status = "Open Access" if is_oa else "Publisher Access Required"

        # Document type
        raw_type = (work.get("type") or "").lower().replace(" ", "-")
        doc_type = _WORK_TYPE_MAP.get(raw_type, "other" if raw_type else "journal-article")

        # IDs
        ids_dict = work.get("ids") or {}
        openalex_id = work.get("id", "")
        arxiv_id = ids_dict.get("arxiv", "").replace("https://arxiv.org/abs/", "")
        pubmed_id = ids_dict.get("pmid", "").replace("https://pubmed.ncbi.nlm.nih.gov/", "")
        source_url = work.get("id", "")
        external_id = openalex_id

        prov = {
            "title": {"source": "OpenAlex", "confidence": "High"},
            "authors": {"source": "OpenAlex", "confidence": "High"},
            "year": {"source": "OpenAlex", "confidence": "High"},
            "doi": {"source": "OpenAlex", "confidence": "High"},
            "journal": {"source": "OpenAlex", "confidence": "High"},
            "abstract": {"source": "OpenAlex", "confidence": "High" if abstract else "Low"},
            "citations": {"source": "OpenAlex", "confidence": "High"},
            "oa": {"source": "OpenAlex", "confidence": "High"},
        }

        return ResearchResult(
            title=title,
            authors=authors,
            author_affiliations=author_affiliations[:4],
            year=year,
            publication_date=pub_date,
            journal=journal,
            publisher=publisher,
            volume=volume,
            issue=issue,
            pages=pages,
            doi=doi,
            issn=issn,
            abstract=abstract,
            concepts=concepts,
            cited_by_count=cited_by,
            reference_count=ref_count,
            open_access_status=oa_status,
            open_access_url=final_oa_url or None,
            open_access_source_type=oa_source_type,
            oa_label=oa_label,
            oa_repository_url=repo_url,
            doc_type=doc_type,
            external_id=external_id,
            openalex_id=openalex_id,
            arxiv_id=arxiv_id,
            pubmed_id=pubmed_id,
            source="OpenAlex",
            sources=["OpenAlex"],
            source_url=source_url,
            field_provenance=prov,
        )

    @staticmethod
    def _reconstruct_abstract(inverted_index: dict) -> str:
        if not inverted_index:
            return ""
        word_positions: list[tuple[int, str]] = []
        for word, positions in inverted_index.items():
            for pos in positions:
                word_positions.append((pos, word))
        word_positions.sort(key=lambda x: x[0])
        return " ".join(word for _, word in word_positions)
