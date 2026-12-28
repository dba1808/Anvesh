from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

from anvesh.app.database.session import session_scope
from anvesh.app.models.search_cache import SearchCache

logger = logging.getLogger(__name__)

CACHE_TTL_HOURS = 6


class ResearchCache:
    """Simple query-result cache backed by SQLite."""

    def get(self, query: str, source: str) -> list[dict] | None:
        query_hash = self._hash(query, source)
        try:
            with session_scope() as session:
                entry = (
                    session.query(SearchCache)
                    .filter_by(query_hash=query_hash, source=source)
                    .order_by(SearchCache.created_at.desc())
                    .first()
                )
                if entry is None:
                    return None
                age_hours = (datetime.now(timezone.utc) - entry.created_at.replace(tzinfo=timezone.utc)).total_seconds() / 3600
                if age_hours > CACHE_TTL_HOURS:
                    session.delete(entry)
                    return None
                return json.loads(entry.results_json)
        except Exception:
            logger.debug("Cache read failed", exc_info=True)
            return None

    def put(self, query: str, source: str, results: list[dict]) -> None:
        query_hash = self._hash(query, source)
        try:
            with session_scope() as session:
                # Remove old entries for the same query
                old = (
                    session.query(SearchCache)
                    .filter_by(query_hash=query_hash, source=source)
                    .all()
                )
                for entry in old:
                    session.delete(entry)
                session.add(SearchCache(
                    query_hash=query_hash,
                    source=source,
                    results_json=json.dumps(results, ensure_ascii=False),
                ))
        except Exception:
            logger.debug("Cache write failed", exc_info=True)

    @staticmethod
    def _hash(query: str, source: str) -> str:
        return hashlib.sha256(f"{source}:{query.strip().lower()}".encode()).hexdigest()
