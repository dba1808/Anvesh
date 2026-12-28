from __future__ import annotations

import logging

from anvesh.app.database.session import session_scope
from anvesh.app.models.research_trail import ResearchTrailEntry

logger = logging.getLogger(__name__)


class TrailService:
    """Records and queries the user's research activity trail."""

    @staticmethod
    def record(action: str, target_title: str, target_id: str = "", detail: str = "") -> None:
        try:
            with session_scope() as session:
                session.add(ResearchTrailEntry(
                    action=action,
                    target_title=target_title,
                    target_id=target_id,
                    detail=detail,
                ))
        except Exception:
            logger.debug("Failed to record trail entry", exc_info=True)

    @staticmethod
    def recent(limit: int = 30) -> list[dict]:
        try:
            with session_scope() as session:
                entries = (
                    session.query(ResearchTrailEntry)
                    .order_by(ResearchTrailEntry.created_at.desc())
                    .limit(limit)
                    .all()
                )
                return [
                    {
                        "action": e.action,
                        "target_title": e.target_title,
                        "target_id": e.target_id,
                        "detail": e.detail,
                        "created_at": e.created_at,
                    }
                    for e in entries
                ]
        except Exception:
            logger.debug("Failed to query trail", exc_info=True)
            return []
