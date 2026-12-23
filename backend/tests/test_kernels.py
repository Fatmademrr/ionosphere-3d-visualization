"""GPU kernel tests.

Two layers:

- physics: each operation in :mod:`ionolander.compute.ops` against analytic results (Chapman
  integrals, exact interpolation of linear fields, quadrature along slant rays, ...). These run on
  the CPU reference and again on every GPU the machine has (``device`` fixture).
- parity: every kernel on every available GPU against the NumPy reference on the same inputs.

The CUDA source is also compiled for syntax with clang when clang can target CUDA, so CUDA code is
checked even on machines without an NVIDIA GPU.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scipy import integrate, special

from ionolander.compute import ops
from ionolander.compute.backend import Device, cuda_available, metal_available
from ionolander.compute.kernels import cuda as cuda_source
from ionolander.compute.kernels import reference
from ionolander.compute.kernels.specs import SPECS

SQRT_2PI_E = np.sqrt(2.0 * np.pi * np.e)
RE = ops.EARTH_RADIUS_KM

_METAL = pytest.param(
    Device.METAL,
    id="metal",
    marks=[
        pytest.mark.metal,
        pytest.mark.skipif(not metal_available(), reason="no Metal GPU or MLX"),
    ],
)
_CUDA = pytest.param(
    Device.CUDA,
    id="cuda",
    marks=[pytest.mark.gpu, pytest.mark.skipif(not cuda_available(), reason="no CUDA GPU or CuPy")],
)


@pytest.fixture(params=[pytest.param(Device.CPU, id="cpu"), _METAL, _CUDA])
def device(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Device:
    """Run the test with ``IONOLANDER_DEVICE`` forced to each available device (strict: no fallback)."""
    monkeypatch.setenv("IONOLANDER_DEVICE", request.param.value)
    return request.param


def global_grid(dlat: float = 2.5, dlon: float = 5.0) -> tuple[np.ndarray, np.ndarray]:
    lat = np.linspace(-90.0, 90.0, round(180 / dlat) + 1)
    lon = -180.0 + dlon * np.arange(round(360 / dlon))
    return lat, lon


def chapman_integral(nm: Any, hm: Any, H: Any, h0: float, h1: float) -> Any:
    """Exact integral of the Chapman profile between h0 and h1 [m^-3 km]."""
    z0 = (h0 - np.asarray(hm)) / H
    z1 = (h1 - np.asarray(hm)) / H
    t0 = special.erf(np.sqrt(np.exp(-z0) / 2.0))
    t1 = special.erf(np.sqrt(np.exp(-z1) / 2.0))
    return np.asarray(nm) * H * SQRT_2PI_E * (t0 - t1)


# -- physics ------------------------------------------------------------------------------------------


def test_chapman_volume_peak_and_integral(device: Device) -> None:
    alt = np.arange(80.0, 1000.0 + 1e-9, 1.0)
    nm = np.array([[1.0e12, 5.0e11]])
    hm = np.array([[300.0, 400.0]])
    H = np.array([[50.0, 70.0]])

    ne = ops.chapman_volume(nm, hm, H, alt)

    assert ne.shape == (alt.size, 1, 2)
    for j in range(2):
        k = int(np.argmax(ne[:, 0, j]))
        assert alt[k] == hm[0, j]
        assert ne[k, 0, j] == pytest.approx(nm[0, j], rel=1e-5)
        expected = chapman_integral(nm[0, j], hm[0, j], H[0, j], 80.0, 1000.0)
        assert np.trapezoid(ne[:, 0, j].astype(np.float64), alt) == pytest.approx(
            expected, rel=1e-4
        )


def test_infinite_chapman_integral_constant() -> None:
    # integral over all heights of the alpha-Chapman shape is H * sqrt(2 pi e)
    value, _ = integrate.quad(lambda h: reference.chapman_shape(h, 300.0, 50.0), -3000.0, 5000.0)
    assert value == pytest.approx(50.0 * SQRT_2PI_E, rel=1e-6)


def test_profile_volume_scales_columns_to_vtec(device: Device) -> None:
    alt = np.arange(80.0, 1000.0 + 1e-9, 10.0)
    vtec = np.array([[5.0, 50.0, 150.0, np.nan, -2.0]])
    hm = np.array([[300.0, 350.0, 420.0, 300.0, 300.0]])
    H = np.array([[45.0, 60.0, 75.0, 60.0, 60.0]])

    pv = ops.profile_volume(vtec, hm, H, alt)
    derived = ops.column_derived(pv.ne, alt)

    assert pv.ne.shape == (alt.size, 1, 5)
    assert pv.nmf2 is not None
    # Eq. 6: NmF2 = VTEC / integral of the unit-peak shape over the model heights
    shape_integral = np.trapezoid(
        reference.chapman_shape(alt[:, None], hm[0, :3], H[0, :3]), alt, axis=0
    )
    np.testing.assert_allclose(pv.nmf2[0, :3], vtec[0, :3] / (shape_integral * 1e-13), rtol=1e-5)
    # the scaled column integrates back to the observed VTEC
    np.testing.assert_allclose(derived["vtec"][0, :3], vtec[0, :3], rtol=1e-5)
    # no observation -> no column; negative VTEC is clamped to an empty column
    assert np.isnan(pv.ne[:, 0, 3]).all()
    assert np.isnan(pv.nmf2[0, 3])
    assert pv.nmf2[0, 4] == 0.0
    assert (pv.ne[:, 0, 4] == 0.0).all()


@pytest.mark.parametrize("bits", [8, 16])
def test_profile_volume_quantised_matches_float_volume(device: Device, bits: int) -> None:
    lat, lon = global_grid(5.0, 10.0)
    alt = np.arange(80.0, 1000.0 + 1e-9, 20.0)
    maps = ops.empirical_maps(lat, lon, ut_hours=12.0, day_of_year=131.0, f107=180.0, kp=3.0)

    q = ops.profile_volume(maps.vtec, maps.hmf2, maps.scale_h, alt, bits=bits).ne
    ne = ops.profile_volume(maps.vtec, maps.hmf2, maps.scale_h, alt).ne

    assert q.dtype == (np.uint8 if bits == 8 else np.uint16)
    np.testing.assert_array_equal(q, ops.quantize_log(ne, bits=bits))


def test_column_derived_recovers_chapman_parameters(device: Device) -> None:
    rng = np.random.default_rng(1)
    alt = np.arange(80.0, 1000.0 + 1e-9, 10.0)
    nm = 10 ** rng.uniform(11.0, 12.3, (4, 50))
    hm = rng.uniform(250.0, 450.0, (4, 50))
    H = rng.uniform(40.0, 80.0, (4, 50))

    derived = ops.column_derived(ops.chapman_volume(nm, hm, H, alt), alt)

    np.testing.assert_allclose(derived["hmf2"], hm, atol=1.0)  # 3-point parabola on a 10 km grid
    np.testing.assert_allclose(derived["nmf2"], nm, rtol=2e-3)
    np.testing.assert_allclose(derived["fof2"], 8.98e-6 * np.sqrt(derived["nmf2"]), rtol=1e-5)
    exact_vtec = chapman_integral(nm, hm, H, 80.0, 1000.0) * 1e-13
    np.testing.assert_allclose(derived["vtec"], exact_vtec, rtol=1e-3)


def test_column_derived_marks_incomplete_columns_missing(device: Device) -> None:
    alt = np.arange(80.0, 1000.0 + 1e-9, 10.0)
    ne = ops.chapman_volume(
        np.full((1, 2), 1e12), np.full((1, 2), 300.0), np.full((1, 2), 50.0), alt
    )
    ne[10, 0, 1] = np.nan

    derived = ops.column_derived(ne, alt)

    for field in ("vtec", "hmf2", "nmf2", "fof2"):
        assert np.isfinite(derived[field][0, 0])
        assert np.isnan(derived[field][0, 1])


@pytest.mark.parametrize("bits", [8, 16])
def test_quantisation_error_bound(device: Device, bits: int) -> None:
    rng = np.random.default_rng(3)
    x = 10 ** rng.uniform(8.0, 13.0, 20_000)

    back = ops.dequantize_log(ops.quantize_log(x, bits=bits), bits=bits)

    bound = ops.max_quantization_error(bits)
    assert bound == pytest.approx(0.0229 if bits == 8 else 8.8e-5, rel=0.02)
    # float32 log/exp adds a little on top of the half-level bound
    assert np.max(np.abs(back / x - 1.0)) <= bound + 1e-5


@pytest.mark.parametrize("bits", [8, 16])
def test_quantisation_special_values(device: Device, bits: int) -> None:
    levels = 255 if bits == 8 else 65535
    x = np.array([np.nan, 0.0, -5.0, 1e5, 1e8, 1e13, 1e20, np.inf])

    q = ops.quantize_log(x, bits=bits)

    np.testing.assert_array_equal(q, [0, 1, 1, 1, 1, levels, levels, levels])
    decoded = ops.dequantize_log(np.array([0, 1, levels]), bits=bits)
    assert np.isnan(decoded[0])
    np.testing.assert_allclose(decoded[1:], [1e8, 1e13], rtol=1e-5)


def ionex_like_map(values_of: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A map in IONEX layout: latitude 87.5 -> -87.5, longitude -180..180 with a repeated seam."""
    lat = np.arange(87.5, -87.5 - 1e-9, -2.5)
    lon = np.arange(-180.0, 180.0 + 1e-9, 5.0)
    la, lo = np.meshgrid(lat, lon, indexing="ij")
    return values_of(la, lo), lat, lon


