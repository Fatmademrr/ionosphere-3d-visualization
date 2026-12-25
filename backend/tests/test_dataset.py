import json
from datetime import UTC, date, datetime

import numpy as np
import pytest
import xarray as xr

import ionolander.ingest.madrigal  # noqa: F401  (registers the MAPGPS adapter)
from ionolander.cli import main
from ionolander.ingest import dataset
from ionolander.ingest.adapter import REQUIRED_ATTRS, SIGMA_VAR, VTEC_VAR
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.dataset import (
    SchemaError,
    build_event_dataset,
    make_report,
    read_unified,
    validate,
    write_unified,
)
from tests.test_madrigal import write_mapgps  # synthetic MAPGPS-layout file


def good(nt=4, nlat=5, nlon=8) -> xr.Dataset:
    t = np.datetime64("2015-03-17T00:00") + np.arange(nt) * np.timedelta64(5, "m")
    rng = np.random.default_rng(0)
    vtec = rng.uniform(5, 60, (nt, nlat, nlon))
    return xr.Dataset(
        {
            VTEC_VAR: (
                ("time", "lat", "lon"),
                vtec,
                {"units": "TECU", "long_name": "vertical TEC"},
            ),
            SIGMA_VAR: (
                ("time", "lat", "lon"),
                np.full_like(vtec, 2.0),
                {"units": "TECU", "long_name": "sigma"},
            ),
        },
        coords={
            "time": t.astype("datetime64[ns]"),
            "lat": ("lat", np.linspace(-90, 90, nlat), {"units": "degrees_north"}),
            "lon": ("lon", -180 + 45.0 * np.arange(nlon), {"units": "degrees_east"}),
        },
        attrs={
            "title": "t",
            "source": "dummy",
            "product": "final",
            "retrieved_at": "2026-11-29T00:00:00+00:00",
            "source_files": "a.gz,b.gz",
            "source_sha256": ",".join(["0" * 64, "f" * 64]),
            "quality_flag": "final",
            "Conventions": "CF-1.8",
            "version": "final",
        },
    )


def test_valid_dataset_has_no_problems():
    assert validate(good()) == []


@pytest.mark.parametrize(
    ("mutate", "fragment"),
    [
        (lambda d: d.rename({VTEC_VAR: "tec"}), "missing required variable"),
        (lambda d: d.transpose("lat", "lon", "time"), "dims must be"),
        (lambda d: d.isel(time=[1, 0, 2, 3]), "strictly increasing"),
        (lambda d: d.assign_coords(lon=d.lon + 360), "lon must lie"),
        (lambda d: d.assign_coords(lat=d.lat[::-1]), "lat must be strictly increasing"),
        (lambda d: d.assign(vtec=d.vtec * 100), "outside plausible range"),
        (lambda d: d.assign(vtec_sigma=-d.vtec_sigma), "vtec_sigma outside"),
        (lambda d: d.assign(vtec=d.vtec.where(False)), "no valid"),
        (lambda d: d.assign(vtec=d.vtec.where(d.vtec < 0, np.inf)), "infinite"),
        (lambda d: d.assign(extra=d.vtec), "unexpected variables"),
    ],
)
def test_each_violation_is_reported(mutate, fragment):
    problems = validate(mutate(good()))
    assert any(fragment in p for p in problems), problems


def test_missing_attributes_and_units_are_reported_together():
    ds = good()
    for key in ("source", "retrieved_at"):
        del ds.attrs[key]
    ds.attrs["Conventions"] = "none"
    ds[VTEC_VAR].attrs["units"] = "m"
    ds["lat"].attrs.clear()
    problems = validate(ds)
    assert len(problems) >= 5
    with pytest.raises(SchemaError) as err:
        dataset.validate_or_raise(ds)
    assert "'source'" in str(err.value) and err.value.problems == problems


def test_required_attrs_constant_is_checked():
    for key in REQUIRED_ATTRS:
        ds = good()
        del ds.attrs[key]
        assert any(key in p for p in validate(ds))


def test_nan_cells_are_valid_missing_data():
    ds = good()
    ds[VTEC_VAR][0, :, :] = np.nan
    assert validate(ds) == []
    report = make_report(ds)
    assert report.n_empty_epochs == 1
    assert 0.2 < report.missing_fraction < 0.3  # 1 of 4 epochs


