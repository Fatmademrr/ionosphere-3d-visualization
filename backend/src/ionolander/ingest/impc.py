"""DLR IMPC global TEC and TEC-error maps (issue #26).

The Ionosphere Monitoring and Prediction Center (https://impc.dlr.de) publishes near-real-time
global VTEC maps on a 2.5 x 5 degree grid every 15 minutes, with error maps. Where no GNSS
observations exist the values come from the NTCM model, so the product is flagged
``model-filled`` and its error map is the uncertainty layer.

Format (as documented by IMPC, not yet checked against a downloaded file, see
``docs/data-sources.md``): ASCII, one header line with the unit, the UTC time and the latitude and
longitude bounds and steps, followed by the matrix (one line per latitude, one column per
longitude). Downloads need a registered IMPC account, so there is no downloader: put the files
into the raw archive with ``ionolander import --source dlr-impc``.

The parser is deliberately tolerant about the header layout: it looks for an ISO time stamp and
for ``lat``/``lon`` followed by start, end and step. When the bounds are missing it assumes the
documented global 2.5 x 5 degree grid running from north to south and records that assumption.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xarray as xr

from ionolander.ingest.adapter import SourceAdapter, unified_dataset
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.compression import open_text
from ionolander.ingest.dataset import register_adapter

SOURCE = "dlr-impc"
PRODUCT = "nrt-global"

_TIME = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T _](\d{2}):(\d{2})(?::(\d{2}))?")
_NUM = r"[-+]?\d+(?:\.\d+)?"
_AXIS = r"(?<![a-z]){name}[a-z]*\s*[:=]?\s*\[?\s*({num})\s*[,; ]\s*({num})(?:\s*[,; ]\s*({num}))?"
_ERROR_WORDS = re.compile(r"\b(err(or)?|rms|sigma|uncertainty)\b", re.I)


class ImpcFormatError(ValueError):
    """The file is not an IMPC TEC/error matrix."""


@dataclass(frozen=True)
class ImpcMap:
    time: np.datetime64
    lat: np.ndarray  # ascending
    lon: np.ndarray  # ascending, [-180, 180)
    values: np.ndarray  # (lat, lon) TECU, NaN where missing
    is_error: bool
    assumed_grid: bool


def _axis(header: str, name: str) -> tuple[float, float, float | None] | None:
    match = re.search(_AXIS.format(name=name, num=_NUM), header, re.I)
    if not match:
        return None
    step = float(match[3]) if match[3] is not None else None
    return float(match[1]), float(match[2]), step


def _coords(start: float, end: float, step: float | None, n: int) -> np.ndarray:
    if step is None:
        step = (end - start) / (n - 1) if n > 1 else 0.0
    elif (end - start) * step < 0:
        step = -step
    axis = start + step * np.arange(n)
    if abs(axis[-1] - end) > 1e-6 and abs(axis[-1] + step - end) > 1e-6:
        raise ImpcFormatError(f"axis {start}..{end} step {step} does not match {n} values")
    return axis


def parse_impc(text: str, name: str = "<impc>") -> ImpcMap:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 3:
        raise ImpcFormatError(f"{name}: too short for an IMPC matrix")
    header = lines[0]
    time_match = _TIME.search(header)
    if not time_match:
        raise ImpcFormatError(f"{name}: no UTC time stamp in the header line {header!r}")
    y, mo, d, h, mi, s = (int(g) if g else 0 for g in time_match.groups())
    time = np.datetime64(f"{y:04d}-{mo:02d}-{d:02d}T{h:02d}:{mi:02d}:{s:02d}")
    try:
        rows = [[float(v) for v in re.split(r"[,;\s]+", line.strip()) if v] for line in lines[1:]]
    except ValueError as exc:
        raise ImpcFormatError(f"{name}: non-numeric matrix value ({exc})") from exc
    widths = {len(r) for r in rows}
    if len(widths) != 1:
        raise ImpcFormatError(f"{name}: matrix rows have different lengths {sorted(widths)}")
    values = np.array(rows)
    nlat, nlon = values.shape
    lat_def, lon_def = _axis(header, "lat"), _axis(header, "lon")
    assumed = lat_def is None or lon_def is None
    if assumed:
        if (nlat, nlon) not in ((71, 72), (71, 73), (73, 72), (73, 73)):
            raise ImpcFormatError(
                f"{name}: no grid in the header and an unexpected shape {values.shape}"
            )
        half = 87.5 if nlat == 71 else 90.0
        lat_def, lon_def = (half, -half, -2.5), (-180.0, 180.0 if nlon == 73 else 175.0, 5.0)
    assert lat_def is not None and lon_def is not None
    lat = _coords(lat_def[0], lat_def[1], lat_def[2], nlat)
    lon = _coords(lon_def[0], lon_def[1], lon_def[2], nlon)
    values[~np.isfinite(values) | (values < -0.5) | (values >= 999.0)] = np.nan
    if lat[0] > lat[-1]:
        lat, values = lat[::-1], values[::-1]
    if lon[0] > lon[-1]:
        lon, values = lon[::-1], values[:, ::-1]
    if nlon > 2 and abs(lon[-1] - lon[0] - 360.0) < 1e-6:
        lon, values = lon[:-1], values[:, :-1]
    wrapped = (lon + 180.0) % 360.0 - 180.0
    order = np.argsort(wrapped, kind="stable")
    is_error = bool(
        _ERROR_WORDS.search(header) or _ERROR_WORDS.search(Path(name).stem.replace("_", " "))
    )
    return ImpcMap(time, lat, wrapped[order], values[:, order], is_error, assumed)


class ImpcAdapter(SourceAdapter):
    """Reads IMPC TEC matrices (and error matrices, paired by time) into the unified dataset."""

    name = SOURCE
    title = "DLR IMPC near-real-time global VTEC maps (2.5 x 5 degree, 15 min)"
    products = (PRODUCT,)
    cadence_minutes = 15.0
    typical_delay_hours = 0.25
    licence = "DLR IMPC terms of use (registration required); see docs/data-sources.md"
    attribution = (
        "Ionosphere Monitoring and Prediction Center (IMPC), German Aerospace Center (DLR)"
    )

    def read(self, paths: list[Path], *, archive: RawArchive | None = None) -> xr.Dataset:
        if not paths:
            raise ValueError("no files given")
        maps = []
        for path in paths:
            with open_text(Path(path), encoding="utf-8") as handle:
                maps.append(parse_impc(handle.read(), Path(path).name))
        tec = {m.time: m for m in maps if not m.is_error}
        err = {m.time: m for m in maps if m.is_error}
        if not tec:
            raise ImpcFormatError("no TEC map among the files (only error maps)")
        grids = {(m.lat.tobytes(), m.lon.tobytes()) for m in maps}
        if len(grids) != 1:
            raise ImpcFormatError("the files use different grids")
        times = np.array(sorted(tec), dtype="datetime64[s]")
        first = tec[times[0]]
        vtec = np.stack([tec[t].values for t in times])
        sigma = np.stack(
            [err[t].values if t in err else np.full_like(first.values, np.nan) for t in times]
        )
        provenance = self.provenance(
            [Path(p) for p in paths],
            product=PRODUCT,
            archive=archive,
            quality_flag="model-filled",
            access_notes="IMPC portal registration required; cells without observations come from NTCM.",
        )
        ds = unified_dataset(
            times,
            first.lat,
            first.lon,
            vtec,
            sigma if err else None,
            title=self.title,
            provenance=provenance,
            comment=(
                "Values without GNSS observations come from the NTCM background model; "
                + (
                    "grid assumed (2.5 x 5 degrees, north to south): the header had no bounds."
                    if first.assumed_grid
                    else "grid from the file header."
                )
            ),
        )
        ds.attrs["shell_height_km"] = 400.0
        return ds


register_adapter(SOURCE, ImpcAdapter)
