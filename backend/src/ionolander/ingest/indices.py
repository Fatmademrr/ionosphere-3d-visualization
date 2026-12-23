"""Space-weather indices: Kp, ap and F10.7 from GFZ Potsdam, Dst from WDC Kyoto (issue #27).

Sources and formats (checked 2026-12):

- GFZ Potsdam JSON API, ``https://kp.gfz.de/app/json/?start=...&end=...&index=<Kp|ap|Fobs>``,
  CC BY 4.0. Kp and ap are 3-hourly (``status`` ``def`` = definitive, ``pre`` = preliminary,
  ``now`` = nowcast); ``Fobs`` is the observed daily F10.7 solar flux in sfu (from NRCan/DRAO).
- WDC for Geomagnetism, Kyoto: monthly Dst files in the WDC exchange format,
  ``https://wdc.kugi.kyoto-u.ac.jp/dst_<final|provisional|realtime>/<YYYYMM>/dst<YYMM>.for.request``.
  Non-commercial use only and not to be redistributed: never commit these files (the tests use
  synthetic files in the same format).

Raw responses are archived per month (``<source>/<index>/<year>/<doy of the 1st>/...``) so the
provenance of every value is kept. :func:`load_indices` combines everything on one hourly axis:
a 3-hourly value applies to the three hours of its interval, a daily value to the 24 hours of
its day, and an hourly Dst value to the hour that starts at its time stamp.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import requests
import xarray as xr

from ionolander.ingest.archive import ManifestEntry, RawArchive
from ionolander.ingest.registry import DownloadError, NotAvailableError

log = logging.getLogger("ionolander.ingest.indices")

GFZ_URL = "https://kp.gfz.de/app/json/"
KYOTO_URL = "https://wdc.kugi.kyoto-u.ac.jp"
GFZ_SOURCE = "gfz-kp"
KYOTO_SOURCE = "kyoto-dst"
GFZ_INDICES = {"kp": "Kp", "ap": "ap", "f107": "Fobs"}
DST_STATUSES = ("final", "provisional", "realtime")
USER_AGENT = "ionolander (space-weather index reader)"

GFZ_LICENCE = "CC BY 4.0; cite Matzka et al. (2021), doi:10.5880/Kp.0001"
KYOTO_LICENCE = (
    "WDC for Geomagnetism, Kyoto (doi:10.17593/14515-74000): non-commercial use, no redistribution"
)

VARIABLES = {
    "kp": {"long_name": "Kp index (3-hourly)", "units": "1", "source": "GFZ Potsdam"},
    "ap": {"long_name": "ap index (3-hourly)", "units": "nT", "source": "GFZ Potsdam"},
    "f107": {
        "long_name": "observed F10.7 solar radio flux (daily)",
        "units": "sfu",
        "source": "GFZ Potsdam (NRCan/DRAO)",
    },
    "dst": {
        "long_name": "Dst index (hourly)",
        "units": "nT",
        "source": "WDC for Geomagnetism, Kyoto",
    },
}


class IndexFormatError(ValueError):
    """A file does not have the expected index format."""


# -- parsers -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Series:
    """Index values with the start time of each value's interval (UTC, naive datetime64[s])."""

    name: str
    times: np.ndarray
    values: np.ndarray
    status: np.ndarray  # per value: def / pre / now / final / provisional / realtime / ...
    cadence_hours: float


def parse_gfz_json(text: str, key: str) -> Series:
    """Parse a GFZ JSON response for index ``key`` (``kp``, ``ap`` or ``f107``)."""
    field = GFZ_INDICES[key]
    try:
        payload = json.loads(text)
        times = np.array([t.rstrip("Z") for t in payload["datetime"]], dtype="datetime64[s]")
        values = np.array([np.nan if v is None else float(v) for v in payload[field]])
    except (ValueError, KeyError, TypeError) as exc:
        raise IndexFormatError(f"not a GFZ {field} JSON response: {exc}") from exc
    if values.size != times.size:
        raise IndexFormatError("GFZ response has different numbers of times and values")
    values[values < 0] = np.nan  # GFZ marks missing values with -1
    status = np.array(payload.get("status", ["def"] * times.size), dtype=object)
    cadence = 24.0 if key == "f107" else 3.0
    return Series(key, times, values, status, cadence)


