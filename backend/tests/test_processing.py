"""Processing (S4): harmonisation (#30), merge (Eq. 5), volume (Eq. 6), store, Chapman test volume (#12),
synthetic demo products and the end-to-end pipeline."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from ionolander.cli import main
from ionolander.compute import ops
from ionolander.events import Event
from ionolander.ingest.adapter import Provenance, unified_dataset
from ionolander.ingest.dataset import validate_or_raise
from ionolander.ingest.ionex import IonexAdapter
from ionolander.processing import chapman, synthetic
from ionolander.processing.config import (
    FLAG_FULL,
    FLAG_MODEL_FILLED,
    FLAG_POLE_FILLED,
    FLAG_TIME_INTERPOLATED,
    product_settings,
)
from ionolander.processing.grid import DEFAULT_GRID, GridSpec
from ionolander.processing.harmonize import Harmonized, choose_method, harmonize
from ionolander.processing.merge import estimate_bias, merge
from ionolander.processing.pipeline import ProcessingError, dataset_id, event_times, make_demo, run
from ionolander.processing.store import Catalogue, CatalogueEntry, open_product, write_product
from ionolander.processing.volume import (
    build_epoch,
    drivers_from_daily,
    drivers_from_indices,
    fill_gaps,
)

FIXTURES = Path(__file__).parent / "fixtures"
IGS = FIXTURES / "IGS0OPSFIN_20241310000_01D_02H_GIM_first3maps.INX.gz"
GIM_LAT = np.arange(-87.5, 87.5 + 1e-6, 2.5)
GIM_LON = np.arange(-180.0, 180.0, 5.0)
T0 = np.datetime64("2024-05-10T00:00:00", "s")
HOUR = np.timedelta64(3600, "s")


def unified(
    times: np.ndarray,
    lat: np.ndarray,
    lon: np.ndarray,
    vtec: np.ndarray,
    sigma: np.ndarray | None = None,
    source: str = "igs-gim",
) -> xr.Dataset:
    prov = Provenance(
        source=source,
        product="final",
        retrieved_at="2026-01-01T00:00:00Z",
        source_files=("test",),
        source_sha256=("0" * 64,),
        quality_flag="final",
    )
    ds = unified_dataset(times, lat, lon, vtec, sigma, title="test", provenance=prov)
    validate_or_raise(ds)
    return ds


def local_time_pattern(times: np.ndarray, lon: np.ndarray, nlat: int) -> np.ndarray:
    """10 + 5 cos(2 pi (LT - 14 h) / 24): fixed in local time, so it moves 15 degrees per hour."""
    ut = (times - times.astype("datetime64[D]")).astype(float) / 3600.0
    phase = np.deg2rad(15.0 * ut[:, None] + lon[None, :] - 210.0)
    return np.repeat((10.0 + 5.0 * np.cos(phase))[:, None, :], nlat, axis=1)


# -- harmonisation (#30) ----------------------------------------------------------------------------------


def test_constant_field_stays_constant_including_poles() -> None:
    times = T0 + 2 * HOUR * np.arange(3)
    ds = unified(
        times,
        GIM_LAT,
        GIM_LON,
        np.full((3, GIM_LAT.size, GIM_LON.size), 20.0),
        np.full((3, GIM_LAT.size, GIM_LON.size), 2.0),
    )
    h = harmonize(ds, DEFAULT_GRID, times)
    assert h.method == "bilinear"
    np.testing.assert_allclose(h.vtec, 20.0, atol=1e-4)
    np.testing.assert_allclose(h.sigma, 2.0, atol=1e-4)
    assert h.coverage == 1.0
    assert (h.flag[:, 0, :] & FLAG_POLE_FILLED).all() and (
        h.flag[:, -1, :] & FLAG_POLE_FILLED
    ).all()
    assert (h.flag[:, 36, :] & FLAG_FULL).all() and not (h.flag[:, 36, :] & FLAG_POLE_FILLED).any()


def test_bilinear_interpolates_across_the_dateline() -> None:
    lon_r = np.deg2rad(GIM_LON)
    field = 10.0 + 5.0 * np.cos(lon_r)[None, None, :] * np.ones((1, GIM_LAT.size, 1))
    ds = unified(T0[None], GIM_LAT, GIM_LON, field)
    grid = GridSpec(lat_step=1.0, lon_step=1.0)
    h = harmonize(ds, grid, T0[None])
    expected = 10.0 + 5.0 * np.cos(np.deg2rad(grid.lon))
    band = np.abs(grid.lat) <= 85.0
    np.testing.assert_allclose(
        h.vtec[0][band], np.broadcast_to(expected, (band.sum(), grid.nlon)), atol=0.01
    )
    seam = (grid.lon > 175.0) | (grid.lon < -175.0)
    assert np.isfinite(h.vtec[0][:, seam]).all()


def test_finer_source_uses_the_area_mean() -> None:
    lat = np.arange(-89.5, 90.0, 1.0)
    lon = np.arange(-179.5, 180.0, 1.0)
    ds = unified(T0[None], lat, lon, np.full((1, lat.size, lon.size), 7.0))
    assert choose_method(ds, DEFAULT_GRID) == "area-mean"
    h = harmonize(ds, DEFAULT_GRID, T0[None])
    assert h.method == "area-mean"
    np.testing.assert_allclose(h.vtec[np.isfinite(h.vtec)], 7.0, atol=1e-4)
    gim = unified(T0[None], GIM_LAT, GIM_LON, np.full((1, GIM_LAT.size, GIM_LON.size), 7.0))
    assert choose_method(gim, DEFAULT_GRID) == "bilinear"


def test_time_interpolation_follows_the_sun() -> None:
    native = T0 + 2 * HOUR * np.arange(2)
    ds = unified(native, GIM_LAT, GIM_LON, local_time_pattern(native, GIM_LON, GIM_LAT.size))
    grid = GridSpec(time_step_minutes=60)
    target = T0 + HOUR * np.arange(3)
    truth = local_time_pattern(target, grid.lon, grid.nlat)
    band = np.abs(grid.lat) <= 85.0
    rotated = harmonize(ds, grid, target)
    np.testing.assert_allclose(rotated.vtec[1][band], truth[1][band], atol=1e-3)
    assert (rotated.flag[1] & FLAG_TIME_INTERPOLATED).all()
    assert not (rotated.flag[0] & FLAG_TIME_INTERPOLATED).any()

    from ionolander.processing.harmonize import horizontal, temporal

    v, s, f, _ = horizontal(ds, grid)
    plain, _, _ = temporal(native, v, s, f, grid, target, rotate=False)
    assert np.abs(plain[1][band] - truth[1][band]).max() > 0.1


def test_finer_cadence_is_averaged_over_the_step() -> None:
    native = T0 + np.timedelta64(300, "s") * np.arange(13)  # 5 min for one hour
    minutes = np.arange(13) * 5.0
    vtec = np.broadcast_to((minutes / 5.0)[:, None, None], (13, GIM_LAT.size, GIM_LON.size)).copy()
    ds = unified(native, GIM_LAT, GIM_LON, vtec)
    target = T0 + np.timedelta64(900, "s") * np.arange(1, 4)  # 15, 30, 45 min
    h = harmonize(ds, DEFAULT_GRID, target)
    for k, minute in enumerate((15, 30, 45)):
        np.testing.assert_allclose(h.vtec[k], minute / 5.0, atol=1e-4)


def test_gaps_longer_than_max_gap_stay_empty() -> None:
    native = T0 + 6 * HOUR * np.arange(2)
    ds = unified(native, GIM_LAT, GIM_LON, np.full((2, GIM_LAT.size, GIM_LON.size), 5.0))
    target = T0 + HOUR * np.arange(7)
    h = harmonize(ds, GridSpec(time_step_minutes=60), target, max_gap_hours=3.0)
    assert np.isfinite(h.vtec[0]).all() and np.isfinite(h.vtec[6]).all()
    assert np.isnan(h.vtec[1:6]).all() and (h.flag[1:6] == 0).all()


# -- merge (Eq. 5) ----------------------------------------------------------------------------------------


def harmonized(source: str, vtec: np.ndarray, sigma: float = 1.0) -> Harmonized:
    times = T0 + HOUR * np.arange(vtec.shape[0])
    s = np.where(np.isfinite(vtec), sigma, np.nan).astype(np.float32)
    flag = np.where(np.isfinite(vtec), FLAG_FULL, 0).astype(np.uint8)
    return Harmonized(source, times, vtec.astype(np.float32), s, flag, "bilinear")


def test_merge_removes_the_bias_and_weights_by_variance() -> None:
    rng = np.random.default_rng(1)
    truth = rng.uniform(5.0, 60.0, (2, 20, 30))
    igs = harmonized("igs-gim", truth)
    cod = harmonized("cod-gim", truth + 2.0)
    result = merge([cod, igs])
    assert result.reference == "igs-gim"
    assert result.bias == {"cod-gim": 2.0, "igs-gim": 0.0}
    np.testing.assert_allclose(result.vtec, truth, atol=1e-4)
    w = [1.0 / (1.0 + product_settings(s).sigma_r ** 2) for s in ("igs-gim", "cod-gim")]
    np.testing.assert_allclose(result.sigma, 1.0 / np.sqrt(sum(w)), rtol=1e-5)
    assert (result.count == 2).all() and (result.mask == 3).all()


def test_merge_with_partial_coverage() -> None:
    truth = np.full((1, 10, 10), 30.0)
    partial = truth.copy()
    partial[:, :, 5:] = np.nan
    result = merge(
        [harmonized("igs-gim", np.full((1, 10, 10), np.nan)), harmonized("cod-gim", partial)]
    )
    assert np.isnan(result.vtec[:, :, 5:]).all()
    np.testing.assert_allclose(result.vtec[:, :, :5], 30.0)
    assert (result.count[:, :, :5] == 1).all() and (result.count[:, :, 5:] == 0).all()
    assert (result.mask[:, :, :5] == 2).all()
    assert result.bias["cod-gim"] == 0.0  # no overlap with the reference


def test_merge_rejects_mismatched_products() -> None:
    with pytest.raises(ValueError, match="same grid"):
        merge(
            [harmonized("igs-gim", np.zeros((2, 4, 4))), harmonized("cod-gim", np.zeros((3, 4, 4)))]
        )
    with pytest.raises(ValueError, match="nothing"):
        merge([])


def test_bias_needs_enough_overlap() -> None:
    a = np.full(100, 12.0)
    assert estimate_bias(a, a - 1.5) == (1.5, 100)
    assert estimate_bias(a[:10], a[:10] - 1.5) == (0.0, 10)


# -- volume (Eq. 6) and drivers ----------------------------------------------------------------------------


def test_storm_age_from_daily_values() -> None:
    times = T0 + HOUR * np.arange(48)
    daily = {
        date(2024, 5, 10): {"kp_max": 3.0, "f107": 200.0},
        date(2024, 5, 11): {"kp_max": 8.0, "dst_min": -400},
    }
    d = drivers_from_daily(daily, times)
    assert d.origin == "catalogue"
    assert (d.storm_age_hours[:24] == 0).all()
    np.testing.assert_allclose(d.storm_age_hours[24:], np.arange(24))
    assert d.f107[30] == 200.0  # missing values come from the nearest day
    assert d.dst[0] == -400.0


def test_drivers_from_hourly_indices() -> None:
    hours = T0 + HOUR * np.arange(24)
    kp = np.full(24, 2.0)
    kp[5:] = 6.0
    kp[10] = np.nan
    ds = xr.Dataset(
        {
            "kp": ("time", kp),
            "f107": ("time", np.full(24, 150.0)),
            "dst": ("time", np.full(24, np.nan)),
        },
        coords={"time": hours.astype("datetime64[ns]")},
    )
    grid_times = T0 + np.timedelta64(900, "s") * np.arange(96)
    d = drivers_from_indices(ds, grid_times)
    assert d.origin == "indices"
    assert d.kp[4 * 6] == 6.0 and d.storm_age_hours[4 * 6] == 1.0
    assert np.isfinite(d.kp).all() and (d.dst == 0.0).all()


def test_fill_gaps_scales_the_model() -> None:
    vtec = np.full((10, 10), 20.0, np.float32)
    vtec[:, 5:] = np.nan
    flag = np.where(np.isfinite(vtec), FLAG_FULL, 0).astype(np.uint8)
    filled, new_flag, ratio = fill_gaps(vtec, np.full((10, 10), 10.0, np.float32), flag)
    assert ratio == pytest.approx(2.0)
    np.testing.assert_allclose(filled, 20.0)
    assert (new_flag[:, 5:] == FLAG_MODEL_FILLED).all() and (new_flag[:, :5] == FLAG_FULL).all()


def test_volume_integrates_back_to_the_vtec() -> None:
    grid = GridSpec(lat_step=10.0, lon_step=20.0)
    bg = ops.empirical_maps(
        grid.lat, grid.lon, ut_hours=14.0, day_of_year=131.0, f107=180.0, kp=3.0
    )
    vtec = (bg.vtec * 1.3).astype(np.float32)
    epoch = build_epoch(vtec, np.full(vtec.shape, FLAG_FULL, np.uint8), bg, grid.alt)
    assert epoch.ne_q8.shape == grid.volume_shape and epoch.ne_q8.dtype == np.uint8
    ne = ops.dequantize_log(epoch.ne_q8, bits=8)
    column = ops.column_derived(np.nan_to_num(ne), grid.alt)["vtec"]
    np.testing.assert_allclose(column, vtec, rtol=0.03)
    np.testing.assert_allclose(epoch.fof2, 8.98e-6 * np.sqrt(epoch.nmf2), rtol=1e-5)
    assert epoch.fill_ratio == pytest.approx(1.3, rel=1e-3)  # median observed / model


# -- store -------------------------------------------------------------------------------------------------


def entry(dataset: str = "e__demo__2.5x5") -> CatalogueEntry:
    return CatalogueEntry(
        dataset,
        "e",
        "demo",
        "2.5x5",
        "products/x.zarr",
        "2024-05-10T00:00:00Z",
        "2024-05-10T23:45:00Z",
        96,
        15.0,
        ["a", "b"],
        "now",
        "cpu",
        {"vtec_max": 1.0},
    )


def test_catalogue_round_trip(tmp_path: Path) -> None:
    cat = Catalogue(tmp_path / "c.sqlite")
    assert cat.entries() == [] and cat.get("x") is None
    cat.register(entry(), [{"source": "a", "file": "f1", "sha256": "0" * 64}])
    cat.register(entry(), [{"source": "a", "file": "f2"}])  # re-registering replaces
    assert [e.id for e in cat.entries()] == ["e__demo__2.5x5"]
    got = cat.get("e__demo__2.5x5")
    assert got is not None and got.sources == ["a", "b"] and got.summary == {"vtec_max": 1.0}
    assert [i["file"] for i in cat.inputs("e__demo__2.5x5")] == ["f2"]
    assert cat.entries("other") == []
    cat.remove("e__demo__2.5x5")
    assert cat.entries() == [] and cat.inputs("e__demo__2.5x5") == []


def test_product_store_round_trip(tmp_path: Path) -> None:
    times = (T0 + HOUR * np.arange(3)).astype("datetime64[ns]")
    ds = xr.Dataset(
        {"v": (("time", "x"), np.arange(6.0).reshape(3, 2)), "k": ("x", [1, 2])},
        coords={"time": times},
    )
    path = write_product(ds, tmp_path / "p.zarr")
    write_product(ds * 2, path)  # overwrite in place
    back = open_product(path)
    np.testing.assert_array_equal(back["v"].values, np.arange(6.0).reshape(3, 2) * 2)
    assert back["v"].encoding["chunks"][0] == 1
    assert not list(tmp_path.glob(".tmp-*"))


# -- Chapman test volume (#12) ------------------------------------------------------------------------------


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


# -- synthetic products --------------------------------------------------------------------------------------


EVENT = Event(
    id="test-storm", name="Test storm", start=date(2024, 5, 10), end=date(2024, 5, 10), type="storm"
)
DAILY = {date(2024, 5, 10): {"kp_max": 8.0, "f107": 200.0, "dst_min": -300.0}}


def test_synthetic_products_are_valid_unified_datasets() -> None:
    drivers = drivers_from_daily(DAILY, T0 + HOUR * np.arange(24))
    gim = synthetic.make_product("synthetic-gim", EVENT, drivers)
    validate_or_raise(gim)
    assert gim.sizes["time"] == 13 and gim.attrs["quality_flag"] == "synthetic"
    assert np.isfinite(gim["vtec"].values).all()
    dense = synthetic.make_product("synthetic-dense", EVENT, drivers)
    validate_or_raise(dense)
    assert dense.sizes["time"] == 97
    land = np.isfinite(dense["vtec"].values[0]).mean()
    assert 0.1 < land < 0.5
    with pytest.raises(KeyError):
        synthetic.spec("nope")


def test_catalogue_daily_indices_of_the_real_catalogue() -> None:
    repo = Path(__file__).resolve().parents[2] / "data" / "events.yaml"
    daily = synthetic.catalogue_daily_indices("storm-2024-05", repo)
    assert daily[date(2024, 5, 11)]["kp_max"] == 9.0
    with pytest.raises(KeyError):
        synthetic.catalogue_daily_indices("nope", repo)


# -- pipeline ---------------------------------------------------------------------------------------------------


COARSE = GridSpec(lat_step=5.0, lon_step=10.0, alt_step_km=20.0, time_step_minutes=60.0)

CATALOGUE_YAML = """
version: 1
events:
  - id: test-storm
    name: Test storm
    type: storm
    start: 2024-05-10
    end: 2024-05-10
    indices:
      days:
        2024-05-10: {kp_max: 8.0, f107: 200.0, dst_min: -300}
