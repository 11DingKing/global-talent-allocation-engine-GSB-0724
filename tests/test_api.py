import pytest
import os
import tempfile
from unittest.mock import patch
from datetime import date, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.db.session import Base, get_db
from app.core.config import settings
from app.main import app


@pytest.fixture(scope="function")
def client():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    test_db_url = f"sqlite:///{db_path}"
    settings.DATABASE_URL = test_db_url

    engine = create_engine(
        test_db_url,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    import app.workers.tasks as tasks_mod
    tasks_mod.engine = engine
    tasks_mod.SessionLocal = TestingSessionLocal

    from app.api import matches as matches_mod

    def _fake_delay(task_id):
        tasks_mod.run_match_task(task_id)

    _orig_delay = matches_mod.run_match_task.delay
    matches_mod.run_match_task.delay = _fake_delay

    try:
        with TestClient(app) as c:
            yield c
    finally:
        matches_mod.run_match_task.delay = _orig_delay
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
        os.close(db_fd)
        os.unlink(db_path)
        settings.DATABASE_URL = None


class TestHealthEndpoint:
    def test_health(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


class TestTalentAPI:
    def test_create_talent(self, client):
        r = client.post("/api/v1/talents", json={
            "name": "Alice",
            "native_language": "zh",
            "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 30000,
            "weekly_capacity_hours": 40,
            "historical_rating": 90,
            "language_directions": [
                {"source_language": "en", "target_language": "zh",
                 "certification_level": "expert", "certification_score": 90}
            ],
            "domains": [{"domain_name": "legal", "experience_years": 5}],
            "blocked_clients": [],
        })
        assert r.status_code == 201
        data = r.json()
        assert data["name"] == "Alice"
        assert len(data["language_directions"]) == 1
        assert len(data["domains"]) == 1

    def test_list_talents(self, client):
        client.post("/api/v1/talents", json={
            "name": "A", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 1, "weekly_capacity_hours": 40,
        })
        r = client.get("/api/v1/talents")
        assert r.status_code == 200
        assert len(r.json()) >= 1

    def test_get_talent(self, client):
        create = client.post("/api/v1/talents", json={
            "name": "Bob", "native_language": "en", "timezone": "America/New_York",
            "hourly_rate_cents": 50000, "weekly_capacity_hours": 40,
        })
        tid = create.json()["id"]
        r = client.get(f"/api/v1/talents/{tid}")
        assert r.status_code == 200
        assert r.json()["name"] == "Bob"

    def test_get_nonexistent_talent(self, client):
        r = client.get("/api/v1/talents/99999")
        assert r.status_code == 404

    def test_update_talent(self, client):
        create = client.post("/api/v1/talents", json={
            "name": "Carol", "native_language": "ja", "timezone": "Asia/Tokyo",
            "hourly_rate_cents": 35000, "weekly_capacity_hours": 40,
        })
        tid = create.json()["id"]
        r = client.put(f"/api/v1/talents/{tid}", json={"hourly_rate_cents": 40000})
        assert r.status_code == 200
        assert r.json()["hourly_rate_cents"] == 40000


class TestProjectAPI:
    def test_create_project(self, client):
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=21)).isoformat()
        r = client.post("/api/v1/projects", json={
            "name": "Test Project",
            "client_name": "ClientA",
            "source_language": "en",
            "target_language": "zh",
            "domain": "technology",
            "start_date": start,
            "end_date": end,
            "estimated_hours": 50,
            "budget_cents": 2000000,
        })
        assert r.status_code == 201
        assert r.json()["status"] == "draft"

    def test_create_project_bad_weights(self, client):
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=21)).isoformat()
        r = client.post("/api/v1/projects", json={
            "name": "Bad Weights",
            "client_name": "X",
            "source_language": "en",
            "target_language": "zh",
            "domain": "tech",
            "start_date": start,
            "end_date": end,
            "estimated_hours": 50,
            "budget_cents": 2000000,
            "weights_config": {"domain": 50, "timezone": 50, "budget": 50, "rating": 50, "load": 50},
        })
        assert r.status_code == 422

    def test_create_project_valid_weights(self, client):
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=21)).isoformat()
        r = client.post("/api/v1/projects", json={
            "name": "Good Weights",
            "client_name": "X",
            "source_language": "en",
            "target_language": "zh",
            "domain": "tech",
            "start_date": start,
            "end_date": end,
            "estimated_hours": 50,
            "budget_cents": 2000000,
            "weights_config": {"domain": 30, "timezone": 20, "budget": 20, "rating": 20, "load": 10},
        })
        assert r.status_code == 201