def parse_wdc_dst(text: str, status: str = "unknown") -> Series:
    """Parse Dst in the WDC exchange format (one 120-column line per day, 24 hourly values).

    Columns: 1-3 ``DST``, 4-5 year, 6-7 month, 8 ``*``, 9-10 day, 15-16 century, 17-20 base
    value (hundreds of nT), 21-116 the 24 hourly values (I4), 117-120 the daily mean. Values of
    9999 are missing. Value ``i`` covers the hour from ``i``:00 to ``i+1``:00 UT.
    """
    times, values = [], []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip("\r\n")
        if not line.strip() or line.startswith(
            "["
        ):  # blank or a trailer such as "[Created at ...]"
            continue
        if not line.startswith("DST") or len(line) < 116:
            raise IndexFormatError(f"line {number} is not a WDC Dst record: {line[:40]!r}")
        try:
            century = int(line[14:16]) if line[14:16].strip() else 19
            year = century * 100 + int(line[3:5])
            month, day = int(line[5:7]), int(line[8:10])
            base = int(line[16:20]) if line[16:20].strip() else 0
            hourly = [int(line[20 + 4 * k : 24 + 4 * k]) for k in range(24)]
        except ValueError as exc:
            raise IndexFormatError(f"line {number}: {exc}") from exc
        start = np.datetime64(f"{year:04d}-{month:02d}-{day:02d}T00:00:00")
        for hour, value in enumerate(hourly):
            times.append(start + np.timedelta64(hour, "h"))
            values.append(np.nan if value == 9999 else float(base * 100 + value))
    if not times:
        raise IndexFormatError("no Dst records")
    order = np.argsort(np.array(times, dtype="datetime64[s]"))
    t = np.array(times, dtype="datetime64[s]")[order]
    return Series("dst", t, np.array(values)[order], np.full(t.size, status, dtype=object), 1.0)


# -- download and archive ----------------------------------------------------------------------------


def _months(start: date, end: date) -> list[date]:
    months, current = [], date(start.year, start.month, 1)
    while current <= end:
        months.append(current)
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)
    return months


def _month_end(month: date) -> date:
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1) - timedelta(days=1)


