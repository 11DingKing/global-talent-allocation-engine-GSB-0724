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
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("native_language", sa.String(16), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("weekly_capacity_hours", sa.Float, nullable=False),
        sa.Column("hourly_rate_cents", sa.Integer, nullable=False),
        sa.Column("historical_rating", sa.Float, nullable=False, server_default="0"),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )

    op.create_table(
        "language_directions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_language", sa.String(16), nullable=False),
        sa.Column("target_language", sa.String(16), nullable=False),
    )
    op.create_index("ix_lang_dir_talent", "language_directions", ["talent_id"])

    op.create_table(
        "domain_experiences",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False),
        sa.Column("years", sa.Float, nullable=False),
        sa.Column("level", sa.Integer, nullable=False),
    )
    op.create_index("ix_domain_talent", "domain_experiences", ["talent_id"])

    op.create_table(
        "certifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cert_type", sa.String(64), nullable=False),
        sa.Column("level", sa.Integer, nullable=False),
        sa.Column("expires_at", sa.Date, nullable=True),
    )
    op.create_index("ix_cert_talent", "certifications", ["talent_id"])

    op.create_table(
        "client_blacklist",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("reason", sa.Text, nullable=True),
    )
    op.create_index("ix_blacklist_talent", "client_blacklist", ["talent_id"])

    op.create_table(
        "projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("client_id", sa.String(64), nullable=False),
        sa.Column("source_language", sa.String(16), nullable=False),
        sa.Column("target_language", sa.String(16), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("estimated_hours", sa.Float, nullable=False),
        sa.Column("budget_cents", sa.Integer, nullable=False),
        sa.Column("required_role", sa.String(64), nullable=False),
        sa.Column("min_certification_level", sa.Integer, nullable=False, server_default="1"),
        sa.Column("min_daily_overlap_hours", sa.Float, nullable=False, server_default="0"),
        sa.Column("project_timezone", sa.String(64), nullable=False, server_default="Asia/Shanghai"),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.Column("cancelled_at", sa.DateTime, nullable=True),
    )

    op.create_table(
        "match_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("weights", sa.JSON, nullable=False),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("no_candidate_reason", sa.JSON, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("started_at", sa.DateTime, nullable=True),
        sa.Column("completed_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_match_task_project", "match_tasks", ["project_id"])

    op.create_table(
        "match_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_task_id", sa.String(36), sa.ForeignKey("match_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("talent_name", sa.String(128), nullable=False),
        sa.Column("passed", sa.Boolean, nullable=False),
        sa.Column("total_score", sa.Float, nullable=False, server_default="0"),
        sa.Column("sub_scores", sa.JSON, nullable=False),
        sa.Column("filter_failures", sa.JSON, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
    )
    op.create_index("ix_match_result_task", "match_results", ["match_task_id"])

    op.create_table(
        "allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("talent_id", sa.String(36), sa.ForeignKey("talents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_task_id", sa.String(36), sa.ForeignKey("match_tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("weekly_hours", sa.JSON, nullable=False),
        sa.Column("total_hours", sa.Float, nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("cancelled_at", sa.DateTime, nullable=True),
        sa.Column("cancel_reason", sa.String(256), nullable=True),
    )
    op.create_index("ix_alloc_project", "allocations", ["project_id"])
    op.create_index("ix_alloc_talent", "allocations", ["talent_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("before_state", sa.JSON, nullable=True),
        sa.Column("after_state", sa.JSON, nullable=True),
        sa.Column("actor", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_audit_entity", "audit_logs", ["entity_type", "entity_id"])


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("allocations")
    op.drop_table("match_results")
    op.drop_table("match_tasks")
    op.drop_table("projects")
    op.drop_table("client_blacklist")
    op.drop_table("certifications")
    op.drop_table("domain_experiences")
    op.drop_table("language_directions")
    op.drop_table("talents")
