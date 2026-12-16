"""MIT Haystack MAPGPS VTEC maps via the Madrigal database (issue D6).

Product: global VTEC maps in 1 x 1 degree bins every 5 minutes with an error estimate per bin, instrument
code 8000 on <http://cedar.openmadrigal.org>. Bins without observations are NOT filled by a model; they stay
empty (NaN) all the way into the unified dataset.

Madrigal asks every user to identify themselves (name, e-mail, affiliation) for its access log. Set
``MADRIGAL_USER_FULLNAME``, ``MADRIGAL_USER_EMAIL`` and ``MADRIGAL_USER_AFFILIATION``. The remote API is the
``madrigalWeb`` package (optional dependency; ``pip install madrigalWeb``).

If Madrigal cannot be reached or access is refused, raise-and-document: :class:`AccessBlockedError` is
reported per day by the CLI and the documented fallback is to use the DLR IMPC maps (issue D7) as the second
product; nothing else in the pipeline depends on this adapter being available.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, TypeVar

import numpy as np
import xarray as xr

from ionolander.ingest.adapter import (
    SIGMA_VAR,
    VTEC_UNITS,
    VTEC_VAR,
    SourceAdapter,
    manifest_entries,
)
from ionolander.ingest.archive import ManifestEntry, RawArchive
from ionolander.ingest.dataset import register_adapter
from ionolander.ingest.registry import DownloadError, NotAvailableError, register_source

log = logging.getLogger("ionolander.ingest.madrigal")

SOURCE = "madrigal-mapgps"
PRODUCT = "vtec-1deg"
MADRIGAL_URL = "http://cedar.openmadrigal.org"
INSTRUMENT_CODE = (
    8000  # World-wide GNSS receiver network (MIT Haystack); pysatMadrigal uses 8000 too
)

ACCESS_NOTES = (
    "Public Madrigal access (cedar.openmadrigal.org); user name/e-mail/affiliation must be supplied and are "
    "logged by Madrigal; publication delay is not stated by the provider (see retrieval_lag_hours in the "
    "manifest for the observed age at download); acknowledgement text required in publications."
)

T = TypeVar("T")


class AccessBlockedError(DownloadError):
    """Madrigal could not be reached or refused access; fall back to IMPC (D7) as the second product."""


@dataclass(frozen=True)
class UserIdentity:
    fullname: str
    email: str = field(repr=False)
    affiliation: str

    @classmethod
    def from_env(cls) -> UserIdentity:
        values = {
            "MADRIGAL_USER_FULLNAME": os.environ.get("MADRIGAL_USER_FULLNAME", "").strip(),
            "MADRIGAL_USER_EMAIL": os.environ.get("MADRIGAL_USER_EMAIL", "").strip(),
            "MADRIGAL_USER_AFFILIATION": os.environ.get("MADRIGAL_USER_AFFILIATION", "").strip(),
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise AccessBlockedError(
                f"Madrigal requires user identification; set {', '.join(missing)} in the environment"
            )
        return cls(
            values["MADRIGAL_USER_FULLNAME"],
            values["MADRIGAL_USER_EMAIL"],
            values["MADRIGAL_USER_AFFILIATION"],
        )


@dataclass(frozen=True)
class RemoteFile:
    name: str  # absolute remote file name as returned by Madrigal
    status: str = "unknown"  # 'preliminary' / 'final' / ...
    kindat: int | None = None
    experiment_id: int | None = None

    @property
    def basename(self) -> str:
        return self.name.replace("\\", "/").rsplit("/", 1)[-1]


class MadrigalClient(Protocol):
    def list_vtec_files(self, day: date) -> list[RemoteFile]: ...

    def download(self, remote: RemoteFile, destination: Path, identity: UserIdentity) -> None: ...


def experiment_starts_on(experiment: Any, day: date) -> bool:
    """True if a Madrigal experiment starts on ``day`` (experiments without dates are kept)."""
    try:
        start = date(
            int(experiment.startyear), int(experiment.startmonth), int(experiment.startday)
        )
    except (AttributeError, TypeError, ValueError):
        return True
    return start == day


def file_matches_day(remote: RemoteFile, day: date) -> bool:
    """MAPGPS file names carry the date: ``gpsYYMMDDg.NNN``."""
    return remote.basename.lower().startswith(f"gps{day:%y%m%d}")


def is_vtec_map(remote: RemoteFile) -> bool:
    """The gridded VTEC files are the ``gps*`` files; ``los*`` files are the (much larger) slant data."""
    return remote.basename.lower().startswith("gps")


class MadrigalWebClient:
    """Thin wrapper over the ``madrigalWeb`` package (signatures checked against madrigalWeb 3.3.8)."""

    def __init__(self, url: str = MADRIGAL_URL) -> None:
        self.url = url
        self._data: Any = None

    def _connect(self) -> Any:
        if self._data is None:
            try:
                from madrigalWeb.madrigalWeb import MadrigalData
            except ImportError as exc:
                raise DownloadError("install the Madrigal client: pip install madrigalWeb") from exc
            self._data = MadrigalData(self.url)
        return self._data

    def list_vtec_files(self, day: date) -> list[RemoteFile]:
        data = self._connect()
        experiments = data.getExperiments(
            INSTRUMENT_CODE,
            day.year,
            day.month,
            day.day,
            0,
            0,
            0,
            day.year,
            day.month,
            day.day,
            23,
            59,
            59,
        )
        files: list[RemoteFile] = []
        for experiment in experiments:
            # getExperiments returns every experiment that *overlaps* the day, so the previous
            # day's experiment (which can end after 00:00 UT) is listed too (issue #25)
            if not experiment_starts_on(experiment, day):
                continue
            for item in data.getExperimentFiles(experiment.id):
                if str(item.category) != "1":  # default files only (no variants/history)
                    continue
                remote = RemoteFile(
                    item.name, str(item.status), _to_int(item.kindat), experiment.id
                )
                if is_vtec_map(remote):
                    files.append(remote)
        return files

    def download(self, remote: RemoteFile, destination: Path, identity: UserIdentity) -> None:
        self._connect().downloadFile(
            remote.name,
            str(destination),
            identity.fullname,
            identity.email,
            identity.affiliation,
            format="hdf5",
        )


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class MadrigalDownloader:
    """Downloads the MAPGPS VTEC map file(s) of one day into the raw archive (idempotent)."""

    def __init__(
        self,
        client: MadrigalClient | None = None,
        identity: UserIdentity | None = None,
        *,
        max_attempts: int = 3,
        backoff_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._identity = identity
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._now = now

    def download(
        self, day: date, archive: RawArchive, *, product: str | None = None
    ) -> list[ManifestEntry]:
        product = product or PRODUCT
        if product != PRODUCT:
            raise ValueError(f"unknown product {product!r}; only {PRODUCT!r} is available")

        archived = [
            e
            for e in archive.entries()
            if (e.source, e.product, e.date) == (SOURCE, product, day.isoformat())
            and archive.find(SOURCE, product, day, e.filename)
        ]
        if archived:  # offline: nothing to do
            return archived

        identity = self._identity or UserIdentity.from_env()
        client = self._client or MadrigalWebClient()
        remotes = self._call(client.list_vtec_files, day)
        if not remotes:
            raise NotAvailableError(f"no MAPGPS VTEC file listed on Madrigal for {day}")
        remote = max(
            remotes, key=lambda r: (file_matches_day(r, day), r.status == "final", r.basename)
        )
        if not file_matches_day(remote, day):
            log.warning("no MAPGPS file named for %s; using %s", day, remote.basename)

        filename = (
            remote.basename if remote.basename.endswith(".hdf5") else f"{remote.basename}.hdf5"
        )
        tmp_dir = archive.root / ".downloads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / f"{filename}.part"
        try:
            self._call(client.download, remote, tmp, identity)
            _require_hdf5(tmp)
            retrieved = self._now()
            lag = retrieved - datetime.combine(day + timedelta(days=1), datetime.min.time(), UTC)
            entry, _ = archive.store(
                source=SOURCE,
                product=product,
                day=day,
                filename=filename,
                data=tmp,
                url=f"{MADRIGAL_URL} (file {remote.name})",
                retrieved_at=retrieved,
                extra={
                    "remote_name": remote.name,
                    "status": remote.status,
                    "kindat": remote.kindat,
                    "experiment_id": remote.experiment_id,
                    "retrieval_lag_hours": round(lag.total_seconds() / 3600, 1),
                    "access_notes": ACCESS_NOTES,
                },
                move=True,
            )
            return [entry]
        finally:
            tmp.unlink(missing_ok=True)

    def _call(self, func: Callable[..., T], *args: Any) -> T:
        for attempt in range(1, self.max_attempts + 1):
            try:
                return func(*args)
            except DownloadError:
                raise
            except (OSError, ValueError, TimeoutError, EOFError) as exc:
                if attempt >= self.max_attempts:
                    raise AccessBlockedError(
                        f"Madrigal request failed after {attempt} attempts ({type(exc).__name__}: {exc}); "
                        "use IMPC (issue D7) as the second product if access stays blocked"
                    ) from exc
                delay = self.backoff_seconds * 2 ** (attempt - 1)
                log.warning("Madrigal error (%s); retrying in %.1fs", type(exc).__name__, delay)
                self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover


def _require_hdf5(path: Path) -> None:
    import h5py

    if not path.is_file() or not h5py.is_hdf5(path):
        raise DownloadError(
            f"{path.name}: download is not a valid HDF5 file (Madrigal returned an error page?)"
        )


# -- reading ---------------------------------------------------------------------------------------

# Layout assumed from the Madrigal HDF5 format (verify against a real file, see docs/ingestion.md):
#   /Data/Array Layout/timestamps       unix seconds, shape (nt,)
#   /Data/Array Layout/gdlat            degrees north, shape (nlat,)
#   /Data/Array Layout/glon             degrees east, shape (nlon,)
#   /Data/Array Layout/2D Parameters/tec    TECU; /dtec  TECU error estimate; 3D, axes in any order
LAYOUT = "Data/Array Layout"


class MapGpsAdapter(SourceAdapter):
    """Reads MAPGPS HDF5 files into the unified dataset (dims time, lat, lon; ``vtec``, ``vtec_sigma``)."""

    name = SOURCE
    title = "MIT Haystack MAPGPS vertical TEC maps (1 x 1 degree, 5 min)"
    products = (PRODUCT,)
    cadence_minutes = 5.0
    licence = "Madrigal open access; acknowledgement required (see docs/data-sources.md)"
    attribution = (
        "GPS TEC data products and access through the Madrigal distributed data system are "
        "provided to the community by the Massachusetts Institute of Technology"
    )

    def downloader(self) -> MadrigalDownloader:
        return MadrigalDownloader()

    def read(self, paths: list[Path], *, archive: RawArchive | None = None) -> xr.Dataset:
        if not paths:
            raise ValueError("no files given")
        datasets = [_read_one(Path(p)) for p in paths]
        merged = xr.concat(datasets, dim="time") if len(datasets) > 1 else datasets[0]
        merged = merged.sortby("time")
        _, unique = np.unique(merged["time"].values, return_index=True)
        merged = merged.isel(time=np.sort(unique))

        entries = manifest_entries(archive, paths)
        statuses = sorted({str(e.extra.get("status")) for e in entries if e.extra.get("status")})
        provenance = self.provenance(
            sorted((Path(p) for p in paths), key=lambda p: p.name),
            product=PRODUCT,
            archive=archive,
            quality_flag=_quality_flag(statuses),
            version=",".join(statuses) or None,
            access_notes=ACCESS_NOTES,
        )
        merged.attrs.update(provenance.to_attrs())
        merged.attrs.update(
            title=self.title,
            Conventions="CF-1.8",
            comment="Bins without observations are NaN; no model fill.",
        )
        return merged


def _quality_flag(statuses: list[str]) -> str:
    """Madrigal file status -> quality flag (the least final status wins)."""
    lowered = {s.lower() for s in statuses}
    if not lowered:
        return "unknown"
    if any(s.startswith("prelim") for s in lowered):
        return "preliminary"
    if lowered == {"final"}:
        return "final"
    return "unknown"


def _read_one(path: Path) -> xr.Dataset:
    import h5py

    with h5py.File(path, "r") as handle:
        layout = handle[LAYOUT]
        times = np.asarray(layout["timestamps"][...], dtype="float64")
        lat = np.asarray(layout["gdlat"][...], dtype="float64")
        lon = np.asarray(layout["glon"][...], dtype="float64")
        params = layout["2D Parameters"]
        tec = _orient(np.asarray(params["tec"][...], dtype="float64"), times, lat, lon, path)
        dtec = _orient(np.asarray(params["dtec"][...], dtype="float64"), times, lat, lon, path)

    lon = ((lon + 180.0) % 360.0) - 180.0
    ds = xr.Dataset(
        {
            VTEC_VAR: (
                ("time", "lat", "lon"),
                tec,
                {"units": VTEC_UNITS, "long_name": "vertical total electron content"},
            ),
            SIGMA_VAR: (
                ("time", "lat", "lon"),
                dtec,
                {"units": VTEC_UNITS, "long_name": "vertical TEC error estimate (1 sigma)"},
            ),
        },
        coords={
            "time": ("time", times.astype("datetime64[s]").astype("datetime64[ns]")),
            "lat": ("lat", lat, {"units": "degrees_north", "standard_name": "latitude"}),
            "lon": ("lon", lon, {"units": "degrees_east", "standard_name": "longitude"}),
        },
    )
    return ds.sortby("lat").sortby("lon")


def _orient(
    array: np.ndarray, times: np.ndarray, lat: np.ndarray, lon: np.ndarray, path: Path
) -> np.ndarray:
    """Return ``array`` with axes (time, lat, lon), detecting the stored axis order from the lengths."""
    if array.ndim != 3:
        raise ValueError(f"{path.name}: expected a 3D array, got shape {array.shape}")
    sizes = {"time": len(times), "lat": len(lat), "lon": len(lon)}
    if len(set(sizes.values())) != 3:
        raise ValueError(f"{path.name}: cannot infer axis order from equal axis lengths {sizes}")
    order = []
    for length in array.shape:
        matches = [name for name, size in sizes.items() if size == length]
        if len(matches) != 1:
            raise ValueError(f"{path.name}: array shape {array.shape} does not match axes {sizes}")
        order.append(matches[0])
    if sorted(order) != ["lat", "lon", "time"]:
        raise ValueError(f"{path.name}: array shape {array.shape} does not match axes {sizes}")
    return np.transpose(array, [order.index(name) for name in ("time", "lat", "lon")])


register_source(SOURCE, MadrigalDownloader)
register_adapter(SOURCE, MapGpsAdapter)
