from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SearchStats:
    """Metrics from a completed deep scholarly search run."""

    sources_searched: list[str] = field(default_factory=list)
    queries_used: int = 0
    total_candidates: int = 0
    after_deduplication: int = 0
    relevant_count: int = 0
    open_access_count: int = 0
    scopus_verified_count: int = 0
    search_mode: str = "deep"
    threshold_used: float = 0.70

    def to_dict(self) -> dict:
        return {
            "sources_searched": list(self.sources_searched),
            "queries_used": self.queries_used,
            "total_candidates": self.total_candidates,
            "after_deduplication": self.after_deduplication,
            "relevant_count": self.relevant_count,
            "open_access_count": self.open_access_count,
            "scopus_verified_count": self.scopus_verified_count,
            "search_mode": self.search_mode,
            "threshold_used": self.threshold_used,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SearchStats":
        return cls(
            sources_searched=d.get("sources_searched") or [],
            queries_used=d.get("queries_used", 0),
            total_candidates=d.get("total_candidates", 0),
            after_deduplication=d.get("after_deduplication", 0),
            relevant_count=d.get("relevant_count", 0),
            open_access_count=d.get("open_access_count", 0),
            scopus_verified_count=d.get("scopus_verified_count", 0),
            search_mode=d.get("search_mode", "deep"),
            threshold_used=d.get("threshold_used", 0.70),
        )