class IndexDownloader:
    """Fetches monthly index files into the raw archive (idempotent, with retries)."""

    def __init__(
        self,
        session: requests.Session | None = None,
        *,
        max_attempts: int = 3,
        backoff_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        refresh_days: int = 30,
    ) -> None:
        self.refresh_days = refresh_days
        self._session = session or requests.Session()
        self._session.headers.setdefault("User-Agent", USER_AGENT)
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._now = now

    def _get(self, url: str, params: dict[str, str] | None = None) -> requests.Response:
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self._session.get(url, params=params, timeout=(10, 60))
            except (requests.ConnectionError, requests.Timeout) as exc:
                reason = f"network error {type(exc).__name__}"
            else:
                if response.status_code in (200, 403, 404):
                    return response
                reason = f"HTTP {response.status_code}"
            if attempt == self.max_attempts:
                raise DownloadError(f"{url}: {reason} after {attempt} attempts")
            self._sleep(self.backoff_seconds * 2 ** (attempt - 1))
        raise DownloadError(url)  # pragma: no cover

    def _month_complete(self, month: date) -> bool:
        return _month_end(month) < self._now().date() - timedelta(days=1)

    def gfz(self, key: str, month: date, archive: RawArchive) -> ManifestEntry:
        filename = f"{key}_{month:%Y-%m}.json"
        existing = archive.find(GFZ_SOURCE, key, month, filename)
        if existing and self._month_complete(month):
            return existing
        params = {
            "start": f"{month:%Y-%m-%d}T00:00:00Z",
            "end": f"{_month_end(month):%Y-%m-%d}T23:59:59Z",
            "index": GFZ_INDICES[key],
        }
        response = self._get(GFZ_URL, params)
        if response.status_code != 200:
            raise NotAvailableError(
                f"GFZ {GFZ_INDICES[key]} {month:%Y-%m}: HTTP {response.status_code}"
            )
        parse_gfz_json(response.text, key)  # reject anything that is not a valid response
        if existing:  # an incomplete month was stored before: keep the old file, add the new one
            filename = f"{key}_{month:%Y-%m}_{self._now():%Y%m%dT%H%M%S}.json"
        entry, _ = archive.store(
            source=GFZ_SOURCE,
            product=key,
            day=month,
            filename=filename,
            data=response.content,
            url=response.url,
            retrieved_at=self._now(),
            extra={"licence": GFZ_LICENCE, "complete_month": self._month_complete(month)},
        )
        return entry

    def dst(self, month: date, archive: RawArchive) -> ManifestEntry:
        """The best Dst file of a month: final, else provisional, else real-time.

        A stored provisional or real-time file is used as it is; only when it is older than
        ``refresh_days`` does the downloader look for a better (final) release.
        """
        name = f"dst{month:%y%m}.for.request"
        stored = next(
            (
                e
                for status in DST_STATUSES
                if (e := archive.find(KYOTO_SOURCE, status, month, name))
            ),
            None,
        )
        if stored is not None:
            age = self._now().date() - datetime.fromisoformat(stored.retrieved_at).date()
            if stored.product == "final" or age.days < self.refresh_days:
                return stored
            wanted = DST_STATUSES[: DST_STATUSES.index(stored.product)]
        else:
            wanted = DST_STATUSES
        for status in wanted:
            url = f"{KYOTO_URL}/dst_{status}/{month:%Y%m}/{name}"
            response = self._get(url)
            if response.status_code != 200 or not response.text.startswith("DST"):
                continue
            parse_wdc_dst(response.text, status)
            entry, _ = archive.store(
                source=KYOTO_SOURCE,
                product=status,
                day=month,
                filename=name,
                data=response.content,
                url=url,
                retrieved_at=self._now(),
                extra={"licence": KYOTO_LICENCE, "status": status},
            )
            return entry
        if stored is not None:
            return stored
        raise NotAvailableError(f"no Dst file for {month:%Y-%m} at WDC Kyoto")


# -- combined dataset --------------------------------------------------------------------------------


def _to_hourly(series: Series, hours: np.ndarray) -> np.ndarray:
    """Value of the interval that contains each hour (NaN where no interval does)."""
    out = np.full(hours.size, np.nan)
    if series.times.size == 0:
        return out
    step = np.timedelta64(round(series.cadence_hours * 3600), "s")
    idx = np.searchsorted(series.times, hours, side="right") - 1
    ok = idx >= 0
    inside = ok.copy()
    inside[ok] = hours[ok] < series.times[idx[ok]] + step
    out[inside] = series.values[idx[inside]]
    return out


def read_archived(
    archive: RawArchive, start: date, end: date
) -> tuple[dict[str, Series], list[ManifestEntry]]:
    """Series of every index from the archived files that cover ``start``..``end``."""
    months = {m.isoformat() for m in _months(start, end)}
    entries = [
        e for e in archive.entries() if e.source in (GFZ_SOURCE, KYOTO_SOURCE) and e.date in months
    ]
    parts: dict[str, list[Series]] = {}
    used: list[ManifestEntry] = []
    for entry in sorted(entries, key=lambda e: (e.date, e.retrieved_at)):
        text = (archive.root / entry.path).read_text(encoding="utf-8", errors="replace")
        series = (
            parse_wdc_dst(text, entry.product)
            if entry.source == KYOTO_SOURCE
            else parse_gfz_json(text, entry.product)
        )
        parts.setdefault(series.name, []).append(series)
        used.append(entry)
    combined = {}
    for name, items in parts.items():
        # later files (newer status) replace earlier values at the same time
        latest: dict[np.datetime64, tuple[float, str]] = {}
        for item in items:
            for t, v, s in zip(item.times, item.values, item.status, strict=True):
                if not np.isnan(v) or t not in latest:
                    latest[t] = (v, str(s))
        times = np.array(sorted(latest), dtype="datetime64[s]")
        combined[name] = Series(
            name,
            times,
            np.array([latest[t][0] for t in times]),
            np.array([latest[t][1] for t in times], dtype=object),
            items[0].cadence_hours,
        )
    return combined, used


