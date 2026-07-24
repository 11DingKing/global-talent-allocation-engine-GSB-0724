from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class Talent(Base):
    """A language professional in the global talent pool.

    Monetary values are integer cents; capacity is hours-per-week.
    """

    __tablename__ = "talents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    native_language: Mapped[str] = mapped_column(String(16), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)  # IANA name
    hourly_rate_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    weekly_capacity_hours: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False)
    historical_rating: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    language_directions: Mapped[list["TalentLanguageDirection"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan"
    )
    domains: Mapped[list["TalentDomain"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan"
    )
    blocked_clients: Mapped[list["TalentBlockedClient"]] = relationship(
        back_populates="talent", cascade="all, delete-orphan"
    )
    allocations: Mapped[list["CapacityAllocation"]] = relationship(back_populates="talent")

    __table_args__ = (
        CheckConstraint("historical_rating >= 0 AND historical_rating <= 100", name="ck_talent_rating"),
        CheckConstraint("weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168", name="ck_talent_capacity"),
        CheckConstraint("hourly_rate_cents >= 0", name="ck_talent_rate"),
    )


class TalentLanguageDirection(Base):
    """A source->target language pair the talent can work, with its certification."""

    __tablename__ = "talent_language_directions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), nullable=False)
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)
    certification_level: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    certification_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    talent: Mapped["Talent"] = relationship(back_populates="language_directions")

    __table_args__ = (
        UniqueConstraint("talent_id", "source_language", "target_language", name="uq_talent_lang_dir"),
        CheckConstraint("certification_score >= 0 AND certification_score <= 100", name="ck_cert_score"),
        Index("ix_lang_dir_pair", "source_language", "target_language"),
    )


class TalentDomain(Base):
    """Domain (subject-matter) experience for a talent, in years."""

    __tablename__ = "talent_domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    domain_name: Mapped[str] = mapped_column(String(100), nullable=False)
    experience_years: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)

    talent: Mapped["Talent"] = relationship(back_populates="domains")

    __table_args__ = (
        UniqueConstraint("talent_id", "domain_name", name="uq_talent_domain"),
        CheckConstraint("experience_years >= 0", name="ck_domain_years"),
    )


class TalentBlockedClient(Base):
    """A client the talent cannot be assigned to (conflict of interest)."""

    __tablename__ = "talent_blocked_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)

    talent: Mapped["Talent"] = relationship(back_populates="blocked_clients")

    __table_args__ = (
        UniqueConstraint("talent_id", "client_name", name="uq_talent_blocked_client"),
    )


class Project(Base):
    """A localization project requiring one matched talent."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), nullable=False)
    target_language: Mapped[str] = mapped_column(String(16), nullable=False)
    domain: Mapped[str] = mapped_column(String(100), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    estimated_hours: Mapped[float] = mapped_column(Numeric(7, 2), nullable=False)
    budget_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    required_role: Mapped[str] = mapped_column(String(32), nullable=False, default="translator")
    min_certification_level: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    min_daily_overlap_hours: Mapped[float] = mapped_column(Numeric(4, 2), nullable=False, default=2)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    weights_config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    allocations: Mapped[list["CapacityAllocation"]] = relationship(back_populates="project")
    plans: Mapped[list["PublishedPlan"]] = relationship(back_populates="project")

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_project_dates"),
        CheckConstraint("estimated_hours > 0", name="ck_project_hours"),
        CheckConstraint("budget_cents >= 0", name="ck_project_budget"),
        CheckConstraint("min_daily_overlap_hours >= 0 AND min_daily_overlap_hours <= 24", name="ck_overlap"),
        Index("ix_project_status", "status"),
    )


class CapacityAllocation(Base):
    """Reserved talent hours for a project within one ISO week (Monday-anchored).

    The unique constraint on (talent_id, project_id, week_start) makes reservation
    idempotent per project-week; per-week over-allocation across projects is
    enforced in the service layer under row locks.
    """

    __tablename__ = "capacity_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)  # always a Monday
    hours_allocated: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    talent: Mapped["Talent"] = relationship(back_populates="allocations")
    project: Mapped["Project"] = relationship(back_populates="allocations")

    __table_args__ = (
        UniqueConstraint("talent_id", "project_id", "week_start", name="uq_talent_proj_week"),
        CheckConstraint("hours_allocated >= 0", name="ck_alloc_hours"),
        Index("ix_alloc_talent_week", "talent_id", "week_start"),
    )


class MatchTask(Base):
    """An asynchronous matching run for a project (executed by Celery)."""

    __tablename__ = "match_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    results: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    unmet_conditions: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    weights_used: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    total_evaluated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (Index("ix_match_task_project", "project_id"),)


class PublishedPlan(Base):
    """A published matching decision that atomically reserved talent capacity."""

    __tablename__ = "published_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    match_task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("match_tasks.id", ondelete="SET NULL"), nullable=True
    )
    total_hours: Mapped[float] = mapped_column(Numeric(7, 2), nullable=False)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    release_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="plans")
    talent: Mapped["Talent"] = relationship()

    __table_args__ = (
        CheckConstraint("total_hours > 0", name="ck_plan_hours"),
        Index("ix_plan_project", "project_id"),
        Index("ix_plan_talent_status", "talent_id", "status"),
        # At most one active plan per project (partial unique index).
        Index(
            "uq_active_plan_per_project",
            "project_id",
            unique=True,
            postgresql_where=(status == "active"),
        ),
    )


class AuditLog(Base):
    """Append-only audit trail of state changes across the domain."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    old_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    new_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_action", "action"),
    )
