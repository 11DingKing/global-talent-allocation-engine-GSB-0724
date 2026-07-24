"""Idempotent seed data covering zh/en/ja/ko/ru/kk language directions.

Run with: ``python -m seeds.seed`` (schema must already exist via Alembic).
"""
from __future__ import annotations

from datetime import date, timedelta

from app.db.session import SessionLocal
from app.models.models import (
    Project,
    Talent,
    TalentBlockedClient,
    TalentDomain,
    TalentLanguageDirection,
)

# (name, native, tz, rate_cents, weekly_hours, rating, [(src,tgt,cert,score)...], [(domain,yrs)...], [blocked])
SEED_TALENTS = [
    ("Zhang Wei", "zh", "Asia/Shanghai", 35000, 40, 92,
     [("en", "zh", "expert", 90), ("zh", "en", "professional", 82)],
     [("legal", 8), ("finance", 5), ("technology", 3)], []),
    ("Li Na", "zh", "Asia/Shanghai", 28000, 40, 88,
     [("en", "zh", "professional", 85), ("ja", "zh", "professional", 80)],
     [("medical", 6), ("technology", 4), ("marketing", 3)], ["CompetitorX Inc"]),
    ("John Smith", "en", "America/New_York", 50000, 40, 95,
     [("zh", "en", "master", 95), ("ja", "en", "expert", 88), ("ko", "en", "professional", 75)],
     [("legal", 12), ("finance", 10), ("technology", 7)], []),
    ("Emily Chen", "en", "Europe/London", 45000, 35, 90,
     [("zh", "en", "expert", 90), ("ru", "en", "professional", 78)],
     [("finance", 9), ("legal", 5)], []),
    ("Tanaka Yuki", "ja", "Asia/Tokyo", 38000, 40, 87,
     [("zh", "ja", "professional", 80), ("en", "ja", "expert", 89)],
     [("technology", 7), ("gaming", 5), ("marketing", 4)], []),
    ("Sato Kenji", "ja", "Asia/Tokyo", 42000, 40, 91,
     [("en", "ja", "master", 93), ("ko", "ja", "basic", 50)],
     [("legal", 9), ("patent", 7), ("finance", 4)], ["OldClient Ltd"]),
    ("Park Min-Ji", "ko", "Asia/Seoul", 32000, 40, 85,
     [("en", "ko", "professional", 82), ("zh", "ko", "professional", 78)],
     [("technology", 6), ("entertainment", 5), ("e-commerce", 3)], []),
    ("Kim Soo-Jin", "ko", "Asia/Seoul", 36000, 30, 89,
     [("en", "ko", "expert", 88), ("ja", "ko", "professional", 75)],
     [("medical", 8), ("legal", 4)], []),
    ("Elena Petrova", "ru", "Europe/Moscow", 25000, 40, 84,
     [("en", "ru", "professional", 80), ("zh", "ru", "basic", 45)],
     [("energy", 10), ("mining", 7), ("legal", 3)], []),
    ("Dmitri Volkov", "ru", "Europe/Moscow", 30000, 40, 86,
     [("en", "ru", "expert", 87), ("kk", "ru", "professional", 75)],
     [("technology", 8), ("cybersecurity", 6), ("finance", 4)], []),
    ("Aigul Nurlanova", "kk", "Asia/Almaty", 22000, 40, 82,
     [("ru", "kk", "expert", 86), ("en", "kk", "professional", 72), ("zh", "kk", "basic", 40)],
     [("energy", 6), ("mining", 5), ("agriculture", 3)], []),
    ("Bauyrzhan Omarov", "kk", "Asia/Almaty", 26000, 35, 79,
     [("en", "kk", "professional", 74), ("ru", "kk", "master", 91), ("zh", "kk", "professional", 68)],
     [("legal", 7), ("government", 5), ("energy", 4)], []),
    ("Wang Fang", "zh", "Asia/Shanghai", 40000, 40, 94,
     [("en", "zh", "master", 96), ("ru", "zh", "professional", 78), ("kk", "zh", "basic", 42)],
     [("legal", 10), ("patent", 8), ("finance", 6), ("technology", 4)], []),
]

# (name, client, src, tgt, domain, start_offset, end_offset, hours, budget_cents, role, min_cert, overlap, tz)
SEED_PROJECTS = [
    ("Tech Localization - Mobile App EN->ZH", "GlobalTech Corp", "en", "zh", "technology",
     7, 21, 60, 2500000, "translator", "professional", 3, "Asia/Shanghai"),
    ("Legal Contract Review ZH->EN", "LawFirm International", "zh", "en", "legal",
     14, 45, 120, 7000000, "translator", "expert", 4, "Asia/Shanghai"),
    ("Gaming Content EN->JA", "GameStudio Japan", "en", "ja", "gaming",
     3, 31, 80, 3500000, "translator", "professional", 2, "Asia/Tokyo"),
    ("Energy Sector Report EN->RU", "EnergyInvest Ltd", "en", "ru", "energy",
     5, 19, 50, 1500000, "translator", "professional", 2, "Europe/Moscow"),
    ("Mining Documentation RU->KK", "KazMining JSC", "ru", "kk", "mining",
     10, 38, 70, 1800000, "translator", "professional", 3, "Asia/Almaty"),
    ("Medical Device Manual EN->KO", "MediTech Korea", "en", "ko", "medical",
     7, 28, 55, 2200000, "translator", "professional", 3, "Asia/Seoul"),
    ("Korean Drama Subtitles JA->KO", "Hallyu Media", "ja", "ko", "entertainment",
     4, 25, 45, 1600000, "translator", "professional", 4, "Asia/Seoul"),
    ("Cross-border E-commerce ZH->KO", "TradeBridge", "zh", "ko", "e-commerce",
     6, 27, 40, 1400000, "translator", "professional", 3, "Asia/Seoul"),
]


def seed() -> None:
    db = SessionLocal()
    try:
        if db.query(Talent).count() > 0:
            print(f"[seed] talents already present ({db.query(Talent).count()}); skipping")
            return

        for name, native, tz, rate, hours, rating, dirs, domains, blocked in SEED_TALENTS:
            t = Talent(
                name=name,
                native_language=native,
                timezone=tz,
                hourly_rate_cents=rate,
                weekly_capacity_hours=hours,
                historical_rating=rating,
            )
            db.add(t)
            db.flush()
            for src, tgt, cert, score in dirs:
                db.add(TalentLanguageDirection(
                    talent_id=t.id, source_language=src, target_language=tgt,
                    certification_level=cert, certification_score=score,
                ))
            for dom, yrs in domains:
                db.add(TalentDomain(talent_id=t.id, domain_name=dom, experience_years=yrs))
            for client in blocked:
                db.add(TalentBlockedClient(talent_id=t.id, client_name=client))

        today = date.today()
        for name, client, src, tgt, domain, so, eo, hours, budget, role, cert, overlap, tz in SEED_PROJECTS:
            db.add(Project(
                name=name, client_name=client, source_language=src, target_language=tgt,
                domain=domain, start_date=today + timedelta(days=so), end_date=today + timedelta(days=eo),
                estimated_hours=hours, budget_cents=budget, required_role=role,
                min_certification_level=cert, min_daily_overlap_hours=overlap, timezone=tz,
            ))

        db.commit()
        print(f"[seed] inserted {len(SEED_TALENTS)} talents and {len(SEED_PROJECTS)} projects")
        directions = sorted({f"{s}->{t}" for _, _, _, _, _, _, dirs, _, _ in SEED_TALENTS for s, t, *_ in dirs})
        print(f"[seed] language directions covered: {', '.join(directions)}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
