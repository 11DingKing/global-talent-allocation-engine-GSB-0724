"""Shared enums and constants for the talent allocation domain."""

# Languages covered by seed data / matching. Extendable; not enforced as a DB enum
# so new IANA-style language tags can be added without a migration.
LANGUAGE_CHOICES = {"zh", "en", "ja", "ko", "ru", "kk"}

# Certification ladder, ordered by rank. Higher rank satisfies lower requirements.
CERT_LEVELS: dict[str, int] = {
    "none": 0,
    "basic": 1,
    "professional": 2,
    "expert": 3,
    "master": 4,
}

ROLE_CHOICES = {"translator", "reviewer", "interpreter", "proofreader", "project_manager"}

# Project lifecycle:
#   draft -> matching -> matched -> published -> in_progress -> completed
#   any active state -> cancelled
PROJECT_STATUS_CHOICES = {
    "draft",
    "matching",
    "matched",
    "published",
    "in_progress",
    "completed",
    "cancelled",
}

TASK_STATUS_CHOICES = {"pending", "processing", "completed", "failed"}

# active  = capacity currently reserved
# released = capacity freed (cancel / superseded)
PLAN_STATUS_CHOICES = {"active", "released", "superseded"}

# Score dimensions used everywhere (weights, breakdown, config).
SCORE_DIMENSIONS = ("domain", "timezone", "budget", "rating", "load")


def cert_rank(level: str) -> int:
    """Numeric rank of a certification level; unknown levels rank as 0 (none)."""
    return CERT_LEVELS.get((level or "").lower().strip(), 0)
