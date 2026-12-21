"""Tests for the synthetic Chapman test-volume generator (issue C1, #12)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from ionolander.cli import main
from ionolander.processing import synthetic
from ionolander.processing.grid import GridSpec

# --- determinism -----------------------------------------------------------------------------


def test_same_seed_gives_identical_volume() -> None:
    a = synthetic.synthetic_dataset(size=16, seed=7)
    b = synthetic.synthetic_dataset(size=16, seed=7)
    assert np.array_equal(a["ne"].values, b["ne"].values)


def test_different_seed_changes_the_volume() -> None:
    a = synthetic.synthetic_dataset(size=16, seed=1)
    b = synthetic.synthetic_dataset(size=16, seed=2)
    assert not np.array_equal(a["ne"].values, b["ne"].values)


def test_seed_none_gives_smooth_fields() -> None:
    lat, lon, _ = synthetic.cube_axes(16)
    smooth = synthetic.default_fields(lat, lon, seed=None)
    no_noise = synthetic.default_fields(lat, lon, seed=3, noise=0.0)
    assert np.array_equal(smooth.nmf2, no_noise.nmf2)


# --- shape and parameters --------------------------------------------------------------------


def test_cube_axes() -> None:
    lat, lon, alt = synthetic.cube_axes(128)
    assert (lat.size, lon.size, alt.size) == (128, 128, 128)
    assert (lat[0], lat[-1]) == (-90.0, 90.0)
    assert lon[0] == -180.0
    assert lon[-1] == pytest.approx(180.0 - 360.0 / 128)
    assert (alt[0], alt[-1]) == (80.0, 1000.0)


def test_128_cube_dataset() -> None:
    ds = synthetic.synthetic_dataset(size=128)
    assert ds["ne"].dims == ("lat", "lon", "alt")
    assert ds["ne"].shape == (128, 128, 128)
    assert np.all(ds["ne"].values > 0)
    assert np.all(np.isfinite(ds["ne"].values))


def test_common_grid_dataset_has_10_km_levels() -> None:
    ds = synthetic.synthetic_dataset(grid=GridSpec(lat_step=2.5, lon_step=5.0))
    assert ds["ne"].shape == (73, 72, 93)
    assert np.allclose(np.diff(ds["alt"].values), 10.0)


def test_fields_are_ionosphere_like() -> None:
    lat, lon, _ = synthetic.cube_axes(64)
    fields = synthetic.default_fields(lat, lon, seed=None)
    assert np.all((fields.hmf2_km >= 250.0) & (fields.hmf2_km <= 350.0))
    assert np.all((fields.scale_height_km >= 40.0) & (fields.scale_height_km <= 60.0))
    assert fields.nmf2.max() <= 1.0e12 * 1.0001
    day = fields.nmf2[:, np.argmin(np.abs(lon))].mean()
    night = fields.nmf2[:, np.argmin(np.abs(np.abs(lon) - 180.0))].mean()
    assert day > 5 * night


def test_peak_of_every_column_is_at_hmf2() -> None:
    lat, lon, _ = synthetic.cube_axes(16)
    fields = synthetic.default_fields(lat, lon)
    alt = np.arange(80.0, 1000.0 + 0.5, 0.5)
    ne = synthetic.chapman_volume(fields, alt)
    assert np.allclose(alt[ne.argmax(axis=-1)], fields.hmf2_km, atol=0.5)


def test_fields_validate_shapes_and_signs() -> None:
    lat, lon, _ = synthetic.cube_axes(8)
    good = synthetic.default_fields(lat, lon)
    with pytest.raises(ValueError, match="shape"):
        synthetic.ChapmanFields(lat, lon, good.nmf2[:4], good.hmf2_km, good.scale_height_km)
    with pytest.raises(ValueError, match="positive"):
        synthetic.ChapmanFields(lat, lon, -good.nmf2, good.hmf2_km, good.scale_height_km)


# --- acceptance criterion: numerical VTEC within 1% of the analytic value -------------------


@pytest.mark.parametrize(
    "ds",
    [
        pytest.param(synthetic.synthetic_dataset(size=128), id="cube-128"),
        pytest.param(synthetic.synthetic_dataset(grid=GridSpec()), id="grid-2.5x5-10km"),
    ],
)
def test_numerical_vtec_matches_analytic_within_1_percent(ds: xr.Dataset) -> None:
    numeric = synthetic.volume_vtec_tecu(ds)
    exact = ds["vtec_analytic"].values
    approx = ds["vtec_analytic_inf"].values
    assert np.max(np.abs(numeric / exact - 1.0)) < 0.01
    # The issue's NmF2 * H * sqrt(2*pi*e) approximation is also within 1% for these layers.
    assert np.max(np.abs(numeric / approx - 1.0)) < 0.01


# --- 8-bit quantization ----------------------------------------------------------------------


def test_quantization_round_trip_error_is_within_half_a_step() -> None:
    ne = np.logspace(synthetic.LOG10_MIN, synthetic.LOG10_MAX, 10_000)
    restored = synthetic.dequantize_log10(synthetic.quantize_log10(ne))
    half_step = 0.5 * (synthetic.LOG10_MAX - synthetic.LOG10_MIN) / 255.0
    bound = 10.0**half_step - 1.0  # about 1.4% for 3 decades in 8 bits
    assert np.max(np.abs(restored / ne - 1.0)) <= bound + 1e-12


def test_quantization_clips_out_of_range_values() -> None:
    q = synthetic.quantize_log10(np.array([1.0, 1e8, 1e13]))
    assert q.tolist() == [0, 0, 255]
    with pytest.raises(ValueError, match="greater"):
        synthetic.quantize_log10(np.array([1e10]), 12.0, 9.0)


# --- exports ---------------------------------------------------------------------------------


def test_write_raw_layout_and_metadata(tmp_path: Path) -> None:
    ds = synthetic.synthetic_dataset(size=16)
    meta = synthetic.write_raw(ds, tmp_path / "vol")
    data = (tmp_path / "vol.raw").read_bytes()
    assert len(data) == 16**3 == meta["bytes"]
    assert meta["sha256"] == hashlib.sha256(data).hexdigest()
    assert json.loads((tmp_path / "vol.json").read_text()) == meta

    # Order is (alt, lat, lon) with longitude fastest, as in tools/bench/make_synthetic_volume.py.
    cube = np.frombuffer(data, dtype=np.uint8).reshape(16, 16, 16)
    expected = synthetic.quantize_log10(ds["ne"].values)  # (lat, lon, alt)
    assert np.array_equal(cube, np.transpose(expected, (2, 0, 1)))


def test_netcdf_and_zarr_round_trip(tmp_path: Path) -> None:
    ds = synthetic.synthetic_dataset(size=12)
    nc = synthetic.write_netcdf(ds, tmp_path / "vol.nc")
    zr = synthetic.write_zarr(ds, tmp_path / "vol.zarr")
    for path, kwargs in (
        (nc, {"engine": "netcdf4"}),
        (zr, {"engine": "zarr", "consolidated": False}),
    ):
        with xr.open_dataset(path, **kwargs) as loaded:
            assert np.allclose(loaded["ne"].values, ds["ne"].values)
            assert np.allclose(loaded["vtec_analytic"].values, ds["vtec_analytic"].values)
            assert loaded["ne"].attrs["units"] == "m-3"
            assert loaded.attrs["generator"] == synthetic.GENERATOR


# --- command line ----------------------------------------------------------------------------


def test_cli_writes_all_formats(tmp_path: Path) -> None:
    out = tmp_path / "volume-16"
    assert main(["synthetic", "--size", "16", "--out", str(out)]) == 0
    assert (tmp_path / "volume-16.raw").stat().st_size == 16**3
    assert (tmp_path / "volume-16.json").exists()
    assert (tmp_path / "volume-16.nc").exists()
    assert (tmp_path / "volume-16.zarr").is_dir()


def test_cli_single_format_on_common_grid(tmp_path: Path) -> None:
    out = tmp_path / "grid"
    assert main(["synthetic", "--grid", "2.5x5", "--format", "raw", "--out", str(out)]) == 0
    meta = json.loads((tmp_path / "grid.json").read_text())
    assert meta["shape"] == {"alt": 93, "lat": 73, "lon": 72}
    assert not (tmp_path / "grid.nc").exists()
