from datetime import date, timedelta
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal, Base, engine
from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient,
    Project,
)

SEED_TALENTS = [
    {
        "name": "Zhang Wei",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "hourly_rate_cents": 35000,
        "weekly_capacity_hours": 40,
        "historical_rating": 92,
        "language_directions": [
            ("en", "zh", "expert", 90),
            ("zh", "en", "professional", 82),
        ],
        "domains": [("legal", 8), ("finance", 5), ("technology", 3)],
        "blocked_clients": [],
    },
    {
        "name": "Li Na",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "hourly_rate_cents": 28000,
        "weekly_capacity_hours": 40,
        "historical_rating": 88,
        "language_directions": [
            ("en", "zh", "professional", 85),
            ("ja", "zh", "professional", 80),
        ],
        "domains": [("medical", 6), ("technology", 4), ("marketing", 3)],
        "blocked_clients": ["CompetitorX Inc"],
    },
    {
        "name": "John Smith",
        "native_language": "en",
        "timezone": "America/New_York",
        "hourly_rate_cents": 50000,
        "weekly_capacity_hours": 40,
        "historical_rating": 95,
        "language_directions": [
            ("zh", "en", "master", 95),
            ("ja", "en", "expert", 88),
            ("ko", "en", "professional", 75),
        ],
        "domains": [("legal", 12), ("finance", 10), ("technology", 7)],
        "blocked_clients": [],
    },
    {
        "name": "Emily Chen",
        "native_language": "en",
        "timezone": "Europe/London",
        "hourly_rate_cents": 45000,
        "weekly_capacity_hours": 35,
        "historical_rating": 90,
        "language_directions": [
            ("zh", "en", "expert", 90),
            ("ru", "en", "professional", 78),
        ],
        "domains": [("finance", 9), ("legal", 5)],
        "blocked_clients": [],
    },
    {
        "name": "Tanaka Yuki",
        "native_language": "ja",
        "timezone": "Asia/Tokyo",
        "hourly_rate_cents": 38000,
        "weekly_capacity_hours": 40,
        "historical_rating": 87,
        "language_directions": [
            ("zh", "ja", "professional", 80),
            ("en", "ja", "expert", 89),
        ],
        "domains": [("technology", 7), ("gaming", 5), ("marketing", 4)],
        "blocked_clients": [],
    },
    {
        "name": "Sato Kenji",
        "native_language": "ja",
        "timezone": "Asia/Tokyo",
        "hourly_rate_cents": 42000,
        "weekly_capacity_hours": 40,
        "historical_rating": 91,
        "language_directions": [
            ("en", "ja", "master", 93),
            ("ko", "ja", "basic", 50),
        ],
        "domains": [("legal", 9), ("patent", 7), ("finance", 4)],
        "blocked_clients": ["OldClient Ltd"],
    },
    {
        "name": "Park Min-Ji",
        "native_language": "ko",
        "timezone": "Asia/Seoul",
        "hourly_rate_cents": 32000,
        "weekly_capacity_hours": 40,
        "historical_rating": 85,
        "language_directions": [
            ("en", "ko", "professional", 82),
            ("zh", "ko", "professional", 78),
        ],
        "domains": [("technology", 6), ("entertainment", 5), ("e-commerce", 3)],
        "blocked_clients": [],
    },
    {
        "name": "Kim Soo-Jin",
        "native_language": "ko",
        "timezone": "Asia/Seoul",
        "hourly_rate_cents": 36000,
        "weekly_capacity_hours": 30,
        "historical_rating": 89,
        "language_directions": [
            ("en", "ko", "expert", 88),
            ("ja", "ko", "professional", 75),
        ],
        "domains": [("medical", 8), ("legal", 4)],
        "blocked_clients": [],
    },
    {
        "name": "Elena Petrova",
        "native_language": "ru",
        "timezone": "Europe/Moscow",
        "hourly_rate_cents": 25000,
        "weekly_capacity_hours": 40,
        "historical_rating": 84,
        "language_directions": [
            ("en", "ru", "professional", 80),
            ("zh", "ru", "basic", 45),
        ],
        "domains": [("energy", 10), ("mining", 7), ("legal", 3)],
        "blocked_clients": [],
    },
    {
        "name": "Dmitri Volkov",
        "native_language": "ru",
        "timezone": "Europe/Moscow",
        "hourly_rate_cents": 30000,
        "weekly_capacity_hours": 40,
        "historical_rating": 86,
        "language_directions": [
            ("en", "ru", "expert", 87),
            ("kk", "ru", "professional", 75),
        ],
        "domains": [("technology", 8), ("cybersecurity", 6), ("finance", 4)],
        "blocked_clients": [],
    },
    {
        "name": "Aigul Nurlanova",
        "native_language": "kk",
        "timezone": "Asia/Almaty",
        "hourly_rate_cents": 22000,
        "weekly_capacity_hours": 40,
        "historical_rating": 82,
        "language_directions": [
            ("ru", "kk", "expert", 86),
            ("en", "kk", "professional", 72),
            ("zh", "kk", "basic", 40),
        ],
        "domains": [("energy", 6), ("mining", 5), ("agriculture", 3)],
        "blocked_clients": [],
    },
    {
        "name": "Bauyrzhan Omarov",
        "native_language": "kk",
        "timezone": "Asia/Almaty",
        "hourly_rate_cents": 26000,
        "weekly_capacity_hours": 35,
        "historical_rating": 79,
        "language_directions": [
            ("en", "kk", "professional", 74),
            ("ru", "kk", "master", 91),
            ("zh", "kk", "professional", 68),
        ],
        "domains": [("legal", 7), ("government", 5), ("energy", 4)],
        "blocked_clients": [],
    },
    {
        "name": "Wang Fang",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "hourly_rate_cents": 40000,
        "weekly_capacity_hours": 40,
        "historical_rating": 94,
        "language_directions": [
            ("en", "zh", "master", 96),
            ("ru", "zh", "professional", 78),
            ("kk", "zh", "basic", 42),
        ],
        "domains": [("legal", 10), ("patent", 8), ("finance", 6), ("technology", 4)],
        "blocked_clients": [],
    },
]

