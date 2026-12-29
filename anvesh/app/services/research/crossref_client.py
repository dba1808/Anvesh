from __future__ import annotations

import logging
import re
import time
from typing import Any, Callable

import requests

from anvesh.app.models.research_result import ResearchResult

logger = logging.getLogger(__name__)

CROSSREF_API = "https://api.crossref.org"
REQUEST_TIMEOUT = 15
MIN_REQUEST_INTERVAL = 0.2  # polite rate for Crossref

# CC license URL fragments that indicate open access
_OA_LICENSE_FRAGMENTS = (
    "creativecommons.org/licenses/by",
    "creativecommons.org/licenses/by-nc",
    "creativecommons.org/licenses/by-sa",
    "creativecommons.org/licenses/by-nd",
    "creativecommons.org/publicdomain",
    "opensource.org/licenses",
)

_TYPE_MAP: dict[str, str] = {
    "journal-article": "journal-article",
    "proceedings-article": "conference-paper",
    "book-chapter": "book-chapter",
    "book": "other",
    "monograph": "other",
    "report": "other",
    "dissertation": "other",
    "dataset": "other",
    "peer-review": "other",
    "posted-content": "preprint",
    "reference-entry": "other",
    "other": "other",
}


class CrossrefClient:
    """Client for the Crossref scholarly metadata API with deep pagination support."""

    def __init__(self, mailto: str = ""):
        self.mailto = mailto.strip()
        self._last_request_time = 0.0

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.mailto:
            headers["User-Agent"] = f"DRISHTI-Research/0.5 (mailto:{self.mailto})"
        return headers

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    def search(self, query: str, rows: int = 20) -> list[ResearchResult]:
        """Original single-page search (kept for backward compatibility)."""
        return self.search_deep(query, max_candidates=min(rows, 50))

    def search_deep(
        self,
        query: str,
        max_candidates: int = 100,
        progress_callback: Callable[[str], None] | None = None,
    ) -> list[ResearchResult]:
        """Deep paginated search using Crossref cursor pagination."""
        if not query.strip():
            return []

        if progress_callback:
            progress_callback("Searching Crossref...")

        per_page = 50
        results: list[ResearchResult] = []
        cursor = "*"
        safety_limit = 4
        pages_fetched = 0

        while len(results) < max_candidates and pages_fetched < safety_limit:
            params: dict[str, Any] = {
                "query": query,
                "rows": per_page,
                "cursor": cursor,
                "select": (
                    "DOI,title,subtitle,author,published-print,published-online,created,"
                    "abstract,container-title,subject,is-referenced-by-count,references-count,"
                    "URL,type,volume,issue,page,article-number,ISSN,ISBN,publisher,license,link"
                ),
            }
            if self.mailto:
                params["mailto"] = self.mailto

            data = self._request_with_retry(f"{CROSSREF_API}/works", params)
            if not data:
                break

            message = data.get("message", {})
            items = message.get("items", [])
            if not items:
                break

            for item in items:
                results.append(self._parse_item(item))

            pages_fetched += 1
            next_cursor = message.get("next-cursor")
            if not next_cursor or next_cursor == cursor:
                break
            cursor = next_cursor

        logger.debug("Crossref search_deep returned %d results for: %s", len(results), query[:60])
        return results[:max_candidates]

    def get_work_by_doi(self, doi: str) -> ResearchResult | None:
        """Fetch Crossref metadata for a specific DOI."""
        if not doi.strip():
            return None
        clean_doi = doi.replace("https://doi.org/", "").strip()
        params: dict[str, Any] = {}
        if self.mailto:
            params["mailto"] = self.mailto
        try:
            data = self._request_with_retry(f"{CROSSREF_API}/works/{clean_doi}", params)
            if not data:
                return None
            item = data.get("message", {})
            return self._parse_item(item)
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return None
            raise
        except Exception:
            logger.debug("Crossref DOI lookup failed for %s", doi, exc_info=True)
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
                    wait = 2.0 * (attempt + 1)
                    logger.warning("Crossref 429 rate limit. Backing off for %.1fs", wait)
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
                if exc.response is not None and exc.response.status_code in (500, 502, 503, 504):
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise
        return None

    def _parse_item(self, item: dict) -> ResearchResult:
        titles = item.get("title") or ["Untitled"]
        title = titles[0] if titles else "Untitled"

        subtitles = item.get("subtitle") or []
        subtitle = subtitles[0] if subtitles else ""

        authors = []
        author_affiliations = []
        for author in (item.get("author") or []):
            given = author.get("given", "")
            family = author.get("family", "")
            name = f"{given} {family}".strip()
            if name:
                authors.append(name)
            for aff in author.get("affiliation") or []:
                aff_name = aff.get("name", "") if isinstance(aff, dict) else str(aff)
                if aff_name and aff_name not in author_affiliations:
                    author_affiliations.append(aff_name)

        year = None
        pub_date = ""
        for date_field in ("published-print", "published-online", "created"):
            date_parts = (item.get(date_field) or {}).get("date-parts", [[]])
            if date_parts and date_parts[0]:
                year = date_parts[0][0]
                pub_date = "-".join(f"{p:02d}" if i > 0 else str(p) for i, p in enumerate(date_parts[0]))
                break

        abstract = self._clean_abstract(item.get("abstract", ""))
        doi = (item.get("DOI") or "").strip().lower()

        containers = item.get("container-title") or []
        journal = containers[0] if containers else ""
        publisher = item.get("publisher", "")

        volume = str(item.get("volume") or "")
        issue = str(item.get("issue") or "")
        pages = str(item.get("page") or item.get("article-number") or "")
        article_number = str(item.get("article-number") or "")

        issn_list = item.get("ISSN") or []
        issn = ", ".join(issn_list) if isinstance(issn_list, list) else str(issn_list)
        isbn_list = item.get("ISBN") or []
        isbn = ", ".join(isbn_list) if isinstance(isbn_list, list) else str(isbn_list)

        subjects = item.get("subject") or []
        concepts = subjects[:8]

        cited_by = item.get("is-referenced-by-count", 0)
        ref_count = item.get("references-count", 0)
        source_url = item.get("URL", "") or (f"https://doi.org/{doi}" if doi else "")

        # Document type
        raw_type = (item.get("type") or "").lower()
        doc_type = _TYPE_MAP.get(raw_type, "journal-article")

        # OA detection: license field
        oa_url = None
        oa_label = "Paywalled"
        oa_source_type = ""
        is_oa_by_license = False

        for license_entry in (item.get("license") or []):
            url = (license_entry.get("URL") or "").lower()
            if any(frag in url for frag in _OA_LICENSE_FRAGMENTS):
                is_oa_by_license = True
                break

        # Check link entries for PDF
        for link in item.get("link") or []:
            url = link.get("URL", "")
            content_type = link.get("content-type", "")
            intended_app = link.get("intended-application", "")
            if "pdf" in content_type.lower() or url.endswith(".pdf"):
                oa_url = url
                oa_source_type = "Publisher Full Text"
                break
            elif "text-mining" in intended_app.lower() and not oa_url:
                oa_url = url
                oa_source_type = "Publisher Full Text"

        if is_oa_by_license:
            oa_label = "Open Access"
        elif oa_url:
            oa_label = "Free Full Text"

        oa_status = "Free Full Text" if oa_url else ("Open Access" if is_oa_by_license else "Publisher Access Required")

        prov = {
            "title": {"source": "Crossref", "confidence": "High"},
            "authors": {"source": "Crossref", "confidence": "High"},
            "year": {"source": "Crossref", "confidence": "High"},
            "doi": {"source": "Crossref", "confidence": "High"},
            "journal": {"source": "Crossref", "confidence": "High"},
            "publisher": {"source": "Crossref", "confidence": "High"},
            "volume": {"source": "Crossref", "confidence": "High"},
            "abstract": {"source": "Crossref", "confidence": "High" if abstract else "Low"},
            "citations": {"source": "Crossref", "confidence": "High"},
        }

        return ResearchResult(
            title=title,
            subtitle=subtitle,
            authors=authors,
            author_affiliations=author_affiliations[:4],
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
            concepts=concepts,
            cited_by_count=cited_by,
            reference_count=ref_count,
            open_access_status=oa_status,
            open_access_url=oa_url,
            open_access_source_type=oa_source_type,
            oa_label=oa_label,
            doc_type=doc_type,
            external_id=doi,
            crossref_id=doi,
            source="Crossref",
            sources=["Crossref"],
            source_url=source_url,
            field_provenance=prov,
        )

    @staticmethod
    def _clean_abstract(raw: str) -> str:
        if not raw:
            return ""
        cleaned = re.sub(r"<[^>]+>", "", raw)
        return " ".join(cleaned.split()).strip()
