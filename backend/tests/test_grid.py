"""Common 4D grid (issue #29)."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from ionolander.processing.grid import (
    DEFAULT_GRID,
    EARTH_RADIUS_KM,
    PRESETS,
    GridSpec,
    configured_grid,
    grid_from_name,
    wrap_lon,
)


def test_default_grid_matches_the_proposal() -> None:
    g = DEFAULT_GRID
    assert g.name == "2.5x5"
    assert g.alt[0] == 80.0 and g.alt[-1] == 1000.0 and g.nalt == 93
    assert g.volume_shape == (93, 73, 72)
    assert g.voxels_per_epoch == 93 * 73 * 72 == 488_808


@pytest.mark.parametrize("name", list(PRESETS))
def test_poles_are_rows_and_the_seam_is_not_duplicated(name: str) -> None:
    g = PRESETS[name]
    assert g.lat[0] == -90.0 and g.lat[-1] == 90.0
    assert np.allclose(np.diff(g.lat), g.lat_step)
    assert g.lon[0] == -180.0
    assert g.lon[-1] == pytest.approx(180.0 - g.lon_step)
    assert 180.0 not in g.lon  # +180 is the same meridian as -180
    assert np.allclose(np.diff(g.lon), g.lon_step)


@pytest.mark.parametrize("name", list(PRESETS))
def test_cell_areas_tile_the_sphere(name: str) -> None:
    g = PRESETS[name]
    area = g.cell_area_km2()
    assert area.shape == g.horizontal_shape
    assert area.sum() == pytest.approx(4 * np.pi * EARTH_RADIUS_KM**2, rel=1e-12)
    # equator cells are the largest, the polar caps the smallest; cos(latitude) shape in between
    equator = int(np.argmin(np.abs(g.lat)))
    assert area[equator, 0] == area.max()
    inner = slice(1, -1)
    ratio = area[inner, 0] / area[equator, 0]
    np.testing.assert_allclose(ratio, np.cos(np.deg2rad(g.lat[inner])), rtol=1e-3)
    assert g.area_weights().sum() == pytest.approx(1.0)


def test_area_mean_ignores_missing_cells_and_weights_by_area() -> None:
    g = DEFAULT_GRID
    field = np.where(np.abs(g.lat)[:, None] < 30, 10.0, 0.0) * np.ones(g.nlon)
    expected = np.sin(np.deg2rad(30.0 - g.lat_step / 2))  # share of the sphere with |lat| < 30
    assert g.area_mean(field) == pytest.approx(10.0 * expected, rel=0.02)
    field[0] = np.nan
    assert np.isfinite(g.area_mean(field))
    assert np.isnan(g.area_mean(np.full(g.horizontal_shape, np.nan)))


def test_memory_estimates_match_the_documented_numbers() -> None:
    coarse, fine = PRESETS["2.5x5"].memory_estimate(), PRESETS["1x1"].memory_estimate()
    assert coarse["voxels_per_epoch"] == 488_808
    assert coarse["mib_per_epoch"] == {"float32": 1.86, "uint16": 0.93, "uint8": 0.47}
    assert fine["voxels_per_epoch"] == 93 * 181 * 360 == 6_059_880
    assert fine["mib_per_epoch"] == {"float32": 23.12, "uint16": 11.56, "uint8": 5.78}
    assert coarse["epochs_per_day"] == 96  # 15 minute default time step


def test_time_axis_is_inclusive_and_regular() -> None:
    g = GridSpec(time_step_minutes=60)
    t = g.times(datetime(2024, 5, 10, tzinfo=UTC), datetime(2024, 5, 11, tzinfo=UTC))
    assert t.size == 25
    assert str(t[0]) == "2024-05-10T00:00:00" and str(t[-1]) == "2024-05-11T00:00:00"
    with pytest.raises(ValueError, match="before"):
        g.times("2024-05-11", "2024-05-10")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lat_step": 7.0},
        {"lon_step": 7.0},
        {"alt_min_km": 500.0, "alt_max_km": 100.0},
        {"alt_step_km": 7.0},
        {"time_step_minutes": 0.0},
    ],
)
def test_invalid_grids_are_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="invalid grid"):
        GridSpec(**kwargs)


def test_names_attributes_and_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert grid_from_name("1x1") == PRESETS["1x1"]
    assert grid_from_name("2.5x5", time_step_minutes=30).time_step_minutes == 30
    assert grid_from_name("2x2").nlat == 91
    with pytest.raises(ValueError, match="look like"):
        grid_from_name("fine")
    g = grid_from_name("1x1", alt_step_km=20)
    assert GridSpec.from_attrs(g.to_attrs()) == g
    monkeypatch.setenv("IONOLANDER_GRID", "1x1")
    assert configured_grid() == PRESETS["1x1"]
    monkeypatch.delenv("IONOLANDER_GRID")
    assert configured_grid() == DEFAULT_GRID


def test_wrap_lon_uses_the_grid_convention() -> None:
    np.testing.assert_allclose(
        wrap_lon([180.0, 190.0, -180.0, 359.0, 0.0]), [-180.0, -170.0, -180.0, -1.0, 0.0]
    )
