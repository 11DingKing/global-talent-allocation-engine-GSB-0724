from datetime import date, timedelta
from sqlalchemy.orm import Session

from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient,
    Project,
)


def make_talent(
    db: Session,
    name: str = "Test Talent",
    native_language: str = "zh",
    timezone: str = "Asia/Shanghai",
    hourly_rate_cents: int = 30000,
    weekly_capacity_hours: float = 40,
    historical_rating: int = 85,
    directions: list[tuple] = None,
    domains: list[tuple] = None,
    blocked_clients: list[str] = None,
    is_active: bool = True,
) -> Talent:
    t = Talent(
        name=name,
        native_language=native_language,
        timezone=timezone,
        hourly_rate_cents=hourly_rate_cents,
        weekly_capacity_hours=weekly_capacity_hours,
        historical_rating=historical_rating,
        is_active=is_active,
    )
    db.add(t)
    db.flush()
    if directions:
        for src, tgt, cert, score in directions:
            db.add(TalentLanguageDirection(
                talent_id=t.id, source_language=src, target_language=tgt,
                certification_level=cert, certification_score=score,
            ))
    if domains:
        for dname, yrs in domains:
            db.add(TalentDomain(talent_id=t.id, domain_name=dname, experience_years=yrs))
    if blocked_clients:
        for cname in blocked_clients:
            db.add(TalentBlockedClient(talent_id=t.id, client_name=cname))
    db.flush()
    return t


def make_project(
    db: Session,
    name: str = "Test Project",
    client_name: str = "TestClient",
    source_language: str = "en",
    target_language: str = "zh",
    domain: str = "technology",
    start_date: date = None,
    end_date: date = None,
    estimated_hours: float = 40,
    budget_cents: int = 1500000,
    required_role: str = "translator",
    min_certification_level: str = "professional",
    min_daily_overlap_hours: float = 2.0,
    timezone: str = "Asia/Shanghai",
    weights_config: dict = None,
    status: str = "draft",
) -> Project:
    if start_date is None:
        start_date = date.today() + timedelta(days=7)
    if end_date is None:
        end_date = start_date + timedelta(days=14)
    p = Project(
        name=name, client_name=client_name,
        source_language=source_language, target_language=target_language,
        domain=domain, start_date=start_date, end_date=end_date,
        estimated_hours=estimated_hours, budget_cents=budget_cents,
        required_role=required_role, min_certification_level=min_certification_level,
        min_daily_overlap_hours=min_daily_overlap_hours,
        timezone=timezone, weights_config=weights_config, status=status,
    )
    db.add(p)
    db.flush()
    return p