def test_resample_bilinear_is_exact_for_linear_fields(device: Device) -> None:
    values, src_lat, src_lon = ionex_like_map(lambda la, lo: 10.0 + 0.2 * la + 0.0 * lo)
    lat, lon = global_grid()

    out = ops.resample(values, None, src_lat, src_lon, lat, lon)

    inside = np.abs(lat) <= 87.5
    expected = (10.0 + 0.2 * lat[inside])[:, None] * np.ones(lon.size)
    np.testing.assert_allclose(out.value[inside], expected, rtol=1e-6)
    assert (out.flag[inside] == reference.FLAG_FULL).all()
    # poles lie outside the IONEX coverage: missing unless pole filling is requested
    assert np.isnan(out.value[~inside]).all()
    assert (out.flag[~inside] == reference.FLAG_NONE).all()


def test_resample_pole_fill_uses_ring_mean(device: Device) -> None:
    values, src_lat, src_lon = ionex_like_map(
        lambda la, lo: 10.0 + 0.2 * la + np.cos(np.deg2rad(lo))
    )
    lat, lon = global_grid()

    out = ops.resample(values, values * 0.1, src_lat, src_lon, lat, lon, pole_fill=True)

    north_ring = values[0, :-1]
    south_ring = values[-1, :-1]
    np.testing.assert_allclose(out.value[-1], north_ring.mean(), rtol=1e-5)
    np.testing.assert_allclose(out.value[0], south_ring.mean(), rtol=1e-5)
    np.testing.assert_allclose(out.sigma[-1], 0.1 * north_ring.mean(), rtol=1e-5)
    assert (out.flag[[0, -1]] == reference.FLAG_POLE_FILLED).all()


