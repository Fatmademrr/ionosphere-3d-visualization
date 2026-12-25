from datetime import UTC, date, datetime
from pathlib import Path

import h5py
import numpy as np
import pytest

from ionolander.ingest.adapter import REQUIRED_ATTRS, SIGMA_VAR, VTEC_UNITS, VTEC_VAR
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.madrigal import (
    AccessBlockedError,
    MadrigalDownloader,
    MapGpsAdapter,
    RemoteFile,
    UserIdentity,
    is_vtec_map,
)
from ionolander.ingest.registry import DownloadError, NotAvailableError, get_downloader

DAY = date(2015, 3, 17)
IDENTITY = UserIdentity("Test User", "test@example.org", "Test University")
LAT = np.array([90.0, 0.0, -90.0])  # stored north to south on purpose
LON = np.array([0.0, 90.0, 180.0, 270.0])  # stored 0..360 on purpose


def make_tec(times):
    """tec[t, lat, lon] = 100 t + lat_index * 10 + lon_index (distinct per cell)."""
    t = np.arange(len(times))[:, None, None]
    i = np.arange(len(LAT))[None, :, None]
    j = np.arange(len(LON))[None, None, :]
    return 100.0 * t + 10.0 * i + j


def write_mapgps(path: Path, t0=1426550400, nt=2, axes="tlo", nan_cells=()):
    """Synthetic file following the assumed Madrigal layout (not real MAPGPS data)."""
    times = t0 + 300.0 * np.arange(nt)
    tec = make_tec(times)
    for cell in nan_cells:
        tec[cell] = np.nan
    dtec = np.where(np.isnan(tec), np.nan, 1.5)
    transposes = {"tlo": (0, 1, 2), "tol": (0, 2, 1)}  # stored (time, lat, lon) or (time, lon, lat)
    with h5py.File(path, "w") as handle:
        layout = handle.create_group("Data/Array Layout")
        layout["timestamps"] = times
        layout["gdlat"] = LAT
        layout["glon"] = LON
        params = layout.create_group("2D Parameters")
        params["tec"] = np.transpose(tec, transposes[axes])
        params["dtec"] = np.transpose(dtec, transposes[axes])
    return path


# -- reader --------------------------------------------------------------------------------------


@pytest.mark.parametrize("axes", ["tlo", "tol"])
def test_read_normalizes_axes_and_coordinates(tmp_path, axes):
    path = write_mapgps(tmp_path / "gps150317g.002.hdf5", axes=axes)
    ds = MapGpsAdapter().read([path])
    assert ds[VTEC_VAR].dims == ("time", "lat", "lon")
    assert list(ds.lat.values) == [-90.0, 0.0, 90.0]
    assert list(ds.lon.values) == [-180.0, -90.0, 0.0, 90.0]
    # value for lat=90 (stored index 0), lon=270 (-> -90, stored index 3) at time 1
    assert ds[VTEC_VAR].sel(lat=90.0, lon=-90.0).values[1] == 100.0 + 0 + 3
    # lat=-90 (stored index 2), lon=180 (-> -180, stored index 2) at time 0
    assert ds[VTEC_VAR].sel(lat=-90.0, lon=-180.0).values[0] == 20 + 2
    assert str(ds.time.dtype) == "datetime64[ns]"
    assert ds.time.values[1] - ds.time.values[0] == np.timedelta64(300, "s")


def test_cells_without_observations_stay_nan(tmp_path):
    path = write_mapgps(tmp_path / "gps.hdf5", nan_cells=[(0, 1, 1), (1, 2, 3)])
    ds = MapGpsAdapter().read([path])
    assert int(ds[VTEC_VAR].isnull().sum()) == 2
    assert int(ds[SIGMA_VAR].isnull().sum()) == 2
    assert np.isnan(ds[VTEC_VAR].sel(lat=0.0, lon=90.0).values[0])
    assert ds[VTEC_VAR].notnull().sum() == ds[SIGMA_VAR].notnull().sum()


def test_units_attributes_and_provenance(tmp_path):
    archive = RawArchive(tmp_path / "raw")
    path = write_mapgps(tmp_path / "gps150317g.002.hdf5")
    entry, _ = archive.store(
        source="madrigal-mapgps",
        product="vtec-1deg",
        day=DAY,
        filename=path.name,
        data=path,
        extra={"status": "final"},
        retrieved_at=datetime(2026, 11, 29, tzinfo=UTC),
    )
    ds = MapGpsAdapter().read([archive.root / entry.path], archive=archive)
    assert ds[VTEC_VAR].attrs["units"] == VTEC_UNITS == "TECU"
    for key in REQUIRED_ATTRS:
        assert key in ds.attrs, key
    assert ds.attrs["source"] == "madrigal-mapgps"
    assert ds.attrs["retrieved_at"] == "2026-11-29T00:00:00+00:00"
    assert ds.attrs["version"] == "final"
    assert "user name" in ds.attrs["access_notes"]
    assert ds.attrs["source_files"] == path.name