"""


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "events.yaml").write_text(CATALOGUE_YAML, encoding="utf-8")
    monkeypatch.setenv("IONOLANDER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("IONOLANDER_EVENTS", raising=False)
    return tmp_path


def test_event_times_cover_whole_days() -> None:
    times = event_times(EVENT, DEFAULT_GRID)
    assert (
        times.size == 96 and times[0] == T0 and times[-1] == T0 + np.timedelta64(23 * 60 + 45, "m")
    )


def test_demo_pipeline_end_to_end(data_dir: Path) -> None:
    result = make_demo("test-storm", grid=COARSE)
    assert result.dataset_id == dataset_id("test-storm", "demo", COARSE) == "test-storm__demo__5x10"
    assert result.path == data_dir / "products" / "test-storm__demo__5x10.zarr"
    assert set(result.timings.stages) == {
        "load",
        "harmonize",
        "merge",
        "drivers",
        "volume",
        "write",
    }
    entry = Catalogue().get(result.dataset_id)
    assert entry is not None and entry.path == "products/test-storm__demo__5x10.zarr"
    assert entry.n_epochs == 24 and entry.sources == ["synthetic-gim", "synthetic-dense"]
    assert entry.summary["bias"]["synthetic-dense"] == pytest.approx(1.0, abs=0.2)
    assert entry.summary["drivers"] == "catalogue"
    ds = open_product(result.path)
    assert ds["ne_q8"].shape == (24, COARSE.nalt, COARSE.nlat, COARSE.nlon)
    assert (ds["ne_q8"].values > 0).all()
    assert np.isfinite(ds["vtec_volume"].values).all()
    assert list(ds["source"].values) == ["synthetic-gim", "synthetic-dense"]
    assert ds.attrs["kind"] == "demo" and json.loads(ds.attrs["bias"])["synthetic-gim"] == 0.0
    assert len(Catalogue().inputs(result.dataset_id)) == 2


def test_real_maps_with_model_filled_gaps(data_dir: Path) -> None:
    ds = IonexAdapter("igs").read([IGS])  # 00, 02 and 04 UT of 2024-05-10
    result = run(
        EVENT,
        [ds],
        kind="observed",
        grid=COARSE,
        drivers_fn=lambda times: drivers_from_daily(DAILY, times),
        catalogue=Catalogue(data_dir / "cat.sqlite"),
    )
    out = open_product(result.path)
    flag = out["flag"].values
    assert np.isfinite(out["vtec"].values[:5]).all()  # 00..04 UT observed or interpolated
    assert np.isnan(out["vtec"].values[5:]).all()
    assert (flag[5:] & FLAG_MODEL_FILLED).all() and not (flag[:5] & FLAG_MODEL_FILLED).any()
    assert (flag[1] & FLAG_TIME_INTERPOLATED).all()
    assert np.isfinite(out["vtec_volume"].values).all()
    sigma_r = product_settings("igs-gim").sigma_r
    assert out["product_vtec"].shape == (1, 24, COARSE.nlat, COARSE.nlon)
    assert (out["vtec_sigma"].values[0] >= sigma_r - 1e-4).all()
    assert result.entry.summary["model_filled_fraction"] == pytest.approx(19 / 24, abs=1e-3)
    assert Catalogue(data_dir / "cat.sqlite").inputs(result.dataset_id)[0]["file"] == IGS.name


def test_no_products_is_an_error(data_dir: Path) -> None:
    with pytest.raises(ProcessingError, match="no usable product"):
        run(
            EVENT,
            [],
            kind="observed",
            grid=COARSE,
            drivers_fn=lambda t: drivers_from_daily(DAILY, t),
        )


# -- command line ------------------------------------------------------------------------------------------------


def test_cli_synthetic_and_datasets(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(
            ["synthetic", "--size", "24", "--out", str(data_dir / "s" / "cube"), "--format", "raw"]
        )
        == 0
    )
    assert (data_dir / "s" / "cube.raw").stat().st_size == 24**3
    assert main(["datasets"]) == 0
    assert "no processed datasets" in capsys.readouterr().out
    assert main(["demo", "--event", "test-storm", "--grid", "5x10"]) == 0
    assert "test-storm__demo__5x10" in capsys.readouterr().out
    assert main(["datasets", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [e["id"] for e in listed] == ["test-storm__demo__5x10"]
    assert main(["datasets", "--remove", "test-storm__demo__5x10"]) == 0
    assert not (data_dir / "products" / "test-storm__demo__5x10.zarr").exists()
    assert main(["demo", "--event", "nope"]) == 2


def test_cli_device(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["device", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["device"]["device"] in ("cpu", "cuda", "metal")
    assert set(info["grids"]) == {"2.5x5", "1x1"}


def test_default_sources_in_a_fresh_interpreter() -> None:
    """Regression: the adapters must be registered before the catalogue's sources are filtered."""
    import subprocess
    import sys

    src = Path(__file__).resolve().parents[1] / "src"
    events = Path(__file__).resolve().parents[2] / "data" / "events.yaml"
    code = (
        "from pathlib import Path;"
        "from ionolander.events import load_catalogue;"
        "from ionolander.processing.pipeline import default_sources;"
        f"print(','.join(default_sources(load_catalogue(Path({str(events)!r}))['storm-2015-03'])))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        env={"PYTHONPATH": str(src), "PATH": ""},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "igs-gim" in out.strip().split(",")
