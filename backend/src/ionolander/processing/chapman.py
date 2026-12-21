"""Chapman layer profile and its analytic vertical integral (issue C1, #12).

The proposal uses the alpha-Chapman profile

    Ne(h) = NmF2 * exp(0.5 * (1 - z - exp(-z))),    z = (h - hmF2) / H

with peak density NmF2 at height hmF2 and scale height H. It is the synthetic test volume of S2 and the
fallback background profile of S4 (E4), so it lives here, separate from the test-volume generator.

The vertical integral is known in closed form. Over all heights it is ``NmF2 * H * sqrt(2 * pi * e)``.
Over a finite altitude range, substituting ``t = exp(-z) / 2`` turns it into an incomplete gamma function:

    integral from h1 to h2 of Ne dh = NmF2 * H * sqrt(2 * e) * Gamma(1/2) * (P(1/2, t1) - P(1/2, t2))

where ``P`` is the regularized lower incomplete gamma function and ``t1``, ``t2`` belong to ``h1``, ``h2``.
Tests compare numerical integrals of gridded volumes against this exact value.

Units: Ne and NmF2 in electrons per cubic metre, heights in km, VTEC in TECU (1 TECU = 1e16 el/m^2).
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
from scipy.special import gammainc  # type: ignore[import-untyped]

TECU = 1.0e16
"""Electrons per square metre in one TEC unit."""

_KM = 1.0e3
_SQRT_2PIE = math.sqrt(2.0 * math.pi * math.e)
_Z_MIN = -700.0  # exp(-z) overflows float64 below about -709

ArrayLike = npt.ArrayLike
FloatArray = npt.NDArray[np.float64]


def _z(alt_km: ArrayLike, hmf2_km: ArrayLike, scale_height_km: ArrayLike) -> FloatArray:
    scale = np.asarray(scale_height_km, dtype=np.float64)
    if np.any(scale <= 0):
        raise ValueError("scale height must be positive")
    z = (np.asarray(alt_km, dtype=np.float64) - np.asarray(hmf2_km, dtype=np.float64)) / scale
    return np.maximum(z, _Z_MIN)


def chapman_profile(
    alt_km: ArrayLike, nmf2: ArrayLike, hmf2_km: ArrayLike, scale_height_km: ArrayLike
) -> FloatArray:
    """Electron density of a Chapman layer at ``alt_km``; all arguments broadcast with NumPy rules."""
    z = _z(alt_km, hmf2_km, scale_height_km)
    return np.asarray(nmf2, dtype=np.float64) * np.exp(0.5 * (1.0 - z - np.exp(-z)))


def chapman_vtec_tecu(nmf2: ArrayLike, scale_height_km: ArrayLike) -> FloatArray:
    """VTEC of the layer integrated over all heights: ``NmF2 * H * sqrt(2 * pi * e)``, in TECU.

    This is the approximation quoted in the issue; for a volume that ends at a finite height use
    :func:`chapman_vtec_tecu_between`.
    """
    scale = np.asarray(scale_height_km, dtype=np.float64)
    if np.any(scale <= 0):
        raise ValueError("scale height must be positive")
    return np.asarray(nmf2, dtype=np.float64) * scale * _KM * _SQRT_2PIE / TECU


def chapman_vtec_tecu_between(
    nmf2: ArrayLike,
    hmf2_km: ArrayLike,
    scale_height_km: ArrayLike,
    alt_min_km: float,
    alt_max_km: float,
) -> FloatArray:
    """Exact VTEC of the layer between ``alt_min_km`` and ``alt_max_km``, in TECU."""
    if alt_max_km <= alt_min_km:
        raise ValueError("alt_max_km must be greater than alt_min_km")
    t_low = 0.5 * np.exp(-_z(alt_min_km, hmf2_km, scale_height_km))
    t_high = 0.5 * np.exp(-_z(alt_max_km, hmf2_km, scale_height_km))
    # sqrt(2e) * Gamma(1/2) == sqrt(2 * pi * e), so the incomplete-gamma difference is exactly the
    # share of the full integral that lies inside the range.
    fraction = np.asarray(gammainc(0.5, t_low) - gammainc(0.5, t_high), dtype=np.float64)
    return chapman_vtec_tecu(nmf2, scale_height_km) * fraction


def numerical_vtec_tecu(ne: ArrayLike, alt_km: ArrayLike, axis: int = -1) -> FloatArray:
    """Trapezoidal vertical integral of a density volume along ``axis``, in TECU.

    NaN anywhere in a column makes that column's VTEC NaN.
    """
    return np.asarray(
        np.trapezoid(np.asarray(ne, dtype=np.float64), x=np.asarray(alt_km) * _KM, axis=axis) / TECU
    )