@pytest.mark.parametrize("fmt", ["netcdf", "zarr"])
def test_write_and_read_round_trip(tmp_path, fmt):
    ds = good()
    written = write_unified(ds, tmp_path, event_id="storm-2015-03", fmt=fmt)
    suffix = ".zarr" if fmt == "zarr" else ".nc"
    assert written.path.name == "dummy__final__20150317T0000Z_20150317T0015Z" + suffix
    assert written.path.parent.name == "storm-2015-03"
    back = read_unified(written.path)
    np.testing.assert_allclose(back[VTEC_VAR].values, ds[VTEC_VAR].values, rtol=1e-6)
    assert back.attrs["source"] == "dummy"
    assert list(back.lat.values) == list(ds.lat.values)
    assert not [p for p in written.path.parent.iterdir() if p.name.startswith(".tmp")]


def test_invalid_dataset_is_rejected_without_writing(tmp_path):
    bad = good().assign(vtec=good().vtec * 100)
    with pytest.raises(SchemaError):
        write_unified(bad, tmp_path, event_id="x")
    assert not any(tmp_path.rglob("*.nc"))


def test_report_files_contain_expected_fields(tmp_path):
    written = write_unified(good(), tmp_path, event_id="ev")
    data = json.loads(written.report_json.read_text())
    assert data["n_epochs"] == 4 and data["median_cadence_minutes"] == 5.0
    assert data["n_gaps"] == 0 and data["source_files"] == ["a.gz", "b.gz"]
    assert data["sigma_available_fraction"] == 1.0 and data["event_id"] == "ev"
    text = written.report_markdown.read_text()
    assert "Ingestion report: dummy / final / ev" in text and "0 gap(s)" in text


def test_gaps_are_counted():
    ds = good(nt=5).isel(time=[0, 1, 2, 4])  # one missing 5-minute epoch
    ds = ds.assign_coords(time=ds.time)
    assert make_report(ds).n_gaps == 1


def test_build_event_dataset_from_archive_with_mapgps_adapter(tmp_path):
    archive = RawArchive(tmp_path / "raw")
    src = write_mapgps(tmp_path / "gps.hdf5")
    archive.store(
        source="madrigal-mapgps",
        product="vtec-1deg",
        day=date(2015, 3, 17),
        filename="gps150317g.002.hdf5",
        data=src,
        extra={"status": "final"},
        retrieved_at=datetime(2026, 11, 29, tzinfo=UTC),
    )
    written = build_event_dataset(
        archive,
        "madrigal-mapgps",
        [date(2015, 3, 17)],
        tmp_path / "processed",
        event_id="storm-2015-03",
    )
    ds = read_unified(written.path)
    assert ds.attrs["version"] == "final" and ds.attrs["source_files"] == "gps150317g.002.hdf5"
    assert written.report.n_epochs == 2
    with pytest.raises(FileNotFoundError):
        build_event_dataset(archive, "madrigal-mapgps", [date(2020, 1, 1)], tmp_path / "p")
    with pytest.raises(KeyError, match="no adapter"):
        build_event_dataset(archive, "unknown", [date(2015, 3, 17)], tmp_path / "p")


def test_adapter_instance_can_be_injected(tmp_path):
    archive = RawArchive(tmp_path / "raw")
    archive.store(source="s", product="p", day=date(2015, 3, 17), filename="f", data=b"x")

    class Dummy:
        name = "s"

        def read(self, paths):
            return good()

    written = build_event_dataset(
        archive, "s", [date(2015, 3, 17)], tmp_path / "out", adapter=Dummy()
    )
    assert written.path.exists()


def test_build_dataset_cli(tmp_path):
    archive = RawArchive(tmp_path / "raw")
    archive.store(
        source="madrigal-mapgps",
        product="vtec-1deg",
        day=date(2015, 3, 17),
        filename="g.hdf5",
        data=write_mapgps(tmp_path / "g.hdf5"),
    )
    args = [
        "build-dataset",
        "--source",
        "madrigal-mapgps",
        "--date",
        "2015-03-17",
        "--archive-root",
        str(tmp_path / "raw"),
        "--processed-root",
        str(tmp_path / "proc"),
    ]
    assert main(args) == 0
    assert list((tmp_path / "proc" / "adhoc").glob("*.nc"))
    missing = [*args]
    missing[missing.index("2015-03-17")] = "2020-01-01"
    assert main(missing) == 2
