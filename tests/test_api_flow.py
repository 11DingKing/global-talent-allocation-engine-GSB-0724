from datetime import date, timedelta


def _talent_payload(**over):
    base = {
        "name": "API Talent",
        "native_language": "zh",
        "timezone": "Asia/Shanghai",
        "weekly_capacity_hours": 40,
        "hourly_rate_cents": 4000,
        "historical_rating": 4.5,
        "language_directions": [{"source_language": "zh", "target_language": "en"}],
        "domain_experiences": [{"domain": "tech", "years": 6, "level": 4}],
        "certifications": [{"cert_type": "CATTI", "level": 4}],
        "blacklisted_clients": [],
    }
    base.update(over)
    return base


def _project_payload(**over):
    today = date.today()
    base = {
        "name": "API Project",
        "client_id": "client-api",
        "source_language": "zh",
        "target_language": "en",
        "domain": "tech",
        "start_date": today.isoformat(),
        "end_date": (today + timedelta(days=14)).isoformat(),
        "estimated_hours": 40,
        "budget_cents": 200000,
        "required_role": "translator",
        "min_certification_level": 3,
        "min_daily_overlap_hours": 0.0,
        "project_timezone": "Asia/Shanghai",
    }
    base.update(over)
    return base


def test_full_flow(client):
    r = client.post("/api/v1/talents", json=_talent_payload())
    assert r.status_code == 201, r.text
    talent_id = r.json()["id"]

    r = client.post("/api/v1/talents", json=_talent_payload(
        name="Bad Match",
        language_directions=[{"source_language": "zh", "target_language": "ja"}],
        certifications=[],
    ))
    assert r.status_code == 201

    r = client.post("/api/v1/projects", json=_project_payload())
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]

    r = client.post("/api/v1/matches", json={
        "project_id": project_id,
        "weights": {"domain": 25, "timezone": 20, "budget": 20, "rating": 20, "load_balance": 15},
    })
    assert r.status_code == 202, r.text
    task_id = r.json()["id"]

    r = client.post(f"/api/v1/matches/{task_id}/run")
    assert r.status_code == 200, r.text
    task = r.json()
    assert task["status"] == "completed"
    passed = [x for x in task["results"] if x["passed"]]
    assert any(x["talent_id"] == talent_id for x in passed)

    r = client.post("/api/v1/allocations/publish", json={
        "project_id": project_id,
        "match_task_id": task_id,
        "allocations": [{"talent_id": talent_id, "total_hours": 40}],
    })
    assert r.status_code == 200, r.text
    alloc_id = r.json()["allocation_ids"][0]

    r = client.get(f"/api/v1/calendar/talent/{talent_id}?weeks=4")
    assert r.status_code == 200
    calendar = r.json()
    assert any(w["allocated_hours"] > 0 for w in calendar["weeks"])

    r = client.post(f"/api/v1/allocations/{alloc_id}/cancel?reason=test")
    assert r.status_code == 200

    r = client.post(f"/api/v1/projects/{project_id}/cancel?reason=done")
    assert r.status_code == 200

    r = client.get("/api/v1/audit?entity_type=project&entity_id=" + project_id)
    assert r.status_code == 200
    logs = r.json()
    actions = {l["action"] for l in logs}
    assert "created" in actions
    assert "project_cancelled" in actions


def test_invalid_weights_rejected(client):
    r = client.post("/api/v1/projects", json=_project_payload())
    project_id = r.json()["id"]
    r = client.post("/api/v1/matches", json={
        "project_id": project_id,
        "weights": {"domain": 10, "timezone": 10, "budget": 10, "rating": 10, "load_balance": 10},
    })
    assert r.status_code == 422


def test_no_candidate_returns_reasons(client):
    client.post("/api/v1/talents", json=_talent_payload(
        language_directions=[{"source_language": "en", "target_language": "zh"}],
        certifications=[],
    ))
    r = client.post("/api/v1/projects", json=_project_payload(
        source_language="zh", target_language="en", min_certification_level=5,
    ))
    project_id = r.json()["id"]
    r = client.post("/api/v1/matches", json={"project_id": project_id})
    task_id = r.json()["id"]
    r = client.post(f"/api/v1/matches/{task_id}/run")
    task = r.json()
    assert task["status"] == "completed"
    assert task["no_candidate_reason"] is not None
    assert "filter_failure_counts" in task["no_candidate_reason"]