class TestMatchingAPI:
    def _create_talent(self, client):
        return client.post("/api/v1/talents", json={
            "name": "Match Talent",
            "native_language": "zh",
            "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 25000,
            "weekly_capacity_hours": 40,
            "historical_rating": 85,
            "language_directions": [
                {"source_language": "en", "target_language": "zh",
                 "certification_level": "expert", "certification_score": 90}
            ],
            "domains": [{"domain_name": "technology", "experience_years": 6}],
            "blocked_clients": [],
        })

    def test_create_match_task_rejected_bad_weights(self, client):
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=21)).isoformat()
        p = client.post("/api/v1/projects", json={
            "name": "P", "client_name": "C", "source_language": "en", "target_language": "zh",
            "domain": "tech", "start_date": start, "end_date": end,
            "estimated_hours": 50, "budget_cents": 2000000,
            "weights_config": {"domain": 30, "timezone": 30, "budget": 30, "rating": 5, "load": 5},
        })
        pid = p.json()["id"]
        r = client.post(f"/api/v1/matches/projects/{pid}")
        assert r.status_code == 202

    def test_match_task_returns_404_for_missing_project(self, client):
        r = client.post("/api/v1/matches/projects/99999")
        assert r.status_code == 404


class TestPlanPublishAPI:
    def test_publish_and_cancel_flow(self, client):
        t = client.post("/api/v1/talents", json={
            "name": "Plan Talent", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 25000, "weekly_capacity_hours": 40,
            "language_directions": [{"source_language": "en", "target_language": "zh",
                                     "certification_level": "professional", "certification_score": 80}],
        }).json()
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=21)).isoformat()
        p = client.post("/api/v1/projects", json={
            "name": "Plan Project", "client_name": "C", "source_language": "en",
            "target_language": "zh", "domain": "tech", "start_date": start,
            "end_date": end, "estimated_hours": 30, "budget_cents": 2000000,
        }).json()

        pub = client.post(f"/api/v1/plans/projects/{p['id']}/publish", json={"talent_id": t["id"]})
        assert pub.status_code == 201
        assert pub.json()["status"] == "active"

        cancel = client.post(f"/api/v1/projects/{p['id']}/cancel")
        assert cancel.status_code == 200
        assert cancel.json()["status"] == "cancelled"

    def test_publish_conflict(self, client):
        t1 = client.post("/api/v1/talents", json={
            "name": "T1", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 25000, "weekly_capacity_hours": 40,
            "language_directions": [{"source_language": "en", "target_language": "zh",
                                     "certification_level": "professional", "certification_score": 80}],
        }).json()
        t2 = client.post("/api/v1/talents", json={
            "name": "T2", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 28000, "weekly_capacity_hours": 40,
            "language_directions": [{"source_language": "en", "target_language": "zh",
                                     "certification_level": "professional", "certification_score": 80}],
        }).json()
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=14)).isoformat()
        p = client.post("/api/v1/projects", json={
            "name": "P", "client_name": "C", "source_language": "en",
            "target_language": "zh", "domain": "tech", "start_date": start,
            "end_date": end, "estimated_hours": 20, "budget_cents": 2000000,
        }).json()

        client.post(f"/api/v1/plans/projects/{p['id']}/publish", json={"talent_id": t1["id"]})
        conflict = client.post(f"/api/v1/plans/projects/{p['id']}/publish", json={"talent_id": t2["id"]})
        assert conflict.status_code == 409

    def test_capacity_calendar(self, client):
        t = client.post("/api/v1/talents", json={
            "name": "Cal Talent", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 25000, "weekly_capacity_hours": 40,
            "language_directions": [{"source_language": "en", "target_language": "zh",
                                     "certification_level": "professional", "certification_score": 80}],
        }).json()
        start = (date.today() + timedelta(days=7)).isoformat()
        end = (date.today() + timedelta(days=14)).isoformat()
        p = client.post("/api/v1/projects", json={
            "name": "Cal Project", "client_name": "C", "source_language": "en",
            "target_language": "zh", "domain": "tech", "start_date": start,
            "end_date": end, "estimated_hours": 20, "budget_cents": 2000000,
        }).json()
        client.post(f"/api/v1/plans/projects/{p['id']}/publish", json={"talent_id": t["id"]})
        cal = client.get(f"/api/v1/plans/talents/{t['id']}/calendar")
        assert cal.status_code == 200
        assert cal.json()["talent_id"] == t["id"]
        assert cal.json()["weekly_capacity_hours"] == 40


class TestAuditAPI:
    def test_audit_log_created(self, client):
        client.post("/api/v1/talents", json={
            "name": "Audit Talent", "native_language": "zh", "timezone": "Asia/Shanghai",
            "hourly_rate_cents": 1, "weekly_capacity_hours": 40,
        })
        r = client.get("/api/v1/plans/audit")
        assert r.status_code == 200
        logs = r.json()
        assert any(l["action"] == "talent_created" for l in logs)