def test_resample_crosses_the_antimeridian(device: Device) -> None:
    values, src_lat, src_lon = ionex_like_map(
        lambda la, lo: 1.0 + np.cos(np.deg2rad(lo)) + 0.0 * la
    )
    dst_lon = np.array([-177.5, 177.5, 180.0])

    out = ops.resample(values, None, src_lat, src_lon, np.array([0.0]), dst_lon)

    v = lambda lo: 1.0 + np.cos(np.deg2rad(lo))  # noqa: E731
    expected = [(v(-180.0) + v(-175.0)) / 2, (v(175.0) + v(180.0)) / 2, v(180.0)]
    np.testing.assert_allclose(out.value[0], expected, rtol=1e-6)


def test_resample_respects_min_weight_around_gaps(device: Device) -> None:
    values, src_lat, src_lon = ionex_like_map(lambda la, lo: 20.0 + 0.0 * la + 0.0 * lo)
    values[np.argmin(np.abs(src_lat)), np.argmin(np.abs(src_lon))] = np.nan  # node (0, 0)

    on_gap = ops.resample(values, None, src_lat, src_lon, np.array([0.0]), np.array([0.0, 2.5]))
    strict = ops.resample(
        values, None, src_lat, src_lon, np.array([0.0]), np.array([2.5]), min_weight=0.6
    )

    assert np.isnan(on_gap.value[0, 0])
    assert on_gap.flag[0, 0] == reference.FLAG_NONE
    assert on_gap.value[0, 1] == pytest.approx(20.0)
    assert on_gap.flag[0, 1] == reference.FLAG_PARTIAL
    assert np.isnan(strict.value[0, 0])


def test_resample_area_mean_conserves_the_global_mean(device: Device) -> None:
    src_lat, src_lon = global_grid(1.0, 1.0)
    la, lo = np.meshgrid(src_lat, src_lon, indexing="ij")
    values = 20.0 + 30.0 * np.cos(np.deg2rad(la)) ** 2 * (1.0 + 0.5 * np.sin(np.deg2rad(lo)))
    lat, lon = global_grid()

    out = ops.resample(
        values, np.full_like(values, 2.0), src_lat, src_lon, lat, lon, method="area-mean"
    )

    def area_mean(grid: np.ndarray, lat_axis: np.ndarray, half: float) -> float:
        w = reference._band_area(lat_axis, half)[:, None] * np.ones(grid.shape[1])
        return float(np.sum(w * grid) / np.sum(w))

    assert np.isfinite(out.value).all()
    assert (out.flag == reference.FLAG_FULL).all()
    np.testing.assert_allclose(out.sigma, 2.0, rtol=1e-6)
    assert area_mean(out.value, lat, 1.25) == pytest.approx(
        area_mean(values, src_lat, 0.5), rel=2e-3
    )