SEED_PROJECTS = [
    {
        "name": "Tech Localization - Mobile App EN->ZH",
        "client_name": "GlobalTech Corp",
        "source_language": "en",
        "target_language": "zh",
        "domain": "technology",
        "start_date": date.today() + timedelta(days=7),
        "end_date": date.today() + timedelta(days=21),
        "estimated_hours": 60,
        "budget_cents": 2500000,
        "required_role": "translator",
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 3,
        "timezone": "Asia/Shanghai",
    },
    {
        "name": "Legal Contract Review ZH->EN",
        "client_name": "LawFirm International",
        "source_language": "zh",
        "target_language": "en",
        "domain": "legal",
        "start_date": date.today() + timedelta(days=14),
        "end_date": date.today() + timedelta(days=45),
        "estimated_hours": 120,
        "budget_cents": 7000000,
        "required_role": "translator",
        "min_certification_level": "expert",
        "min_daily_overlap_hours": 4,
        "timezone": "Asia/Shanghai",
    },
    {
        "name": "Gaming Content EN->JA",
        "client_name": "GameStudio Japan",
        "source_language": "en",
        "target_language": "ja",
        "domain": "gaming",
        "start_date": date.today() + timedelta(days=3),
        "end_date": date.today() + timedelta(days=31),
        "estimated_hours": 80,
        "budget_cents": 3500000,
        "required_role": "translator",
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 2,
        "timezone": "Asia/Tokyo",
    },
    {
        "name": "Energy Sector Report EN->RU",
        "client_name": "EnergyInvest Ltd",
        "source_language": "en",
        "target_language": "ru",
        "domain": "energy",
        "start_date": date.today() + timedelta(days=5),
        "end_date": date.today() + timedelta(days=19),
        "estimated_hours": 50,
        "budget_cents": 1500000,
        "required_role": "translator",
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 2,
        "timezone": "Europe/Moscow",
    },
    {
        "name": "Mining Documentation RU->KK",
        "client_name": "KazMining JSC",
        "source_language": "ru",
        "target_language": "kk",
        "domain": "mining",
        "start_date": date.today() + timedelta(days=10),
        "end_date": date.today() + timedelta(days=38),
        "estimated_hours": 70,
        "budget_cents": 1800000,
        "required_role": "translator",
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 3,
        "timezone": "Asia/Almaty",
    },
    {
        "name": "Medical Device Manual EN->KO",
        "client_name": "MediTech Korea",
        "source_language": "en",
        "target_language": "ko",
        "domain": "medical",
        "start_date": date.today() + timedelta(days=7),
        "end_date": date.today() + timedelta(days=28),
        "estimated_hours": 55,
        "budget_cents": 2200000,
        "required_role": "translator",
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 3,
        "timezone": "Asia/Seoul",
    },
]


def seed():
    db = SessionLocal()
    try:
        existing = db.query(Talent).count()
        if existing > 0:
            print(f"[seed] talents already exist ({existing}), skipping seed")
            return

        for t_data in SEED_TALENTS:
            t = Talent(
                name=t_data["name"],
                native_language=t_data["native_language"],
                timezone=t_data["timezone"],
                hourly_rate_cents=t_data["hourly_rate_cents"],
                weekly_capacity_hours=t_data["weekly_capacity_hours"],
                historical_rating=t_data["historical_rating"],
            )
            db.add(t)
            db.flush()
            for src, tgt, cert, score in t_data["language_directions"]:
                db.add(TalentLanguageDirection(
                    talent_id=t.id, source_language=src, target_language=tgt,
                    certification_level=cert, certification_score=score,
                ))
            for d_name, yrs in t_data["domains"]:
                db.add(TalentDomain(talent_id=t.id, domain_name=d_name, experience_years=yrs))
            for c_name in t_data["blocked_clients"]:
                db.add(TalentBlockedClient(talent_id=t.id, client_name=c_name))

        for p_data in SEED_PROJECTS:
            db.add(Project(**p_data))

        db.commit()
        print(f"[seed] inserted {len(SEED_TALENTS)} talents and {len(SEED_PROJECTS)} projects")
        for t in SEED_TALENTS:
            dirs = ", ".join(f"{s}->{d}" for s, d, *_ in t["language_directions"])
            print(f"  - {t['name']} ({t['native_language']}): {dirs}")
    finally:
        db.close()


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    seed()
