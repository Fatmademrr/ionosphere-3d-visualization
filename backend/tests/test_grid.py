"""Tests for the common 4D grid (issue E1, #29)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta, timezone

import numpy as np
import pytest

from ionolander.processing.grid import (
    EARTH_RADIUS_KM,
    GRID_1X1,
    GRID_2P5X5,
    GridSpec,
    wrap_longitude,
)

# --- defaults and coordinates ----------------------------------------------------------------


def test_default_grid_matches_the_proposal() -> None:
    grid = GridSpec()
    assert grid == GRID_2P5X5
    assert grid.shape == (73, 72, 93)
    assert grid.n_alt == 93  # 80..1000 km in 10 km steps
    assert grid.alt[0] == 80.0
    assert grid.alt[-1] == 1000.0
    assert grid.time_step == timedelta(minutes=15)


def test_fine_grid_shape() -> None:
    assert GRID_1X1.shape == (181, 360, 93)


def test_coordinate_lengths_match_shape() -> None:
    for grid in (GRID_2P5X5, GRID_1X1, GridSpec(lat_step=5, lon_step=10, alt_step_km=20)):
        assert (grid.lat.size, grid.lon.size, grid.alt.size) == grid.shape
        assert np.all(np.diff(grid.lat) > 0)
        assert np.all(np.diff(grid.lon) > 0)
        assert np.all(np.diff(grid.alt) > 0)


def test_dims_order() -> None:
    assert GridSpec.dims == ("time", "lat", "lon", "alt")


# --- poles and the 180 degree meridian --------------------------------------------------------


def test_both_poles_are_grid_rows() -> None:
    for grid in (GRID_2P5X5, GRID_1X1):
        assert grid.lat[0] == -90.0
        assert grid.lat[-1] == 90.0
        assert np.allclose(np.diff(grid.lat), grid.lat_step)


def test_longitude_has_no_duplicated_column_at_180() -> None:
    for grid in (GRID_2P5X5, GRID_1X1):
        assert grid.lon[0] == -180.0
        assert grid.lon[-1] == pytest.approx(180.0 - grid.lon_step)
        assert 180.0 not in grid.lon
        # The step across the meridian (last column -> first column) equals the regular step.
        assert (grid.lon[0] + 360.0) - grid.lon[-1] == pytest.approx(grid.lon_step)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.0, 0.0),
        (179.0, 179.0),
        (180.0, -180.0),
        (-180.0, -180.0),
        (190.0, -170.0),
        (-190.0, 170.0),
        (360.0, 0.0),
        (540.0, -180.0),
        (-0.0, 0.0),
    ],
)
def test_wrap_longitude(value: float, expected: float) -> None:
    assert wrap_longitude(value) == pytest.approx(expected)


def test_wrap_longitude_keeps_grid_unchanged_and_stays_in_range() -> None:
    lon = GRID_1X1.lon
    assert np.allclose(wrap_longitude(lon), lon)
    samples = wrap_longitude(np.linspace(-1000.0, 1000.0, 10_001))
    assert samples.min() >= -180.0
    assert samples.max() < 180.0


# --- weights and areas -----------------------------------------------------------------------


def test_lat_weights_are_cos_lat_and_zero_at_poles() -> None:
    grid = GRID_2P5X5
    weights = grid.lat_weights()
    assert weights.shape == (grid.n_lat,)
    assert weights[0] == 0.0
    assert weights[-1] == 0.0
    assert weights[grid.n_lat // 2] == pytest.approx(1.0)  # equator
    assert np.allclose(weights[1:-1], np.cos(np.deg2rad(grid.lat[1:-1])))
    assert np.allclose(weights, weights[::-1])  # symmetric about the equator


@pytest.mark.parametrize("grid", [GRID_2P5X5, GRID_1X1, GridSpec(lat_step=30, lon_step=90)])
def test_cell_areas_cover_the_whole_sphere(grid: GridSpec) -> None:
    areas = grid.cell_areas_km2()
    assert areas.shape == (grid.n_lat, grid.n_lon)
    assert np.all(areas > 0)  # the pole caps are small but not zero
    assert areas.sum() == pytest.approx(4.0 * math.pi * EARTH_RADIUS_KM**2, rel=1e-12)


def test_cell_areas_are_largest_at_the_equator_and_symmetric() -> None:
    areas = GRID_2P5X5.cell_areas_km2()[:, 0]
    assert areas.argmax() == GRID_2P5X5.n_lat // 2
    assert np.allclose(areas, areas[::-1])


# --- voxel counts and memory -----------------------------------------------------------------


def test_voxel_counts_and_memory_match_the_documented_estimates() -> None:
    # These numbers are quoted in docs/grid.md; update both together.
    assert GRID_2P5X5.voxel_count() == 488_808
    assert GRID_2P5X5.nbytes() == 1_955_232  # about 2 MB per epoch in float32
    assert GRID_1X1.voxel_count() == 6_059_880
    assert GRID_1X1.nbytes() == 24_239_520  # about 24 MB per epoch in float32
    assert GRID_1X1.nbytes(dtype=np.uint8) == 6_059_880  # about 6 MB quantized to 8 bit


def test_voxel_count_scales_with_epochs() -> None:
    assert GRID_2P5X5.voxel_count(96) == 96 * GRID_2P5X5.voxel_count()
    assert GRID_2P5X5.voxel_count(0) == 0
    with pytest.raises(ValueError, match="n_epochs"):
        GRID_2P5X5.voxel_count(-1)


def test_summary() -> None:
    summary = GRID_2P5X5.summary()
    assert summary["shape"] == (73, 72, 93)
    assert summary["float32_mb_per_epoch"] == pytest.approx(1.955232)
    assert summary["float32_mb_per_day"] == pytest.approx(1.955232 * 96)


# --- time axis -------------------------------------------------------------------------------


def test_times_for_one_day() -> None:
    times = GRID_2P5X5.times(datetime(2015, 3, 17), datetime(2015, 3, 18))
    assert times.dtype == np.dtype("datetime64[ns]")
    assert times.size == 97  # both ends included
    assert times[0] == np.datetime64("2015-03-17T00:00")
    assert times[-1] == np.datetime64("2015-03-18T00:00")
    assert np.all(np.diff(times) == np.timedelta64(15, "m"))


def test_times_end_not_on_a_step_is_excluded() -> None:
    grid = GridSpec(time_step=timedelta(hours=1))
    times = grid.times(datetime(2024, 5, 10, 0, 0), datetime(2024, 5, 10, 2, 30))
    assert times[-1] == np.datetime64("2024-05-10T02:00")
    assert times.size == 3


def test_times_converts_aware_datetimes_to_utc() -> None:
    istanbul = timezone(timedelta(hours=3))
    times = GRID_2P5X5.times(
        datetime(2024, 5, 10, 3, 0, tzinfo=istanbul), datetime(2024, 5, 10, 0, 15, tzinfo=UTC)
    )
    assert (
        times.tolist()
        == np.array(["2024-05-10T00:00", "2024-05-10T00:15"], dtype="datetime64[ns]").tolist()
    )


def test_times_rejects_reversed_range() -> None:
    with pytest.raises(ValueError, match="before start"):
        GRID_2P5X5.times(datetime(2024, 5, 11), datetime(2024, 5, 10))


# --- validation ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"lat_step": 0}, "lat_step must be positive"),
        ({"lon_step": -5}, "lon_step must be positive"),
        ({"alt_step_km": 0}, "alt_step_km must be positive"),
        ({"time_step": timedelta(0)}, "time_step must be positive"),
        ({"lat_step": 7}, "does not divide"),
        ({"lon_step": 7}, "does not divide"),
        ({"alt_step_km": 7}, "does not divide"),
        ({"alt_min_km": -10}, "must not be negative"),
        ({"alt_min_km": 1000, "alt_max_km": 80}, "must be greater"),
    ],
)
def test_invalid_grids_are_rejected(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        GridSpec(**kwargs)  # type: ignore[arg-type]


def test_grid_is_immutable() -> None:
    grid = GridSpec()
    with pytest.raises(AttributeError):
        grid.lat_step = 1.0  # type: ignore[misc]


# --- configuration round trip ----------------------------------------------------------------


def test_from_dict_and_to_dict_round_trip() -> None:
    grid = GridSpec.from_dict({"lat_step": 1, "lon_step": 1, "time_step_minutes": 5})
    assert grid == GridSpec(lat_step=1.0, lon_step=1.0, time_step=timedelta(minutes=5))
    assert GridSpec.from_dict(grid.to_dict()) == grid
    assert grid.to_dict()["time_step_minutes"] == 5.0


def test_from_dict_uses_defaults_for_missing_keys() -> None:
    assert GridSpec.from_dict({}) == GridSpec()


def test_from_dict_rejects_unknown_keys() -> None:
    with pytest.raises(ValueError, match="unknown grid settings"):
        GridSpec.from_dict({"lat_stpe": 1})
