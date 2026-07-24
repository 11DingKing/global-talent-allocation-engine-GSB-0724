import pytest
from pydantic import ValidationError

from app.schemas import MatchWeights


def test_default_weights_sum_to_100():
    w = MatchWeights()
    total = w.domain + w.timezone + w.budget + w.rating + w.load_balance
    assert total == 100


def test_custom_weights_valid():
    w = MatchWeights(domain=30, timezone=20, budget=20, rating=20, load_balance=10)
    assert w.domain == 30
    total = w.domain + w.timezone + w.budget + w.rating + w.load_balance
    assert total == 100


def test_weights_sum_not_100_rejected():
    with pytest.raises(ValidationError) as ei:
        MatchWeights(domain=10, timezone=10, budget=10, rating=10, load_balance=10)
    assert "sum to 100" in str(ei.value)


def test_weights_out_of_range_rejected():
    with pytest.raises(ValidationError):
        MatchWeights(domain=120, timezone=-5, budget=-5, rating=-5, load_balance=-5)


def test_zero_weights_allowed_if_sum_100():
    w = MatchWeights(domain=100, timezone=0, budget=0, rating=0, load_balance=0)
    assert w.domain == 100