def test_resample_area_mean_of_constant_field_with_hole(device: Device) -> None:
    src_lat, src_lon = global_grid(1.0, 1.0)
    values = np.full((src_lat.size, src_lon.size), 7.0)
    values[90:95, 180:200] = np.nan  # lat 0..4, lon 0..19
    lat, lon = global_grid()

    out = ops.resample(values, None, src_lat, src_lon, lat, lon, method="area-mean", min_weight=0.5)

    finite = np.isfinite(out.value)
    np.testing.assert_allclose(out.value[finite], 7.0, rtol=1e-6)
    assert (out.flag[~finite] == reference.FLAG_NONE).all()
    assert (out.flag == reference.FLAG_PARTIAL).any()
    assert (~finite).any()


def test_merge_ivw_weights_by_inverse_variance(device: Device) -> None:
    values = np.array([[10.0, np.nan], [12.0, np.nan], [np.nan, np.nan]])[:, :, None]
    sigma = np.array([[1.0, 1.0], [2.0, 1.0], [1.0, 1.0]])[:, :, None]

    merged = ops.merge_ivw(values, sigma, sigma_r=[0.0, 0.0, 0.0], bias=[0.0, 1.0, 0.0])

    # Eq. 5 with w_i = 1 / (sigma_i^2 + sigma_r^2) after removing each product's bias
    assert merged.value[0, 0] == pytest.approx((10.0 * 1.0 + (12.0 - 1.0) * 0.25) / 1.25)
    assert merged.sigma[0, 0] == pytest.approx(np.sqrt(1.0 / 1.25))
    assert merged.count[0, 0] == 2
    assert merged.mask[0, 0] == 0b011
    assert np.isnan(merged.value[1, 0])
    assert merged.count[1, 0] == 0
    assert merged.mask[1, 0] == 0


def test_merge_ivw_representativeness_error_lowers_weight(device: Device) -> None:
    values = np.array([[0.0], [10.0]])
    sigma = np.array([[1.0], [1.0]])

    equal = ops.merge_ivw(values, sigma, sigma_r=[0.0, 0.0])
    downweighted = ops.merge_ivw(values, sigma, sigma_r=[0.0, 3.0])

    assert equal.value[0] == pytest.approx(5.0)
    assert downweighted.value[0] == pytest.approx(10.0 * (1 / 10) / (1 + 1 / 10), rel=1e-6)


def test_time_interp_rotates_the_sun_fixed_pattern(device: Device) -> None:
    lat = np.array([-10.0, 0.0, 10.0])
    lon = -180.0 + 5.0 * np.arange(72)

    def bump(centre: float) -> np.ndarray:
        d = (lon - centre + 180.0) % 360.0 - 180.0
        return np.tile(10.0 + 40.0 * np.exp(-0.5 * (d / 20.0) ** 2), (lat.size, 1))

    a = bump(0.0)  # epoch 12 UT: subsolar bump at 0 deg
    b = bump(-30.0)  # epoch 14 UT: the bump has moved 30 deg west

    rotated = ops.time_interp(a, b, lon, 0.5, dt_a_hours=1.0, dt_b_hours=-1.0)
    plain = ops.time_interp(a, b, lon, 0.5, rotate=False)

    j = int(np.argmin(np.abs(lon + 15.0)))
    assert rotated[1, j] == pytest.approx(50.0, rel=1e-5)  # the bump is at -15 deg at 13 UT
    assert plain[1, j] < 45.0  # without rotation the two bumps are averaged into a smear
    np.testing.assert_allclose(ops.time_interp(a, b, lon, 0.0), a, rtol=1e-6)
    np.testing.assert_allclose(ops.time_interp(a, b, lon, 1.0), b, rtol=1e-6)


