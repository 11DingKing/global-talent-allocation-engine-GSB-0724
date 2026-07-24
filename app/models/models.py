from datetime import datetime, date
from sqlalchemy import (
    Integer, String, Float, Boolean, DateTime, Date, Text, ForeignKey,
    UniqueConstraint, Index, JSON, CheckConstraint, Numeric
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import Optional, Any

from app.db.session import Base


LANGUAGE_CHOICES = {"zh", "en", "ja", "ko", "ru", "kk"}
CERT_LEVELS = {"none": 0, "basic": 1, "professional": 2, "expert": 3, "master": 4}
ROLE_CHOICES = {"translator", "reviewer", "interpreter", "proofreader", "project_manager"}
PROJECT_STATUS_CHOICES = {"draft", "matching", "matched", "published", "in_progress", "completed", "cancelled"}
TASK_STATUS_CHOICES = {"pending", "processing", "completed", "failed"}
PLAN_STATUS_CHOICES = {"active", "released", "superseded"}


class Talent(Base):
    __tablename__ = "talents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    native_language: Mapped[str] = mapped_column(String(10), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    hourly_rate_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    weekly_capacity_hours: Mapped[float] = mapped_column(Float, nullable=False)
    historical_rating: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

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
    __tablename__ = "talent_language_directions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    source_language: Mapped[str] = mapped_column(String(10), nullable=False)
    target_language: Mapped[str] = mapped_column(String(10), nullable=False)
    certification_level: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    certification_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    talent: Mapped["Talent"] = relationship(back_populates="language_directions")

    __table_args__ = (
        UniqueConstraint("talent_id", "source_language", "target_language", name="uq_talent_lang_dir"),
        CheckConstraint("certification_score >= 0 AND certification_score <= 100", name="ck_cert_score"),
    )


class TalentDomain(Base):
    __tablename__ = "talent_domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    domain_name: Mapped[str] = mapped_column(String(100), nullable=False)
    experience_years: Mapped[float] = mapped_column(Float, nullable=False, default=0)

    talent: Mapped["Talent"] = relationship(back_populates="domains")

    __table_args__ = (
        UniqueConstraint("talent_id", "domain_name", name="uq_talent_domain"),
        CheckConstraint("experience_years >= 0", name="ck_domain_years"),
    )


class TalentBlockedClient(Base):
    __tablename__ = "talent_blocked_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)

    talent: Mapped["Talent"] = relationship(back_populates="blocked_clients")

    __table_args__ = (
        UniqueConstraint("talent_id", "client_name", name="uq_talent_blocked_client"),
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_language: Mapped[str] = mapped_column(String(10), nullable=False)
    target_language: Mapped[str] = mapped_column(String(10), nullable=False)
    domain: Mapped[str] = mapped_column(String(100), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    estimated_hours: Mapped[float] = mapped_column(Float, nullable=False)
    budget_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    required_role: Mapped[str] = mapped_column(String(32), nullable=False, default="translator")
    min_certification_level: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    min_daily_overlap_hours: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Shanghai")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    weights_config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    allocations: Mapped[list["CapacityAllocation"]] = relationship(back_populates="project")
    plans: Mapped[list["PublishedPlan"]] = relationship(back_populates="project")

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_project_dates"),
        CheckConstraint("estimated_hours > 0", name="ck_project_hours"),
        CheckConstraint("budget_cents >= 0", name="ck_project_budget"),
        CheckConstraint("min_daily_overlap_hours >= 0 AND min_daily_overlap_hours <= 24", name="ck_overlap"),
    )


class CapacityAllocation(Base):
    __tablename__ = "capacity_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    hours_allocated: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    talent: Mapped["Talent"] = relationship(back_populates="allocations")
    project: Mapped["Project"] = relationship(back_populates="allocations")

    __table_args__ = (
        UniqueConstraint("talent_id", "project_id", "week_start", name="uq_talent_proj_week"),
        CheckConstraint("hours_allocated >= 0", name="ck_alloc_hours"),
        Index("ix_alloc_talent_week", "talent_id", "week_start"),
    )


class MatchTask(Base):
    __tablename__ = "match_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    results: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    unmet_conditions: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_match_task_project", "project_id"),
    )


class PublishedPlan(Base):
    __tablename__ = "published_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    talent_id: Mapped[int] = mapped_column(ForeignKey("talents.id", ondelete="CASCADE"), nullable=False)
    match_task_id: Mapped[Optional[int]] = mapped_column(ForeignKey("match_tasks.id", ondelete="SET NULL"), nullable=True)
    total_hours: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    published_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    release_reason: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    project: Mapped["Project"] = relationship(back_populates="plans")
    talent: Mapped["Talent"] = relationship()

    __table_args__ = (
        CheckConstraint("total_hours > 0", name="ck_plan_hours"),
        Index("ix_plan_project", "project_id"),
        Index("ix_plan_talent_status", "talent_id", "status"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    old_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    new_values: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_action", "action"),
    )
