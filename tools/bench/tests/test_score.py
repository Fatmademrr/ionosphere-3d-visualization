import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import score


def test_ranking_and_totals():
    data = {
        "criteria": {"a": 0.5, "b": 0.5},
        "scores": {"x": {"a": 4, "b": 2}, "y": {"a": 5, "b": 4}},
    }
    res = score.compute(data)
    assert [r["option"] for r in res] == ["y", "x"]
    assert res[0]["total"] == pytest.approx(4.5) and not res[0]["provisional"]


def test_missing_scores_are_renormalised_and_flagged():
    data = {"criteria": {"a": 0.5, "b": 0.5}, "scores": {"x": {"a": 4, "b": None}}}
    (r,) = score.compute(data)
    assert r["total"] == pytest.approx(4.0) and r["provisional"] and r["missing"] == ["b"]
    assert "provisional, missing: b" in score.render([r])


def test_invalid_input_rejected():
    with pytest.raises(ValueError, match="sum to 1"):
        score.compute({"criteria": {"a": 0.5}, "scores": {"x": {"a": 1}}})
    with pytest.raises(ValueError, match="outside"):
        score.compute({"criteria": {"a": 1.0}, "scores": {"x": {"a": 9}}})
    with pytest.raises(ValueError, match="unknown criterion"):
        score.compute({"criteria": {"a": 1.0}, "scores": {"x": {"a": 1, "z": 2}}})