def test_slant_tec_matches_quadrature_along_the_ray(device: Device) -> None:
    lat, lon = global_grid()
    shape = (lat.size, lon.size)
    nm, hm, H = np.full(shape, 1.0e12), np.full(shape, 350.0), np.full(shape, 60.0)
    el = np.array([90.0, 60.0, 30.0, 10.0, 3.0])
    az = np.array([0.0, 90.0, 180.0, 270.0, 45.0])
    station = (39.9, 32.8)

    res = ops.slant_tec(
        az,
        el,
        station_lat=station[0],
        station_lon=station[1],
        nmf2=nm,
        hmf2=hm,
        scale_h=H,
        lat=lat,
        lon=lon,
    )

    def path_to(h: float, e: float) -> float:
        se = np.sin(np.deg2rad(e))
        return float(-RE * se + np.sqrt((RE * se) ** 2 + (RE + h) ** 2 - RE**2))

    for i, e in enumerate(el):

        def ne(s: float, e: float = e) -> float:
            h = np.sqrt(RE**2 + s**2 + 2 * RE * s * np.sin(np.deg2rad(e))) - RE
            return float(reference.chapman_shape(h, 350.0, 60.0)) * 1.0e12

        expected, _ = integrate.quad(ne, path_to(80.0, e), path_to(1000.0, e), limit=200)
        assert res.stec[i] == pytest.approx(expected * 1e-13, rel=1e-4)
    vertical = chapman_integral(1e12, 350.0, 60.0, 80.0, 1000.0) * 1e-13
    assert res.stec[0] == pytest.approx(vertical, rel=1e-4)
    np.testing.assert_allclose(res.delay_l1_m, 0.16237 * res.stec, rtol=1e-4)


def test_slant_tec_pierce_points_follow_spherical_geometry(device: Device) -> None:
    lat, lon = global_grid()
    shape = (lat.size, lon.size)
    el = np.array([90.0, 30.0, 30.0, 15.0])
    az = np.array([0.0, 0.0, 90.0, 225.0])
    phi, lam = np.deg2rad(39.9), np.deg2rad(32.8)

    res = ops.slant_tec(
        az,
        el,
        station_lat=39.9,
        station_lon=32.8,
        nmf2=np.full(shape, 1e12),
        hmf2=np.full(shape, 350.0),
        scale_h=np.full(shape, 60.0),
        lat=lat,
        lon=lon,
    )

    e, a = np.deg2rad(el), np.deg2rad(az)
    psi = np.pi / 2 - e - np.arcsin(RE / (RE + 450.0) * np.cos(e))  # Earth-centred angle to the IPP
    ipp_lat = np.arcsin(np.sin(phi) * np.cos(psi) + np.cos(phi) * np.sin(psi) * np.cos(a))
    ipp_lon = lam + np.arctan2(
        np.sin(a) * np.sin(psi) * np.cos(phi), np.cos(psi) - np.sin(phi) * np.sin(ipp_lat)
    )
    np.testing.assert_allclose(res.ipp_lat, np.rad2deg(ipp_lat), atol=0.01)
    np.testing.assert_allclose(res.ipp_lon, np.rad2deg(ipp_lon), atol=0.01)


def test_slant_tec_below_horizon_is_missing(device: Device) -> None:
    lat, lon = global_grid()
    shape = (lat.size, lon.size)
    res = ops.slant_tec(
        [0.0],
        [-5.0],
        station_lat=0.0,
        station_lon=0.0,
        nmf2=np.full(shape, 1e12),
        hmf2=np.full(shape, 350.0),
        scale_h=np.full(shape, 60.0),
        lat=lat,
        lon=lon,
    )
    assert np.isnan(res.stec[0])


def test_mapping_function_limits() -> None:
    assert ops.mapping_function(90.0) == pytest.approx(1.0)
    expected = 1.0 / np.sqrt(1.0 - (RE / (RE + 450.0)) ** 2)
    assert ops.mapping_function(0.0) == pytest.approx(expected)


def test_empirical_maps_have_day_night_and_storm_structure(device: Device) -> None:
    lat, lon = global_grid()
    i10, i45, i65 = (int(np.argmin(np.abs(lat - v))) for v in (10.0, 45.0, 65.0))
    noon, midnight = int(np.argmin(np.abs(lon))), 0  # 12 UT: noon at 0 deg, midnight at 180 deg

    quiet = ops.empirical_maps(lat, lon, ut_hours=12.0, day_of_year=131.0, f107=180.0, kp=1.0)
    early = ops.empirical_maps(
        lat, lon, ut_hours=12.0, day_of_year=131.0, f107=180.0, kp=8.0, storm_age_hours=3.0
    )
    late = ops.empirical_maps(
        lat, lon, ut_hours=12.0, day_of_year=131.0, f107=180.0, kp=8.0, storm_age_hours=30.0
    )

    assert (quiet.vtec > 0).all()
    assert quiet.vtec[i10, noon] > 3.0 * quiet.vtec[i10, midnight]
    assert early.vtec[i45, noon] > quiet.vtec[i45, noon]  # positive storm phase
    assert late.vtec[i65, noon] < quiet.vtec[i65, noon]  # negative storm phase
    for m in (quiet, early, late):
        assert ((m.hmf2 >= 200.0) & (m.hmf2 <= 500.0)).all()
        assert ((m.scale_h >= 30.0) & (m.scale_h <= 90.0)).all()


