import uuid
from datetime import datetime
from typing import Optional, Any

from sqlalchemy import String, Integer, Float, DateTime, ForeignKey, Boolean, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class MatchTask(Base):
    __tablename__ = "match_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    weights: Mapped[dict] = mapped_column(JSON, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    no_candidate_reason: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    results: Mapped[list["MatchResult"]] = relationship(
        back_populates="match_task", cascade="all, delete-orphan", lazy="selectin"
    )


class MatchResult(Base):
    __tablename__ = "match_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    match_task_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("match_tasks.id", ondelete="CASCADE"), nullable=False
    )
    talent_id: Mapped[str] = mapped_column(String(36), ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    talent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    total_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sub_scores: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    filter_failures: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    match_task: Mapped["MatchTask"] = relationship(back_populates="results")
