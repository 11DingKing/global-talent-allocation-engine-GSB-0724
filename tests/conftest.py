import os
import sys
import tempfile

# Use a file-based SQLite database for tests BEFORE importing app
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
_TMP_DB.close()
os.environ["GTAE_DATABASE_URL"] = f"sqlite:///{_TMP_DB.name}"
os.environ["GTAE_REDIS_URL"] = "redis://localhost:6379/9"

# Ensure project root on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

from app.celery_app import celery_app
celery_app.conf.task_always_eager = True
celery_app.conf.task_eager_propagates = True


@pytest.fixture(scope="session")
def db_path():
    return _TMP_DB.name


@pytest.fixture(scope="session")
def engine():
    from app.config import get_settings
    settings = get_settings()
    eng = create_engine(settings.database_url, future=True)
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(engine):
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = Session()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(autouse=True)
def _clean_tables(engine):
    yield
    from sqlalchemy import text
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM allocations"))
        conn.execute(text("DELETE FROM match_results"))
        conn.execute(text("DELETE FROM match_tasks"))
        conn.execute(text("DELETE FROM audit_logs"))
        conn.execute(text("DELETE FROM client_blacklist"))
        conn.execute(text("DELETE FROM certifications"))
        conn.execute(text("DELETE FROM domain_experiences"))
        conn.execute(text("DELETE FROM language_directions"))
        conn.execute(text("DELETE FROM projects"))
        conn.execute(text("DELETE FROM talents"))


@pytest.fixture()
def client(engine):
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    def _get_db():
        s = TestingSession()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def talent_factory(db_session):
    from app.models.talent import (
        Certification,
        ClientBlacklist,
        DomainExperience,
        LanguageDirection,
        Talent,
    )

    def _make(**overrides):
        data = dict(
            name="Test Talent",
            native_language="zh",
            timezone="Asia/Shanghai",
            weekly_capacity_hours=40.0,
            hourly_rate_cents=4000,
            historical_rating=4.0,
        )
        data.update(overrides)
        directions = data.pop("directions", [("zh", "en")])
        domains = data.pop("domains", [("tech", 5, 4)])
        certs = data.pop("certs", [("CATTI", 4, None)])
        blacklist = data.pop("blacklist", [])
        t = Talent(**data)
        for s, tgt in directions:
            t.language_directions.append(LanguageDirection(source_language=s, target_language=tgt))
        for dom, yrs, lvl in domains:
            t.domain_experiences.append(DomainExperience(domain=dom, years=yrs, level=lvl))
        for ct, lv, exp in certs:
            t.certifications.append(Certification(cert_type=ct, level=lv, expires_at=exp))
        for cid in blacklist:
            t.blacklisted_clients.append(ClientBlacklist(client_id=cid))
        db_session.add(t)
        db_session.flush()
        return t

    return _make


@pytest.fixture()
def project_factory(db_session):
    from app.models.project import Project
    from datetime import date, timedelta

    def _make(**overrides):
        today = overrides.pop("today", date.today())
        data = dict(
            name="Test Project",
            client_id="client-1",
            source_language="zh",
            target_language="en",
            domain="tech",
            start_date=today,
            end_date=today + timedelta(days=14),
            estimated_hours=40.0,
            budget_cents=200000,
            required_role="translator",
            min_certification_level=3,
            min_daily_overlap_hours=2.0,
            project_timezone="Asia/Shanghai",
        )
        data.update(overrides)
        p = Project(**data)
        db_session.add(p)
        db_session.flush()
        return p

    return _make
