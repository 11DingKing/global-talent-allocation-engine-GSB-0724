"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-07-24
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "talents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("native_language", sa.String(10), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("hourly_rate_cents", sa.Integer(), nullable=False),
        sa.Column("weekly_capacity_hours", sa.Float(), nullable=False),
        sa.Column("historical_rating", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("historical_rating >= 0 AND historical_rating <= 100", name="ck_talent_rating"),
        sa.CheckConstraint("weekly_capacity_hours > 0 AND weekly_capacity_hours <= 168", name="ck_talent_capacity"),
        sa.CheckConstraint("hourly_rate_cents >= 0", name="ck_talent_rate"),
    )

    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("client_name", sa.String(200), nullable=False),
        sa.Column("source_language", sa.String(10), nullable=False),
        sa.Column("target_language", sa.String(10), nullable=False),
        sa.Column("domain", sa.String(100), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("estimated_hours", sa.Float(), nullable=False),
        sa.Column("budget_cents", sa.Integer(), nullable=False),
        sa.Column("required_role", sa.String(32), nullable=False, server_default="'translator'"),
        sa.Column("min_certification_level", sa.String(32), nullable=False, server_default="'none'"),
        sa.Column("min_daily_overlap_hours", sa.Float(), nullable=False, server_default="2.0"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="'Asia/Shanghai'"),
        sa.Column("status", sa.String(32), nullable=False, server_default="'draft'"),
        sa.Column("weights_config", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("end_date >= start_date", name="ck_project_dates"),
        sa.CheckConstraint("estimated_hours > 0", name="ck_project_hours"),
        sa.CheckConstraint("budget_cents >= 0", name="ck_project_budget"),
        sa.CheckConstraint("min_daily_overlap_hours >= 0 AND min_daily_overlap_hours <= 24", name="ck_overlap"),
    )

    op.create_table(
        "talent_language_directions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("talent_id", sa.Integer(), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_language", sa.String(10), nullable=False),
        sa.Column("target_language", sa.String(10), nullable=False),
        sa.Column("certification_level", sa.String(32), nullable=False, server_default="'none'"),
        sa.Column("certification_score", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("talent_id", "source_language", "target_language", name="uq_talent_lang_dir"),
        sa.CheckConstraint("certification_score >= 0 AND certification_score <= 100", name="ck_cert_score"),
    )

    op.create_table(
        "talent_domains",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("talent_id", sa.Integer(), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("domain_name", sa.String(100), nullable=False),
        sa.Column("experience_years", sa.Float(), nullable=False, server_default="0"),
        sa.UniqueConstraint("talent_id", "domain_name", name="uq_talent_domain"),
        sa.CheckConstraint("experience_years >= 0", name="ck_domain_years"),
    )

    op.create_table(
        "talent_blocked_clients",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("talent_id", sa.Integer(), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_name", sa.String(200), nullable=False),
        sa.UniqueConstraint("talent_id", "client_name", name="uq_talent_blocked_client"),
    )

    op.create_table(
        "match_tasks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="'pending'"),
        sa.Column("results", sa.JSON(), nullable=True),
        sa.Column("unmet_conditions", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_match_task_project", "match_tasks", ["project_id"])

    op.create_table(
        "capacity_allocations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("talent_id", sa.Integer(), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("hours_allocated", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("talent_id", "project_id", "week_start", name="uq_talent_proj_week"),
        sa.CheckConstraint("hours_allocated >= 0", name="ck_alloc_hours"),
    )
    op.create_index("ix_alloc_talent_week", "capacity_allocations", ["talent_id", "week_start"])

    op.create_table(
        "published_plans",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("talent_id", sa.Integer(), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_task_id", sa.Integer(), sa.ForeignKey("match_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("total_hours", sa.Float(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="'active'"),
        sa.Column("published_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("released_at", sa.DateTime(), nullable=True),
        sa.Column("release_reason", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.CheckConstraint("total_hours > 0", name="ck_plan_hours"),
    )
    op.create_index("ix_plan_project", "published_plans", ["project_id"])
    op.create_index("ix_plan_talent_status", "published_plans", ["talent_id", "status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("old_values", sa.JSON(), nullable=True),
        sa.Column("new_values", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_audit_entity", "audit_logs", ["entity_type", "entity_id"])
    op.create_index("ix_audit_action", "audit_logs", ["action"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("published_plans")
    op.drop_table("capacity_allocations")
    op.drop_table("match_tasks")
    op.drop_table("talent_blocked_clients")
    op.drop_table("talent_domains")
    op.drop_table("talent_language_directions")
    op.drop_table("projects")
    op.drop_table("talents")