def test_several_files_are_merged_in_time_order_without_duplicates(tmp_path):
    a = write_mapgps(tmp_path / "a.hdf5", t0=1426550400, nt=2)
    b = write_mapgps(tmp_path / "b.hdf5", t0=1426550400 + 300, nt=2)  # overlaps one epoch
    ds = MapGpsAdapter().read([b, a])
    assert ds.sizes["time"] == 3
    assert (np.diff(ds.time.values) > np.timedelta64(0, "s")).all()


def test_ambiguous_axis_lengths_are_rejected(tmp_path):
    path = tmp_path / "bad.hdf5"
    with h5py.File(path, "w") as handle:
        layout = handle.create_group("Data/Array Layout")
        layout["timestamps"] = np.arange(3.0)
        layout["gdlat"] = np.arange(3.0)
        layout["glon"] = np.arange(4.0)
        params = layout.create_group("2D Parameters")
        params["tec"] = np.zeros((3, 3, 4))
        params["dtec"] = np.zeros((3, 3, 4))
    with pytest.raises(ValueError, match="equal axis lengths"):
        MapGpsAdapter().read([path])


# -- downloader ----------------------------------------------------------------------------------


class FakeClient:
    def __init__(self, files, fail_times=0, payload=None):
        self.files = files
        self.fail_times = fail_times
        self.payload = payload
        self.list_calls = 0
        self.download_calls = []

    def list_vtec_files(self, day):
        self.list_calls += 1
        return self.files

    def download(self, remote, destination, identity):
        self.download_calls.append(remote.name)
        if self.fail_times:
            self.fail_times -= 1
            raise OSError("connection reset")
        if self.payload is not None:
            destination.write_bytes(self.payload)
        else:
            write_mapgps(destination)


def downloader(client, **kw):
    return MadrigalDownloader(
        client,
        IDENTITY,
        sleep=lambda _s: None,
        now=lambda: datetime(2015, 3, 19, 12, tzinfo=UTC),
        **kw,
    )


REMOTES = [
    RemoteFile("/opt/exp/2015/gps/17mar15/gps150317g.001", "preliminary", 3500, 7),
    RemoteFile("/opt/exp/2015/gps/17mar15/gps150317g.002", "final", 3500, 7),
]


def test_prefers_final_file_and_records_provenance(tmp_path):
    archive = RawArchive(tmp_path)
    (entry,) = downloader(FakeClient(REMOTES)).download(DAY, archive)
    assert entry.filename == "gps150317g.002.hdf5"
    assert entry.path == "madrigal-mapgps/vtec-1deg/2015/076/gps150317g.002.hdf5"
    assert entry.extra["status"] == "final"
    assert entry.extra["experiment_id"] == 7
    assert entry.extra["retrieval_lag_hours"] == 36.0  # 12:00 on the 19th vs end of the 17th
    assert "user name" in entry.extra["access_notes"]
    ds = MapGpsAdapter().read([archive.root / entry.path], archive=archive)
    assert ds.attrs["version"] == "final"


def test_second_run_does_not_contact_madrigal(tmp_path):
    archive = RawArchive(tmp_path)
    first = FakeClient(REMOTES)
    downloader(first).download(DAY, archive)
    second = FakeClient(REMOTES)
    (entry,) = downloader(second).download(DAY, archive)
    assert second.list_calls == 0 and second.download_calls == []
    assert len(archive.entries()) == 1 and entry.filename.endswith(".hdf5")


def test_no_listed_file_means_not_available(tmp_path):
    with pytest.raises(NotAvailableError):
        downloader(FakeClient([])).download(DAY, RawArchive(tmp_path))


def test_transient_errors_are_retried(tmp_path):
    client = FakeClient(REMOTES, fail_times=2)
    (entry,) = downloader(client).download(DAY, RawArchive(tmp_path))
    assert len(client.download_calls) == 3 and entry.sha256


