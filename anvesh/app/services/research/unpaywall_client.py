from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import requests

logger = logging.getLogger(__name__)

UNPAYWALL_API = "https://api.unpaywall.org/v2"
REQUEST_TIMEOUT = 10


@dataclass
class OAInfo:
    is_oa: bool
    oa_status: str          # "gold" | "green" | "hybrid" | "bronze" | "closed"
    oa_label: str           # canonical display label
    best_oa_url: str | None = None
    best_oa_location_type: str = ""  # "publisher" | "repository" | ""
    repository_url: str | None = None
    version: str = ""       # "publishedVersion" | "acceptedVersion" | "submittedVersion"


# OA status → canonical display label
_OA_STATUS_LABELS: dict[str, str] = {
    "gold": "Open Access",
    "hybrid": "Open Access",
    "bronze": "Free Full Text",
    "green": "Repository Copy",
    "closed": "Paywalled",
}


class UnpaywallClient:
    """DOI-based Open Access lookup using the Unpaywall API.

    Uses ONLY the /v2/{doi} endpoint — the search endpoint is retired.
    Requires a contact email for polite access.
    """

    def __init__(self, email: str = ""):
        self.email = email.strip() or "research@drishti.local"
        self._last_request_time = 0.0
        self._min_interval = 0.5  # ~2 req/s to be polite

    def _throttle(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_time = time.time()

    def lookup_oa(self, doi: str) -> OAInfo | None:
        """Lookup OA status for a single DOI. Returns OAInfo or None on error/404."""
        doi = doi.strip().lower()
        if not doi or not doi.startswith("10."):
            return None
        self._throttle()
        try:
            response = requests.get(
                f"{UNPAYWALL_API}/{doi}",
                params={"email": self.email},
                timeout=REQUEST_TIMEOUT,
            )
            if response.status_code == 404:
                return OAInfo(
                    is_oa=False,
                    oa_status="closed",
                    oa_label="Access Status Unknown",
                )
            if response.status_code != 200:
                logger.debug("Unpaywall returned %d for DOI %s", response.status_code, doi)
                return None
            data: dict[str, Any] = response.json()
            return self._parse(data)
        except Exception as exc:
            logger.debug("Unpaywall lookup failed for DOI %s: %s", doi, exc)
            return None

    def lookup_batch(self, dois: list[str], max_lookups: int = 30) -> dict[str, OAInfo]:
        """Lookup OA info for a batch of DOIs. Returns dict of doi -> OAInfo."""
        results: dict[str, OAInfo] = {}
        for doi in dois[:max_lookups]:
            info = self.lookup_oa(doi)
            if info is not None:
                results[doi.lower()] = info
        return results

    def _parse(self, data: dict[str, Any]) -> OAInfo:
        is_oa = bool(data.get("is_oa"))
        oa_status = (data.get("oa_status") or "closed").lower()
        oa_label = _OA_STATUS_LABELS.get(oa_status, "Paywalled" if not is_oa else "Open Access")

        best_url: str | None = None
        best_location_type = ""
        repository_url: str | None = None
        version = ""

        best_loc = data.get("best_oa_location") or {}
        if best_loc:
            best_url = best_loc.get("url_for_pdf") or best_loc.get("url") or None
            best_location_type = best_loc.get("host_type", "")  # "publisher" or "repository"
            version = best_loc.get("version", "")

        # Also look for a repository copy if best is publisher
        all_locs = data.get("oa_locations") or []
        for loc in all_locs:
            if loc.get("host_type") == "repository":
                repo_url = loc.get("url_for_pdf") or loc.get("url")
                if repo_url:
                    repository_url = repo_url
                    break

        # Refine label based on version
        if is_oa:
            if repository_url or best_location_type == "repository":
                if version == "submittedVersion":
                    oa_label = "Preprint"
                elif version == "acceptedVersion":
                    oa_label = "Accepted Manuscript"
                else:
                    oa_label = "Repository Copy"
            elif best_location_type == "publisher" and oa_status in ("gold", "hybrid"):
                oa_label = "Open Access"
            elif oa_status == "bronze":
                oa_label = "Free Full Text"

        return OAInfo(
            is_oa=is_oa,
            oa_status=oa_status,
            oa_label=oa_label,
            best_oa_url=best_url,
            best_oa_location_type=best_location_type,
            repository_url=repository_url,
            version=version,
        )