def indices_dataset(
    series: dict[str, Series], start: date, end: date, entries: list[ManifestEntry] | None = None
) -> xr.Dataset:
    """Hourly dataset (``time``) with ``kp``, ``ap``, ``f107`` and ``dst`` from ``start`` 00 UT to ``end`` 23 UT."""
    hours = np.datetime64(start.isoformat()) + np.arange(
        (end - start).days * 24 + 24
    ) * np.timedelta64(1, "h")
    hours = hours.astype("datetime64[s]")
    data_vars = {}
    for name, attrs in VARIABLES.items():
        values = _to_hourly(series[name], hours) if name in series else np.full(hours.size, np.nan)
        var_attrs: dict[str, Any] = dict(attrs)
        if name in series:
            var_attrs["native_cadence_hours"] = series[name].cadence_hours
            var_attrs["status"] = ",".join(sorted({str(s) for s in series[name].status}))
        data_vars[name] = ("time", values.astype(np.float32), var_attrs)
    ds = xr.Dataset(data_vars, coords={"time": hours.astype("datetime64[ns]")})
    entries = entries or []
    ds.attrs.update(
        title="Space-weather indices on an hourly axis",
        Conventions="CF-1.8",
        source=",".join(sorted({e.source for e in entries})) or "unknown",
        source_files=",".join(e.filename for e in entries),
        source_sha256=",".join(e.sha256 for e in entries),
        retrieved_at=max((e.retrieved_at for e in entries), default="unknown"),
        licence=f"Kp/ap/F10.7: {GFZ_LICENCE}. Dst: {KYOTO_LICENCE}",
        comment="Each value is assigned to every hour of its interval (3 h for Kp and ap, 1 day for F10.7, 1 h for Dst).",
    )
    return ds


def load_indices(
    start: date,
    end: date,
    archive: RawArchive,
    *,
    download: bool = True,
    downloader: IndexDownloader | None = None,
) -> xr.Dataset:
    """All four indices for ``start``..``end`` (inclusive) in one call, downloading missing months."""
    if download:
        downloader = downloader or IndexDownloader()
        for month in _months(start, end):
            for key in GFZ_INDICES:
                try:
                    downloader.gfz(key, month, archive)
                except DownloadError as exc:
                    log.warning("GFZ %s %s: %s", key, month, exc)
            try:
                downloader.dst(month, archive)
            except DownloadError as exc:
                log.warning("Dst %s: %s", month, exc)
    series, entries = read_archived(archive, start, end)
    return indices_dataset(series, start, end, entries)


def load_event_indices(
    event_id: str, archive: RawArchive, *, margin_days: int = 1, **kwargs: Any
) -> xr.Dataset:
    """Indices for a catalogue event, with ``margin_days`` before and after it."""
    from ionolander.events import get_event

    event = get_event(event_id)
    ds = load_indices(
        event.start - timedelta(days=margin_days),
        event.end + timedelta(days=margin_days),
        archive,
        **kwargs,
    )
    ds.attrs["event_id"] = event_id
    return ds


def write_indices_csv(ds: xr.Dataset, path: Path) -> Path:
    """Write the hourly table as CSV (time, kp, ap, f107, dst)."""
    lines = ["time,kp,ap,f107,dst"]
    for k, t in enumerate(ds["time"].values):
        row = [np.datetime_as_string(t, unit="s") + "Z"]
        for name in ("kp", "ap", "f107", "dst"):
            v = float(ds[name].values[k])
            row.append("" if np.isnan(v) else f"{v:g}")
        lines.append(",".join(row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
