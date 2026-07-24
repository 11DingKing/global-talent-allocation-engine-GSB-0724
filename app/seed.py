"""Seed database with sample talents covering zh/en/ja/ko/ru/kk language directions."""
from datetime import date, timedelta

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models.project import Project
from app.models.talent import (
    Certification,
    ClientBlacklist,
    DomainExperience,
    LanguageDirection,
    Talent,
)

LANG_PAIRS = [
    ("zh", "en"),
    ("en", "zh"),
    ("zh", "ja"),
    ("ja", "zh"),
    ("zh", "ko"),
    ("ko", "zh"),
    ("zh", "ru"),
    ("ru", "zh"),
    ("zh", "kk"),
    ("kk", "zh"),
    ("en", "ja"),
    ("ru", "kk"),
]

TALENTS = [
    {
        "name": "Zhang Wei",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 4500,
        "historical_rating": 4.7,
        "directions": [("zh", "en"), ("en", "zh")],
        "domains": [("tech", 8, 5), ("legal", 4, 3)],
        "certs": [("ATA", 4, None)],
        "blacklist": [],
    },
    {
        "name": "Li Na",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "weekly_capacity_hours": 35,
        "hourly_rate_cents": 3800,
        "historical_rating": 4.5,
        "directions": [("zh", "ja"), ("ja", "zh"), ("zh", "en")],
        "domains": [("tech", 5, 4), ("marketing", 6, 4)],
        "certs": [("CATTI", 3, None)],
        "blacklist": [("client-evil-corp", "rate dispute")],
    },
    {
        "name": "Wang Fang",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "weekly_capacity_hours": 30,
        "hourly_rate_cents": 5200,
        "historical_rating": 4.9,
        "directions": [("zh", "ko"), ("ko", "zh")],
        "domains": [("legal", 10, 5), ("medical", 6, 4)],
        "certs": [("CATTI", 5, None)],
        "blacklist": [],
    },
    {
        "name": "Chen Jie",
        "native_language": "zh",
        "timezone": "Asia/Urumqi",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 3500,
        "historical_rating": 4.2,
        "directions": [("zh", "ru"), ("ru", "zh"), ("zh", "kk"), ("kk", "zh")],
        "domains": [("energy", 7, 4), ("legal", 3, 3)],
        "certs": [("CATTI", 3, None)],
        "blacklist": [],
    },
    {
        "name": "John Smith",
        "native_language": "en",
        "timezone": "America/New_York",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 8000,
        "historical_rating": 4.6,
        "directions": [("en", "zh"), ("zh", "en"), ("en", "ja")],
        "domains": [("finance", 12, 5), ("tech", 6, 4)],
        "certs": [("ATA", 5, None)],
        "blacklist": [],
    },
    {
        "name": "Tanaka Yuki",
        "native_language": "ja",
        "timezone": "Asia/Tokyo",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 6000,
        "historical_rating": 4.8,
        "directions": [("ja", "zh"), ("zh", "ja"), ("en", "ja")],
        "domains": [("tech", 9, 5), ("automotive", 8, 4)],
        "certs": [("JTA", 4, None)],
        "blacklist": [],
    },
    {
        "name": "Kim Min-jun",
        "native_language": "ko",
        "timezone": "Asia/Seoul",
        "weekly_capacity_hours": 35,
        "hourly_rate_cents": 4200,
        "historical_rating": 4.3,
        "directions": [("ko", "zh"), ("zh", "ko")],
        "domains": [("entertainment", 6, 4), ("tech", 4, 3)],
        "certs": [("KATA", 3, None)],
        "blacklist": [],
    },
    {
        "name": "Ivan Petrov",
        "native_language": "ru",
        "timezone": "Europe/Moscow",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 3200,
        "historical_rating": 4.4,
        "directions": [("ru", "zh"), ("zh", "ru"), ("ru", "kk")],
        "domains": [("energy", 11, 5), ("legal", 5, 3)],
        "certs": [("RU-translator", 4, None)],
        "blacklist": [],
    },
    {
        "name": "Aigul Nurlanova",
        "native_language": "kk",
        "timezone": "Asia/Almaty",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 2800,
        "historical_rating": 4.1,
        "directions": [("kk", "zh"), ("zh", "kk"), ("ru", "kk")],
        "domains": [("energy", 5, 3), ("government", 7, 4)],
        "certs": [("KZ-translator", 3, None)],
        "blacklist": [],
    },
    {
        "name": "Zhao Min (no cert)",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "weekly_capacity_hours": 20,
        "hourly_rate_cents": 2500,
        "historical_rating": 3.8,
        "directions": [("zh", "en")],
        "domains": [("general", 2, 2)],
        "certs": [],
        "blacklist": [],
    },
]


def seed():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing = db.scalar(select(Talent).limit(1))
        if existing is not None:
            print("Database already seeded; skipping.")
            return

        for spec in TALENTS:
            t = Talent(
                name=spec["name"],
                native_language=spec["native_language"],
                timezone=spec["timezone"],
                weekly_capacity_hours=spec["weekly_capacity_hours"],
                hourly_rate_cents=spec["hourly_rate_cents"],
                historical_rating=spec["historical_rating"],
            )
            for src, tgt in spec["directions"]:
                t.language_directions.append(LanguageDirection(source_language=src, target_language=tgt))
            for dom, yrs, lvl in spec["domains"]:
                t.domain_experiences.append(DomainExperience(domain=dom, years=yrs, level=lvl))
            for ct, lv, exp in spec["certs"]:
                t.certifications.append(Certification(cert_type=ct, level=lv, expires_at=exp))
            for cid, rsn in spec["blacklist"]:
                t.blacklisted_clients.append(ClientBlacklist(client_id=cid, reason=rsn))
            db.add(t)

        today = date.today()
        demo_project = Project(
            name="Demo ZH-EN Tech Localization",
            client_id="client-demo",
            source_language="zh",
            target_language="en",
            domain="tech",
            start_date=today,
            end_date=today + timedelta(days=21),
            estimated_hours=80,
            budget_cents=400000,
            required_role="translator",
            min_certification_level=3,
            min_daily_overlap_hours=2.0,
            project_timezone="Asia/Shanghai",
            status="draft",
        )
        db.add(demo_project)
        db.commit()
        print(f"Seeded {len(TALENTS)} talents and a demo project.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
