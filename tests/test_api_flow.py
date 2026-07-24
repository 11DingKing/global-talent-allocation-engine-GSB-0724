"""End-to-end API flow: create -> match -> publish -> calendar -> cancel -> audit."""
from datetime import date, timedelta


def _talent_payload(**overrides):
    base = {
        "name": "Wang Fang",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "hourly_rate_cents": 30000,
        "weekly_capacity_hours": 40,
        "historical_rating": 95,
        "language_directions": [{"source_language": "en", "target_language": "zh",
                                  "certification_level": "master", "certification_score": 96}],
        "domains": [{"domain_name": "technology", "experience_years": 10}],
        "blocked_clients": [],
    }
    base.update(overrides)
    return base


def _project_payload(**overrides):
    start = date.today() + timedelta(days=7)
    end = date.today() + timedelta(days=20)
    base = {
        "name": "Mobile App Localization",
        "client_name": "GlobalTech",
        "source_language": "en",
        "target_language": "zh",
        "domain": "technology",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "estimated_hours": 30,
        "budget_cents": 2000000,
        "min_certification_level": "professional",
        "min_daily_overlap_hours": 2,
        "timezone": "Asia/Shanghai",
    }
    base.update(overrides)
    return base


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_full_flow(client):
    t = client.post("/api/v1/talents", json=_talent_payload())
    assert t.status_code == 201
    talent_id = t.json()["id"]

    p = client.post("/api/v1/projects", json=_project_payload())
    assert p.status_code == 201
    project_id = p.json()["id"]

    # Run matching (eager celery => completes synchronously).
    m = client.post(f"/api/v1/matches/projects/{project_id}")
    assert m.status_code == 202
    task_id = m.json()["id"]

    task = client.get(f"/api/v1/matches/tasks/{task_id}").json()
    assert task["status"] == "completed"
    assert task["total_passed"] >= 1
    assert any(c["talent_id"] == talent_id and c["passed"] for c in task["results"])

    # Publish plan -> reserves capacity.
    pub = client.post(f"/api/v1/plans/projects/{project_id}/publish",
                      json={"talent_id": talent_id, "match_task_id": task_id})
    assert pub.status_code == 201
    assert pub.json()["status"] == "active"

    # Calendar shows reserved hours.
    cal = client.get(f"/api/v1/calendar/talents/{talent_id}").json()
    assert any(w["total_used"] > 0 for w in cal["weeks"])

    # Publishing again fails (already an active plan).
    dup = client.post(f"/api/v1/plans/projects/{project_id}/publish", json={"talent_id": talent_id})
    assert dup.status_code == 409

    # Cancel -> releases.
    cancel = client.post(f"/api/v1/projects/{project_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    cal2 = client.get(f"/api/v1/calendar/talents/{talent_id}").json()
    assert all(w["total_used"] == 0 for w in cal2["weeks"])

    # Audit trail recorded key actions.
    audit = client.get("/api/v1/audit", params={"entity_type": "project", "entity_id": project_id}).json()
    actions = {a["action"] for a in audit}
    assert {"project_created", "plan_published", "project_cancelled"} <= actions


def test_match_no_candidates_reports_unmet(client):
    client.post("/api/v1/talents", json=_talent_payload(
        language_directions=[{"source_language": "en", "target_language": "zh",
                              "certification_level": "basic", "certification_score": 40}]))
    p = client.post("/api/v1/projects", json=_project_payload(min_certification_level="master"))
    project_id = p.json()["id"]
    m = client.post(f"/api/v1/matches/projects/{project_id}")
    task = client.get(f"/api/v1/matches/tasks/{m.json()['id']}").json()
    assert task["total_passed"] == 0
    assert task["unmet_conditions"]


def test_invalid_timezone_rejected(client):
    resp = client.post("/api/v1/talents", json=_talent_payload(timezone="Mars/Phobos"))
    assert resp.status_code == 422
