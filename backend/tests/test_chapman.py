"""Tests for the Chapman profile and its analytic integrals (issue C1, #12)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.integrate import quad

from ionolander.processing.chapman import (
    TECU,
    chapman_profile,
    chapman_vtec_tecu,
    chapman_vtec_tecu_between,
    numerical_vtec_tecu,
)

NMF2, HMF2, H = 1.0e12, 300.0, 50.0


def test_peak_is_nmf2_at_hmf2() -> None:
    assert chapman_profile(HMF2, NMF2, HMF2, H) == pytest.approx(NMF2)
    alt = np.arange(80.0, 1000.0 + 0.1, 0.1)
    profile = chapman_profile(alt, NMF2, HMF2, H)
    assert alt[profile.argmax()] == pytest.approx(HMF2, abs=0.1)


def test_profile_is_positive_and_unimodal() -> None:
    alt = np.arange(80.0, 1001.0, 1.0)
    profile = chapman_profile(alt, NMF2, HMF2, H)
    assert np.all(profile > 0)
    below, above = profile[alt <= HMF2], profile[alt >= HMF2]
    assert np.all(np.diff(below) > 0)  # rises up to the peak
    assert np.all(np.diff(above) < 0)  # falls above it


def test_profile_far_below_the_peak_does_not_overflow() -> None:
    with np.errstate(over="raise"):
        assert chapman_profile(-1.0e6, NMF2, HMF2, H) == 0.0


def test_infinite_integral_formula() -> None:
    # Integrate numerically over a range wide enough to contain the whole layer.
    numeric, _ = quad(lambda h: chapman_profile(h, NMF2, HMF2, H), HMF2 - 20 * H, HMF2 + 80 * H)
    expected = NMF2 * H * 1e3 * math.sqrt(2 * math.pi * math.e) / TECU
    assert numeric * 1e3 / TECU == pytest.approx(expected, rel=1e-9)
    assert chapman_vtec_tecu(NMF2, H) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("hmf2", "scale", "alt_min", "alt_max"),
    [(300.0, 50.0, 80.0, 1000.0), (350.0, 60.0, 80.0, 1000.0), (250.0, 40.0, 200.0, 400.0)],
)
def test_finite_integral_matches_quadrature(
    hmf2: float, scale: float, alt_min: float, alt_max: float
) -> None:
    numeric, _ = quad(lambda h: chapman_profile(h, NMF2, hmf2, scale), alt_min, alt_max)
    exact = chapman_vtec_tecu_between(NMF2, hmf2, scale, alt_min, alt_max)
    assert exact == pytest.approx(numeric * 1e3 / TECU, rel=1e-9)
    assert exact < chapman_vtec_tecu(NMF2, scale)  # a finite range holds less than the whole layer


def test_trapezoid_on_10_km_steps_is_within_1_percent() -> None:
    alt = np.arange(80.0, 1001.0, 10.0)
    numeric = numerical_vtec_tecu(chapman_profile(alt, NMF2, HMF2, H), alt)
    exact = chapman_vtec_tecu_between(NMF2, HMF2, H, 80.0, 1000.0)
    assert numeric == pytest.approx(exact, rel=0.01)


def test_numerical_vtec_propagates_nan() -> None:
    alt = np.arange(80.0, 1001.0, 10.0)
    column = chapman_profile(alt, NMF2, HMF2, H)
    column[5] = np.nan
    assert np.isnan(numerical_vtec_tecu(column, alt))


def test_invalid_arguments() -> None:
    with pytest.raises(ValueError, match="scale height"):
        chapman_profile(300.0, NMF2, HMF2, 0.0)
    with pytest.raises(ValueError, match="scale height"):
        chapman_vtec_tecu(NMF2, -1.0)
    with pytest.raises(ValueError, match="greater"):
        chapman_vtec_tecu_between(NMF2, HMF2, H, 1000.0, 80.0)
