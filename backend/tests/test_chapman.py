"""Synthetic Chapman test volume (issue #12).

Tests ported unchanged from ``tests/test_processing.py`` on the ``ionolander-test`` branch.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import xarray as xr

from ionolander.cli import main
from ionolander.compute import ops
from ionolander.processing import chapman


def test_chapman_volume_matches_the_analytic_vtec() -> None:
    lat = np.linspace(-90.0, 90.0, 19)
    lon = np.arange(-180.0, 180.0, 10.0)
    alt = np.arange(80.0, 1000.0 + 1e-6, 10.0)
    ds = chapman.generate(lat, lon, alt, seed=3)
    exact, numeric = ds["vtec_analytic"].values, ds["vtec_numeric"].values
    assert np.max(np.abs(numeric - exact) / exact) < 0.01  # issue #12 acceptance: within 1 %
    assert (ds["vtec_analytic_infinite"].values >= exact * 0.999).all()
    assert (exact > 0.99 * ds["vtec_analytic_infinite"].values).all()
    peak = ds["ne"].values.argmax(axis=0)
    np.testing.assert_allclose(alt[peak], ds["hmf2"].values, atol=10.0)  # one altitude step


def test_chapman_is_seeded() -> None:
    lat, lon, alt = chapman.prototype_axes(16)
    a = chapman.generate(lat, lon, alt, seed=1)["ne"].values
    np.testing.assert_array_equal(a, chapman.generate(lat, lon, alt, seed=1)["ne"].values)
    assert not np.array_equal(a, chapman.generate(lat, lon, alt, seed=2)["ne"].values)


def test_chapman_exports(tmp_path: Path) -> None:
    ds = chapman.generate(*chapman.prototype_axes(24), seed=0)
    meta = chapman.write_u8(ds, tmp_path / "cube")
    raw = (tmp_path / "cube.raw").read_bytes()
    assert len(raw) == 24**3 and meta["shape"] == [24, 24, 24]
    assert json.loads((tmp_path / "cube.json").read_text())["sha256"] == meta["sha256"]
    q = np.frombuffer(raw, np.uint8).reshape(24, 24, 24)
    ne = ds["ne"].values
    ok = ne > 1.0e8
    back = ops.dequantize_log(q, bits=8)
    assert np.max(np.abs(back[ok] - ne[ok]) / ne[ok]) <= ops.max_quantization_error(8) + 1e-4
    for suffix in (".nc", ".zarr"):
        path = chapman.write_dataset(ds, tmp_path / f"cube{suffix}")
        back_ds = (
            xr.open_zarr(path, consolidated=False) if suffix == ".zarr" else xr.open_dataset(path)
        )
        np.testing.assert_allclose(back_ds["vtec_analytic"].values, ds["vtec_analytic"].values)
        back_ds.close()


def test_cli_synthetic(tmp_path: Path) -> None:
    assert (
        main(
            ["synthetic", "--size", "24", "--out", str(tmp_path / "s" / "cube"), "--format", "raw"]
        )
        == 0
    )
    assert (tmp_path / "s" / "cube.raw").stat().st_size == 24**3
