"""CRUD API coverage for talents and projects (update, delete, adjust, list)."""
from datetime import date, timedelta


def _talent():
    return {
        "name": "T1", "native_language": "zh", "timezone": "Asia/Shanghai",
        "hourly_rate_cents": 30000, "weekly_capacity_hours": 40, "historical_rating": 90,
        "language_directions": [{"source_language": "en", "target_language": "zh",
                                 "certification_level": "expert", "certification_score": 90}],
        "domains": [{"domain_name": "technology", "experience_years": 5}],
    }


def _project():
    return {
        "name": "P1", "client_name": "C", "source_language": "en", "target_language": "zh",
        "domain": "technology", "start_date": (date.today() + timedelta(days=7)).isoformat(),
        "end_date": (date.today() + timedelta(days=20)).isoformat(),
        "estimated_hours": 30, "budget_cents": 2000000, "min_certification_level": "professional",
    }


def test_talent_crud(client):
    created = client.post("/api/v1/talents", json=_talent()).json()
    tid = created["id"]

    assert client.get(f"/api/v1/talents/{tid}").status_code == 200
    assert any(t["id"] == tid for t in client.get("/api/v1/talents").json())

    upd = client.put(f"/api/v1/talents/{tid}", json={"hourly_rate_cents": 40000, "historical_rating": 70})
    assert upd.status_code == 200
    assert upd.json()["hourly_rate_cents"] == 40000

    dele = client.delete(f"/api/v1/talents/{tid}")
    assert dele.status_code == 200
    assert client.get(f"/api/v1/talents/{tid}").json()["is_active"] is False

    assert client.get("/api/v1/talents/999999").status_code == 404


def test_project_crud_and_adjust(client):
    created = client.post("/api/v1/projects", json=_project()).json()
    pid = created["id"]

    assert client.get(f"/api/v1/projects/{pid}").status_code == 200
    assert any(p["id"] == pid for p in client.get("/api/v1/projects").json())

    upd = client.put(f"/api/v1/projects/{pid}", json={"budget_cents": 5000000, "domain": "legal"})
    assert upd.status_code == 200
    assert upd.json()["budget_cents"] == 5000000

    # Adjust without an active plan just reschedules.
    adj = client.post(f"/api/v1/projects/{pid}/adjust", json={"new_estimated_hours": 50})
    assert adj.status_code == 200
    assert adj.json()["estimated_hours"] == 50

    assert client.get("/api/v1/projects/999999").status_code == 404


def test_adjust_requires_a_field(client):
    pid = client.post("/api/v1/projects", json=_project()).json()["id"]
    resp = client.post(f"/api/v1/projects/{pid}/adjust", json={})
    assert resp.status_code == 422


def test_publish_missing_project_conflict(client):
    resp = client.post("/api/v1/plans/projects/999999/publish", json={"talent_id": 1})
    assert resp.status_code == 409


def test_match_cancelled_project_rejected(client):
    pid = client.post("/api/v1/projects", json=_project()).json()["id"]
    client.post(f"/api/v1/projects/{pid}/cancel")
    resp = client.post(f"/api/v1/matches/projects/{pid}")
    assert resp.status_code == 400
