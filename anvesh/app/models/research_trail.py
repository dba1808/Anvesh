from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResearchTrailEntry(Base):
    __tablename__ = "research_trail"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target_title: Mapped[str] = mapped_column(String(512), nullable=False)
    target_id: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