# -- parity: every GPU kernel against the NumPy reference ---------------------------------------------


def _d(*v: int) -> np.ndarray:
    return np.array(v, np.int32)


def _p(*v: float) -> np.ndarray:
    return np.array(v, np.float32)


def kernel_cases() -> dict[str, tuple[list[np.ndarray], list[tuple[int, ...]], int]]:
    """Inputs for every kernel: realistic sizes, gaps (NaN), poles and the antimeridian."""
    rng = np.random.default_rng(7)
    lat, lon = (a.astype(np.float32) for a in global_grid())
    alt = np.arange(80, 1001, 10, dtype=np.float32)
    I, J, K = lat.size, lon.size, alt.size
    C = I * J
    nm = (10 ** rng.uniform(11, 12.3, (I, J))).astype(np.float32)
    hm = rng.uniform(250, 450, (I, J)).astype(np.float32)
    H = rng.uniform(40, 80, (I, J)).astype(np.float32)
    vt = rng.uniform(0, 100, (I, J)).astype(np.float32)
    vt[3, 4] = np.nan
    vt[10, :5] = -3.0
    qp = _p(8, 13)
    ne = reference.chapman_volume(nm, hm, H, alt, _d(C, K))[0].reshape(K, I, J)
    ne[:, 5, 6] = np.nan
    x = np.concatenate([10 ** rng.uniform(7, 14, 5000), [np.nan, 0, -1, np.inf]]).astype(np.float32)
    q16 = rng.integers(0, 65536, 5000).astype(np.uint16)

    s_lat = np.arange(-87.5, 87.6, 2.5, dtype=np.float32)
    la, lo = np.meshgrid(s_lat, lon, indexing="ij")
    sv = (20 + 30 * np.cos(np.deg2rad(la)) ** 2 * (1 + 0.5 * np.sin(np.deg2rad(lo)))).astype(
        np.float32
    )
    sv[30:33, 10:12] = np.nan
    ss = (0.1 * sv + 1).astype(np.float32)
    t_lat = np.linspace(-90, 90, 181, dtype=np.float32)
    t_lon = (-180 + np.arange(360)).astype(np.float32)
    fa, fo = np.meshgrid(t_lat, t_lon, indexing="ij")
    fv = (20 + 30 * np.cos(np.deg2rad(fa)) ** 2 * (1 + 0.5 * np.sin(np.deg2rad(fo)))).astype(
        np.float32
    )
    fv[100:110, 50:80] = np.nan

    P = 3
    mv = (vt[None] + rng.normal(0, 2, (P, I, J))).astype(np.float32)
    mv[1, :10] = np.nan
    ms = rng.uniform(0.5, 4, (P, I, J)).astype(np.float32)
    ms[2, 20:25] = np.nan
    R = 200
    az = rng.uniform(0, 360, R).astype(np.float32)
    el = rng.uniform(-5, 90, R).astype(np.float32)

    cases: dict[str, tuple[list[np.ndarray], list[tuple[int, ...]], int]] = {
        "chapman_volume": ([nm, hm, H, alt, _d(C, K)], [(K * C,)], K * C),
        "profile_columns_f32": ([vt, hm, H, alt, _d(C, K)], [(K * C,), (C,)], C),
        "profile_columns_q8": ([vt, hm, H, alt, qp, _d(C, K)], [(K * C,)], C),
        "profile_columns_q16": ([vt, hm, H, alt, qp, _d(C, K)], [(K * C,)], C),
        "column_derived": ([ne, alt, _d(C, K)], [(C,)] * 4, C),
        "quantize_log_q8": ([x, qp, _d(x.size)], [(x.size,)], x.size),
        "quantize_log_q16": ([x, qp, _d(x.size)], [(x.size,)], x.size),
        "dequantize_log_q8": ([np.arange(256, dtype=np.uint8), qp, _d(256)], [(256,)], 256),
        "dequantize_log_q16": ([q16, qp, _d(q16.size)], [(q16.size,)], q16.size),
        "merge_ivw": ([mv, ms, _p(0.5, 1.0, 2.0), _p(0.0, 1.5, -0.7), _d(P, C)], [(C,)] * 4, C),
        "time_interp": (
            [sv, sv * 1.2, _p(0.3, 15.0, -15.0, -180, 5), _d(71, J)],
            [(71 * J,)],
            71 * J,
        ),
        "slant_tec": (
            [
                az,
                el,
                nm,
                hm,
                H,
                _p(39.9, 32.8, 0.9, 80, 1000, 5, 450, RE, -90, 2.5, -180, 5),
                _d(R, I, J),
            ],
            [(R,)] * 3,
            R,
        ),
        "empirical_maps": (
            [lat, lon, _p(14.5, 131, 180, 8, 6, 80.65, -72.68), _d(I, J)],
            [(I, J)] * 3,
            C,
        ),
    }
    for pole_fill in (0, 1):
        cases[f"resample_bilinear/pole_fill={pole_fill}"] = (
            [
                sv,
                ss,
                t_lat,
                t_lon,
                _p(-87.5, 2.5, -180, 5, 0.5, -90, 1, -180, 1),
                _d(71, J, 181, 360, 1, pole_fill),
            ],
            [(181 * 360,)] * 3,
            181 * 360,
        )
        cases[f"resample_area_mean/pole_fill={pole_fill}"] = (
            [
                fv,
                np.full_like(fv, 2.0),
                lat,
                lon,
                _p(-90, 1, -180, 1, 0.5, -90, 2.5, -180, 5),
                _d(181, 360, I, J, 1, pole_fill),
            ],
            [(C,)] * 3,
            C,
        )
    # a regional (non-periodic) source
    cases["resample_bilinear/regional"] = (
        [
            sv[20:50, 10:40],
            ss[20:50, 10:40],
            t_lat,
            t_lon,
            _p(-37.5, 2.5, -130, 5, 0.5, -90, 1, -180, 1),
            _d(30, 30, 181, 360, 0, 1),
        ],
        [(181 * 360,)] * 3,
        181 * 360,
    )
    return cases


