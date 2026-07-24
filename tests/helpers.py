"""Factory helpers for building talents and projects in tests."""
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.models import (
    Project,
    Talent,
    TalentBlockedClient,
    TalentDomain,
    TalentLanguageDirection,
)


def make_talent(
    db: Session,
    name: str = "Test Talent",
    native_language: str = "zh",
    timezone: str = "Asia/Shanghai",
    hourly_rate_cents: int = 30000,
    weekly_capacity_hours: float = 40,
    historical_rating: int = 90,
    is_active: bool = True,
    directions: list[tuple[str, str, str, int]] | None = None,
    domains: list[tuple[str, float]] | None = None,
    blocked_clients: list[str] | None = None,
) -> Talent:
    talent = Talent(
        name=name,
        native_language=native_language,
        timezone=timezone,
        hourly_rate_cents=hourly_rate_cents,
        weekly_capacity_hours=weekly_capacity_hours,
        historical_rating=historical_rating,
        is_active=is_active,
    )
    db.add(talent)
    db.flush()
    for src, tgt, cert, score in directions or [("en", "zh", "expert", 90)]:
        db.add(TalentLanguageDirection(
            talent_id=talent.id, source_language=src, target_language=tgt,
            certification_level=cert, certification_score=score,
        ))
    for dom, yrs in domains or [("technology", 5)]:
        db.add(TalentDomain(talent_id=talent.id, domain_name=dom, experience_years=yrs))
    for client in blocked_clients or []:
        db.add(TalentBlockedClient(talent_id=talent.id, client_name=client))
    db.commit()
    db.refresh(talent)
    return talent


def make_project(
    db: Session,
    name: str = "Test Project",
    client_name: str = "Acme Corp",
    source_language: str = "en",
    target_language: str = "zh",
    domain: str = "technology",
    start_offset: int = 7,
    end_offset: int = 21,
    estimated_hours: float = 40,
    budget_cents: int = 2000000,
    min_certification_level: str = "professional",
    min_daily_overlap_hours: float = 2,
    timezone: str = "Asia/Shanghai",
    weights_config: dict[str, Any] | None = None,
    required_role: str = "translator",
    start_date: date | None = None,
    end_date: date | None = None,
) -> Project:
    today = date.today()
    start = start_date or (today + timedelta(days=start_offset))
    end = end_date or (today + timedelta(days=end_offset))
    project = Project(
        name=name,
        client_name=client_name,
        source_language=source_language,
        target_language=target_language,
        domain=domain,
        start_date=start,
        end_date=end,
        estimated_hours=estimated_hours,
        budget_cents=budget_cents,
        required_role=required_role,
        min_certification_level=min_certification_level,
        min_daily_overlap_hours=min_daily_overlap_hours,
        timezone=timezone,
        weights_config=weights_config,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def one_week(offset_weeks: int = 1) -> tuple[date, date]:
    """Return (Monday, Friday) of an ISO week ``offset_weeks`` weeks from now."""
    from app.services.timezone_utils import iso_week_start

    monday = iso_week_start(date.today()) + timedelta(weeks=offset_weeks)
    return monday, monday + timedelta(days=4)
