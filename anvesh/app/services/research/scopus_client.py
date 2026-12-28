from __future__ import annotations

import logging
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

SCOPUS_SEARCH_URL = "https://api.elsevier.com/content/search/scopus"
SCOPUS_ABSTRACT_URL = "https://api.elsevier.com/content/abstract/doi"
REQUEST_TIMEOUT = 15


class ScopusClient:
    """Optional Scopus/Elsevier API client for verified Scopus indexing checks.

    All methods return empty results / None gracefully when no API key is configured.
    NEVER claims Scopus indexing without actual Scopus API confirmation.
    """

    def __init__(self, api_key: str = "", inst_token: str = ""):
        self.api_key = api_key.strip()
        self.inst_token = inst_token.strip()
        self._last_request_time = 0.0
        self._min_interval = 0.4  # Scopus allows ~6 req/s

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/json",
            "X-ELS-APIKey": self.api_key,
        }
        if self.inst_token:
            h["X-ELS-Insttoken"] = self.inst_token
        return h

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_time = time.time()

    def verify_doi(self, doi: str) -> dict[str, Any] | None:
        """Check if a DOI is indexed in Scopus. Returns metadata dict or None."""
        if not self.is_configured() or not doi.strip():
            return None
        self._throttle()
        try:
            response = requests.get(
                f"{SCOPUS_SEARCH_URL}",
                params={
                    "query": f"DOI({doi})",
                    "field": "dc:identifier,dc:title,prism:publicationName,prism:issn,prism:eIssn,subtypeDescription,eid",
                    "count": 1,
                },
                headers=self._headers(),
                timeout=REQUEST_TIMEOUT,
            )
            if response.status_code in (401, 403):
                logger.warning("Scopus API authentication failed (check API key)")
                return None
            if response.status_code == 429:
                logger.warning("Scopus rate limit hit")
                time.sleep(2.0)
                return None
            if response.status_code != 200:
                return None
            data = response.json()
            entries = data.get("search-results", {}).get("entry", [])
            if not entries:
                return None
            entry = entries[0]
            if entry.get("error"):
                return None
            return {
                "scopus_id": entry.get("dc:identifier", ""),
                "eid": entry.get("eid", ""),
                "source_title": entry.get("prism:publicationName", ""),
                "issn": entry.get("prism:issn", ""),
                "eissn": entry.get("prism:eIssn", ""),
                "source_type": entry.get("subtypeDescription", ""),
                "scopus_indexed": "Verified",
            }
        except Exception as exc:
            logger.debug("Scopus verify_doi failed for %s: %s", doi, exc)
            return None

    def search(self, query: str, count: int = 25) -> list[dict[str, Any]]:
        """Search Scopus and return list of metadata dicts (for supplemental use only)."""
        if not self.is_configured():
            return []
        self._throttle()
        try:
            response = requests.get(
                SCOPUS_SEARCH_URL,
                params={
                    "query": query,
                    "field": "dc:identifier,dc:title,dc:creator,prism:publicationName,prism:doi,prism:issn,prism:coverDate,subtypeDescription,citedby-count,eid",
                    "count": min(count, 25),
                },
                headers=self._headers(),
                timeout=REQUEST_TIMEOUT,
            )
            if response.status_code != 200:
                return []
            data = response.json()
            entries = data.get("search-results", {}).get("entry", [])
            results = []
            for entry in entries:
                if entry.get("error"):
                    continue
                results.append({
                    "scopus_id": entry.get("dc:identifier", ""),
                    "eid": entry.get("eid", ""),
                    "title": entry.get("dc:title", ""),
                    "author": entry.get("dc:creator", ""),
                    "source_title": entry.get("prism:publicationName", ""),
                    "doi": (entry.get("prism:doi") or "").lower(),
                    "issn": entry.get("prism:issn", ""),
                    "pub_date": entry.get("prism:coverDate", ""),
                    "source_type": entry.get("subtypeDescription", ""),
                    "cited_by": int(entry.get("citedby-count") or 0),
                    "scopus_indexed": "Verified",
                })
            return results
        except Exception as exc:
            logger.debug("Scopus search failed: %s", exc)
            return []