def test_blocked_access_points_to_the_impc_fallback(tmp_path):
    client = FakeClient(REMOTES, fail_times=99)
    with pytest.raises(AccessBlockedError, match="IMPC"):
        downloader(client).download(DAY, RawArchive(tmp_path))
    assert len(client.download_calls) == 3
    assert RawArchive(tmp_path).entries() == []


def test_non_hdf5_download_is_rejected(tmp_path):
    archive = RawArchive(tmp_path)
    with pytest.raises(DownloadError, match="HDF5"):
        downloader(FakeClient(REMOTES, payload=b"<html>error</html>")).download(DAY, archive)
    assert archive.entries() == []
    assert not list((tmp_path / ".downloads").iterdir())


def test_identity_is_required(tmp_path, monkeypatch):
    for name in ("FULLNAME", "EMAIL", "AFFILIATION"):
        monkeypatch.delenv(f"MADRIGAL_USER_{name}", raising=False)
    with pytest.raises(AccessBlockedError, match="MADRIGAL_USER_EMAIL"):
        MadrigalDownloader(FakeClient(REMOTES)).download(DAY, RawArchive(tmp_path))


def test_identity_from_environment_hides_email_in_repr(monkeypatch):
    monkeypatch.setenv("MADRIGAL_USER_FULLNAME", "Test User")
    monkeypatch.setenv("MADRIGAL_USER_EMAIL", "test@example.org")
    monkeypatch.setenv("MADRIGAL_USER_AFFILIATION", "Uni")
    identity = UserIdentity.from_env()
    assert identity.email == "test@example.org"
    assert "test@example.org" not in repr(identity)


def test_unknown_product_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        downloader(FakeClient(REMOTES)).download(DAY, RawArchive(tmp_path), product="los")


def test_only_gridded_gps_files_are_vtec_maps():
    assert is_vtec_map(RemoteFile("/x/gps150317g.002"))
    assert not is_vtec_map(RemoteFile("/x/los_20150317.001"))


def test_source_is_registered_for_the_cli():
    assert isinstance(get_downloader("madrigal-mapgps"), MadrigalDownloader)


# -- issue #25: day queries overlap ------------------------------------------------------------


class Experiment:
    def __init__(self, exp_id, start):
        self.id = exp_id
        self.startyear, self.startmonth, self.startday = start.year, start.month, start.day


class Item:
    def __init__(self, name, status="final", category="1", kindat=3500):
        self.name, self.status, self.category, self.kindat = name, status, category, kindat


class FakeMadrigalData:
    """getExperiments returns every experiment overlapping the day, like the real server."""

    def getExperiments(self, *args):  # noqa: N802 - Madrigal API name
        return [Experiment(6, date(2015, 3, 16)), Experiment(7, date(2015, 3, 17))]

    def getExperimentFiles(self, exp_id):  # noqa: N802 - Madrigal API name
        day = {6: "16mar15/gps150316g", 7: "17mar15/gps150317g"}[exp_id]
        return [
            Item(f"/opt/exp/2015/gps/{day}.002"),
            Item(f"/opt/exp/2015/gps/{day}.001", category="2"),
        ]


def test_listing_keeps_only_experiments_that_start_on_the_day():
    from ionolander.ingest.madrigal import MadrigalWebClient

    client = MadrigalWebClient()
    client._data = FakeMadrigalData()
    files = client.list_vtec_files(DAY)
    assert [f.basename for f in files] == ["gps150317g.002"]
    assert files[0].experiment_id == 7


def test_experiments_without_dates_are_kept():
    from ionolander.ingest.madrigal import experiment_starts_on

    assert experiment_starts_on(object(), DAY)
    assert not experiment_starts_on(Experiment(1, date(2015, 3, 16)), DAY)


def test_downloader_prefers_the_file_named_for_the_day(tmp_path):
    remotes = [
        RemoteFile("/opt/exp/2015/gps/16mar15/gps150316g.003", "final", 3500, 6),
        RemoteFile("/opt/exp/2015/gps/17mar15/gps150317g.001", "preliminary", 3500, 7),
    ]
    (entry,) = downloader(FakeClient(remotes)).download(DAY, RawArchive(tmp_path))
    assert entry.filename == "gps150317g.001.hdf5"


def test_madrigal_adapter_passes_the_contract(tmp_path):
    from ionolander.ingest.adapter import check_adapter_contract

    archive = RawArchive(tmp_path)
    (entry,) = downloader(FakeClient(REMOTES)).download(DAY, archive)
    ds = check_adapter_contract(MapGpsAdapter(), [archive.root / entry.path], archive)
    assert ds.attrs["quality_flag"] == "final"
