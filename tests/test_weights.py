"""Weight validation: config must sum to 100 at schema, service and API layers."""
import pytest
from pydantic import ValidationError

from app.schemas.schemas import WeightsConfig
from app.services.matching import resolve_weights, run_matching
from tests.helpers import make_project, make_talent


def test_weights_must_sum_to_100_schema():
    with pytest.raises(ValidationError):
        WeightsConfig(domain=25, timezone=25, budget=25, rating=25, load=25)  # 125


def test_weights_sum_100_valid():
    w = WeightsConfig(domain=25, timezone=20, budget=20, rating=20, load=15)
    assert w.total() == 100


def test_resolve_weights_rejects_bad_stored_config(db):
    p = make_project(db, weights_config={"domain": 50, "timezone": 20, "budget": 20, "rating": 20, "load": 20})
    with pytest.raises(ValueError):
        resolve_weights(p)


def test_custom_weights_applied_in_scoring(db):
    t = make_talent(db, historical_rating=100, domains=[("technology", 10)])
    # 100% weight on rating -> total equals rating score.
    p = make_project(db, weights_config={"domain": 0, "timezone": 0, "budget": 0, "rating": 100, "load": 0})
    result = run_matching(db, p.id)
    entry = next(c for c in result["results"] if c["talent_id"] == t.id)
    assert entry["passed"] is True
    assert entry["score"] == 100
    assert entry["score_breakdown"]["weights"]["rating"] == 100


def test_create_project_with_bad_weights_rejected_by_api(client):
    payload = {
        "name": "P", "client_name": "C", "source_language": "en", "target_language": "zh",
        "domain": "technology", "start_date": "2030-01-01", "end_date": "2030-01-10",
        "estimated_hours": 20, "budget_cents": 1000000,
        "weights_config": {"domain": 10, "timezone": 10, "budget": 10, "rating": 10, "load": 10},
    }
    resp = client.post("/api/v1/projects", json=payload)
    assert resp.status_code == 422


def test_match_endpoint_rejects_bad_weights(client, db):
    p = make_project(db, weights_config={"domain": 99, "timezone": 20, "budget": 20, "rating": 20, "load": 20})
    resp = client.post(f"/api/v1/matches/projects/{p.id}")
    assert resp.status_code == 400
    assert "sum to 100" in resp.json()["detail"]