CASES = kernel_cases()


def test_every_kernel_has_a_reference_and_a_parity_case() -> None:
    assert set(reference.KERNELS) == set(SPECS)
    assert {key.split("/")[0] for key in CASES} == set(SPECS)


def assert_outputs_match(name: str, gpu: list[np.ndarray], ref: list[np.ndarray]) -> None:
    for (out_name, dtype), g, r in zip(SPECS[name].outputs, gpu, ref, strict=True):
        g, r = np.asarray(g).ravel(), np.asarray(r).ravel()
        assert g.shape == r.shape, out_name
        if dtype.startswith("uint"):
            # log quantisation may land one level apart where float32 log10 rounds differently
            diff = np.abs(g.astype(np.int64) - r.astype(np.int64))
            assert diff.max(initial=0) <= 1, out_name
            assert np.count_nonzero(diff) <= max(1, r.size // 100), out_name
        else:
            np.testing.assert_array_equal(np.isnan(g), np.isnan(r), err_msg=out_name)
            ok = ~np.isnan(r)
            scale = float(np.max(np.abs(r[ok]), initial=0.0))
            # GPUs flush subnormals: tails below 1e-6 of the field's peak may differ absolutely
            np.testing.assert_allclose(g[ok], r[ok], rtol=1e-4, atol=1e-6 * scale, err_msg=out_name)


@pytest.mark.parametrize("gpu", [_METAL, _CUDA])
@pytest.mark.parametrize("case", sorted(CASES))
def test_gpu_kernel_matches_reference(gpu: Device, case: str) -> None:
    name = case.split("/")[0]
    inputs, shapes, n = CASES[case]

    ref = ops.run_kernel(name, inputs, shapes, n, device=Device.CPU)
    out = ops.run_kernel(name, inputs, shapes, n, device=gpu, strict=True)

    assert_outputs_match(name, out, ref)


# -- dispatch -----------------------------------------------------------------------------------------


class _FailingBackend:
    name = "broken"

    def launch(self, *args: Any, **kwargs: Any) -> list[np.ndarray]:
        raise RuntimeError("driver exploded")


def test_auto_mode_falls_back_to_the_reference_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("IONOLANDER_DEVICE", raising=False)
    monkeypatch.setattr(ops, "_gpu_backend", lambda device: _FailingBackend())
    monkeypatch.setattr(ops, "_BROKEN", set())
    inputs, shapes, n = CASES["merge_ivw"]

    with caplog.at_level(logging.WARNING, logger="ionolander.compute"):
        out = ops.run_kernel("merge_ivw", inputs, shapes, n, device=Device.METAL)
        ops.run_kernel("merge_ivw", inputs, shapes, n, device=Device.METAL)

    assert_outputs_match(
        "merge_ivw", out, ops.run_kernel("merge_ivw", inputs, shapes, n, device=Device.CPU)
    )
    assert sum("using the CPU reference" in r.message for r in caplog.records) == 1


def test_forced_device_raises_instead_of_falling_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONOLANDER_DEVICE", "metal")
    monkeypatch.setattr(ops, "_gpu_backend", lambda device: _FailingBackend())
    inputs, shapes, n = CASES["merge_ivw"]

    with pytest.raises(RuntimeError, match="driver exploded"):
        ops.run_kernel("merge_ivw", inputs, shapes, n, device=Device.METAL)


def test_describe_device_on_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONOLANDER_DEVICE", "cpu")

    info = ops.describe_device()

    assert info["device"] == "cpu"
    assert info["backend"] == "cpu"
    assert info["kernels"] == sorted(SPECS)


def test_normalize_source_grid_handles_ionex_layout() -> None:
    values, lat, lon = ionex_like_map(lambda la, lo: la * 1000.0 + lo)

    v, s, lat_n, lon_n = ops.normalize_source_grid(values, values, lat, lon)

    assert lat_n[0] == -87.5 and lat_n[-1] == 87.5
    assert lon_n.size == 72 and lon_n[-1] == 175.0
    assert v.shape == (71, 72)
    assert s is not None and s.shape == (71, 72)
    assert v[0, 0] == -87.5 * 1000.0 - 180.0


def test_resample_rejects_non_uniform_axes() -> None:
    with pytest.raises(ValueError, match="uniform"):
        ops.resample(np.zeros((3, 3)), None, [0.0, 1.0, 3.0], [0.0, 1.0, 2.0], [0.0], [0.0])
    with pytest.raises(ValueError, match="method"):
        ops.resample(
            np.zeros((3, 3)), None, [0.0, 1.0, 2.0], [0.0, 1.0, 2.0], [0.0], [0.0], method="cubic"
        )


# -- CUDA source ---------------------------------------------------------------------------------------

_CUDA_SHIM = """
#include "__clang_cuda_builtin_vars.h"
#define __global__ __attribute__((global))
#define __device__ __attribute__((device))
#define __host__ __attribute__((host))
#define __forceinline__ __attribute__((always_inline))
__device__ float expf(float); __device__ float logf(float); __device__ float log10f(float);
__device__ float exp10f(float); __device__ float sqrtf(float); __device__ float powf(float, float);
__device__ float floorf(float); __device__ float ceilf(float); __device__ float fabsf(float);
__device__ float fminf(float, float); __device__ float fmaxf(float, float);
__device__ float sinf(float); __device__ float cosf(float); __device__ float asinf(float);
__device__ float acosf(float); __device__ float atan2f(float, float); __device__ float fmodf(float, float);
__device__ float __int_as_float(int); __device__ unsigned int __float_as_uint(float);
"""


def _clang_cuda_check(source: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("clang is not installed")
    shim = tmp_path / "cuda_shim.h"
    shim.write_text(_CUDA_SHIM)
    src = tmp_path / "module.cu"
    src.write_text(source)
    cmd = [
        clang,
        "-x",
        "cuda",
        "-nocudainc",
        "-nocudalib",
        "--cuda-device-only",
        "--cuda-gpu-arch=sm_70",
        "-std=c++14",
        "-fsyntax-only",
        "-Wall",
        "-Werror",
        "-include",
        str(shim),
        str(src),
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)


def test_cuda_module_source_compiles(tmp_path: Path) -> None:
    probe = _clang_cuda_check(
        'extern "C" __global__ void k(float* x) { x[0] = expf(1.0f); }', tmp_path
    )
    if probe.returncode != 0:
        pytest.skip(f"clang cannot target CUDA here: {probe.stderr.strip()[:200]}")
    broken = _clang_cuda_check(
        'extern "C" __global__ void k(float* x) { x[0] = nope(1.0f); }', tmp_path
    )
    assert broken.returncode != 0  # the check really compiles

    result = _clang_cuda_check(cuda_source.module_source(), tmp_path)

    assert result.returncode == 0, result.stderr
    for spec in SPECS.values():
        assert f"void {spec.entry}(" in cuda_source.module_source()
