"""IONEX parser (issue #23) and the global ionosphere map (GIM) adapters.

IONEX (Schaer et al., 1998) is a fixed-column text format: 60 columns of data plus a label in
columns 61-80 for header records, then blocks of TEC maps (and optionally RMS and height maps).
Each block holds one epoch; each latitude row starts with a ``LAT/LON1/LON2/DLON/H`` record
(format ``2X,5F6.1``) followed by the values in ``16I5`` lines. Values are integers in units of
``10**EXPONENT`` TECU (the header exponent, overridden inside a block by an ``EXPONENT`` record);
``9999`` marks a missing value.

The unified dataset sorts latitude ascending, drops the repeated +180 degree column (IONEX grids
run from -180 to +180 inclusive) and turns missing values into NaN.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import xarray as xr

from ionolander.ingest.adapter import (
    SourceAdapter,
    publication_delay_hours,
    unified_dataset,
)
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.compression import open_text
from ionolander.ingest.dataset import register_adapter

if TYPE_CHECKING:
    from ionolander.ingest.registry import Downloader

MISSING = 9999
_FIELD = 5  # I5 values
_ROW_LABEL = "LAT/LON1/LON2/DLON/H"


class IonexError(ValueError):
    """The file is not valid IONEX (truncated, inconsistent grid, bad record)."""


@dataclass(frozen=True)
class IonexHeader:
    version: float
    file_type: str
    system: str
    program: str
    run_by: str
    run_date: str
    first_epoch: datetime
    last_epoch: datetime | None
    interval_s: int | None
    n_maps: int | None
    mapping_function: str | None
    elevation_cutoff: float | None
    base_radius_km: float
    map_dimension: int
    hgt: tuple[float, float, float]
    lat: tuple[float, float, float]
    lon: tuple[float, float, float]
    exponent: int
    description: tuple[str, ...] = field(default=())

    @property
    def lat_axis(self) -> np.ndarray:
        return _axis(*self.lat)

    @property
    def lon_axis(self) -> np.ndarray:
        return _axis(*self.lon)

    @property
    def run_datetime(self) -> datetime | None:
        """Processing date of the file (``PGM / RUN BY / DATE``), if it can be read."""
        text = " ".join(self.run_date.split())
        for fmt in (
            "%d-%b-%y %H:%M",
            "%Y%m%d %H%M%S UTC",
            "%Y%m%d %H%M%S",
            "%d-%b-%Y %H:%M",
            "%d-%b-%y",
        ):
            try:
                return datetime.strptime(text, fmt).replace(tzinfo=UTC)
            except ValueError:
                continue
        return None


@dataclass(frozen=True)
class IonexMaps:
    header: IonexHeader
    epochs: np.ndarray  # datetime64[s], one per TEC map
    lat: np.ndarray  # as in the file (usually north to south)
    lon: np.ndarray  # as in the file (usually -180 .. 180 inclusive)
    tec: np.ndarray  # (epoch, lat, lon) TECU, NaN where missing
    rms: np.ndarray | None  # same shape, or None if the file has no RMS maps


def _axis(start: float, stop: float, step: float) -> np.ndarray:
    if step == 0:
        return np.array([start])
    n = round((stop - start) / step) + 1
    if n < 1:
        raise IonexError(f"inconsistent grid definition {start} {stop} {step}")
    return start + step * np.arange(n)


def _floats(text: str, widths: tuple[int, ...], offset: int = 0) -> tuple[float, ...]:
    values = []
    pos = offset
    for width in widths:
        chunk = text[pos : pos + width]
        pos += width
        try:
            values.append(float(chunk))
        except ValueError:
            raise IonexError(f"bad number {chunk!r} in {text.rstrip()!r}") from None
    return tuple(values)


def _epoch(data: str) -> datetime:
    parts = data.split()
    if len(parts) < 6:
        raise IonexError(f"bad epoch record {data.rstrip()!r}")
    try:
        y, mo, d, h, mi, s = (int(float(p)) for p in parts[:6])
        # adding the time of day allows 24:00:00, which some producers write
        return datetime(y, mo, d, tzinfo=UTC) + timedelta(hours=h, minutes=mi, seconds=s)
    except ValueError as exc:
        raise IonexError(f"bad epoch record {data.rstrip()!r}") from exc


def _int(data: str, label: str) -> int:
    try:
        return int(data.split()[0])
    except (IndexError, ValueError):
        raise IonexError(f"bad {label} record {data.rstrip()!r}") from None


def parse_ionex(text: str, name: str = "<ionex>") -> IonexMaps:
    """Parse IONEX text into arrays; raises :class:`IonexError` on malformed input."""
    lines = text.splitlines()
    header: dict[str, object] = {}
    description: list[str] = []
    i = 0
    n_lines = len(lines)
    # -- header --------------------------------------------------------------------------------
    while True:
        if i >= n_lines:
            raise IonexError(f"{name}: no END OF HEADER record (truncated file?)")
        line = lines[i]
        data, label = line[:60], line[60:].strip()
        i += 1
        if label == "END OF HEADER":
            break
        if label == "START OF AUX DATA":
            while i < n_lines and lines[i][60:].strip() != "END OF AUX DATA":
                i += 1
            i += 1
            continue
        if label == "IONEX VERSION / TYPE":
            header["version"] = float(data[:8])
            header["file_type"] = data[20:21].strip()
            header["system"] = data[40:43].strip()
        elif label == "PGM / RUN BY / DATE":
            header["program"], header["run_by"] = data[:20].strip(), data[20:40].strip()
            header["run_date"] = data[40:60].strip()
        elif label == "EPOCH OF FIRST MAP":
            header["first_epoch"] = _epoch(data)
        elif label == "EPOCH OF LAST MAP":
            header["last_epoch"] = _epoch(data)
        elif label == "INTERVAL":
            header["interval_s"] = _int(data, label)
        elif label == "# OF MAPS IN FILE":
            header["n_maps"] = _int(data, label)
        elif label == "MAPPING FUNCTION":
            header["mapping_function"] = data.strip()
        elif label == "ELEVATION CUTOFF":
            header["elevation_cutoff"] = float(data.split()[0])
        elif label == "BASE RADIUS":
            header["base_radius_km"] = float(data.split()[0])
        elif label == "MAP DIMENSION":
            header["map_dimension"] = _int(data, label)
        elif label == "HGT1 / HGT2 / DHGT":
            header["hgt"] = _floats(data, (6, 6, 6), 2)
        elif label == "LAT1 / LAT2 / DLAT":
            header["lat"] = _floats(data, (6, 6, 6), 2)
        elif label == "LON1 / LON2 / DLON":
            header["lon"] = _floats(data, (6, 6, 6), 2)
        elif label == "EXPONENT":
            header["exponent"] = _int(data, label)
        elif label in ("DESCRIPTION", "COMMENT"):
            description.append(data.rstrip())
    for key in ("version", "first_epoch", "lat", "lon", "hgt"):
        if key not in header:
            raise IonexError(f"{name}: header lacks the {key.upper().replace('_', ' ')} record")
    head = IonexHeader(
        version=float(header["version"]),  # type: ignore[arg-type]
        file_type=str(header.get("file_type", "I")),
        system=str(header.get("system", "")),
        program=str(header.get("program", "")),
        run_by=str(header.get("run_by", "")),
        run_date=str(header.get("run_date", "")),
        first_epoch=header["first_epoch"],  # type: ignore[arg-type]
        last_epoch=header.get("last_epoch"),  # type: ignore[arg-type]
        interval_s=header.get("interval_s"),  # type: ignore[arg-type]
        n_maps=header.get("n_maps"),  # type: ignore[arg-type]
        mapping_function=header.get("mapping_function"),  # type: ignore[arg-type]
        elevation_cutoff=header.get("elevation_cutoff"),  # type: ignore[arg-type]
        base_radius_km=float(header.get("base_radius_km", 6371.0)),  # type: ignore[arg-type]
        map_dimension=int(header.get("map_dimension", 2)),  # type: ignore[call-overload]
        hgt=header["hgt"],  # type: ignore[arg-type]
        lat=header["lat"],  # type: ignore[arg-type]
        lon=header["lon"],  # type: ignore[arg-type]
        exponent=int(header.get("exponent", -1)),  # type: ignore[call-overload]
        description=tuple(description),
    )
    if head.map_dimension != 2 or head.hgt[2] != 0:
        raise IonexError(f"{name}: only 2D (single-height) IONEX maps are supported")

    lat_axis, lon_axis = head.lat_axis, head.lon_axis
    nlat, nlon = lat_axis.size, lon_axis.size
    blocks: dict[str, dict[int, tuple[datetime, np.ndarray]]] = {"TEC": {}, "RMS": {}}

    # -- data blocks ---------------------------------------------------------------------------
    while i < n_lines:
        line = lines[i]
        label = line[60:].strip()
        i += 1
        if label == "END OF FILE":
            break
        match = re.fullmatch(r"START OF (TEC|RMS|HEIGHT) MAP", label)
        if not match:
            continue
        kind = match[1]
        number = _int(line[:60], label)
        end_label = f"END OF {kind} MAP"
        exponent = head.exponent
        epoch: datetime | None = None
        grid = np.full((nlat, nlon), np.nan)
        rows_seen = 0
        while True:
            if i >= n_lines:
                raise IonexError(f"{name}: {kind} map {number} is not closed (truncated file?)")
            line = lines[i]
            data, label = line[:60], line[60:].strip()
            i += 1
            if label == end_label:
                break
            if label == "EPOCH OF CURRENT MAP":
                epoch = _epoch(data)
            elif label == "EXPONENT":
                exponent = _int(data, label)
            elif label == _ROW_LABEL:
                lat, lon1, lon2, dlon, _h = _floats(data, (6, 6, 6, 6, 6), 2)
                n = round((lon2 - lon1) / dlon) + 1 if dlon else 1
                if n != nlon or abs(lon1 - lon_axis[0]) > 1e-6:
                    raise IonexError(
                        f"{name}: row at lat {lat} does not match the header longitudes"
                    )
                values: list[int] = []
                while len(values) < n:
                    if i >= n_lines:
                        raise IonexError(
                            f"{name}: {kind} map {number} ends inside a row (truncated file?)"
                        )
                    raw = lines[i].rstrip()
                    if any(c.isalpha() for c in raw[60:]):  # a record label: the row is short
                        raise IonexError(
                            f"{name}: row at lat {lat} has {len(values)} of {n} values"
                        )
                    i += 1
                    try:
                        values += [
                            int(raw[k : k + _FIELD])
                            for k in range(0, len(raw), _FIELD)
                            if raw[k : k + _FIELD].strip()
                        ]
                    except ValueError:
                        raise IonexError(
                            f"{name}: bad value line {raw!r} in {kind} map {number}"
                        ) from None
                if len(values) != n:
                    raise IonexError(
                        f"{name}: row at lat {lat} has {len(values)} values, expected {n}"
                    )
                row = round((lat - lat_axis[0]) / head.lat[2]) if head.lat[2] else 0
                if not 0 <= row < nlat or abs(lat_axis[row] - lat) > 1e-6:
                    raise IonexError(f"{name}: latitude {lat} is not on the header grid")
                arr = np.asarray(values, dtype=np.float64)
                arr[arr == MISSING] = np.nan
                grid[row] = arr * 10.0**exponent
                rows_seen += 1
        if kind == "HEIGHT":
            continue
        if epoch is None:
            raise IonexError(f"{name}: {kind} map {number} has no EPOCH OF CURRENT MAP record")
        if rows_seen != nlat:
            raise IonexError(f"{name}: {kind} map {number} has {rows_seen} of {nlat} latitude rows")
        blocks[kind][number] = (epoch, grid)

    tec_numbers = sorted(blocks["TEC"])
    if not tec_numbers:
        raise IonexError(f"{name}: no TEC maps")
    if head.n_maps is not None and len(tec_numbers) != head.n_maps:
        raise IonexError(
            f"{name}: header announces {head.n_maps} maps, found {len(tec_numbers)} (truncated file?)"
        )
    epochs = np.array(
        [blocks["TEC"][k][0].replace(tzinfo=None) for k in tec_numbers], dtype="datetime64[s]"
    )
    tec = np.stack([blocks["TEC"][k][1] for k in tec_numbers])
    rms = None
    if blocks["RMS"]:
        rms = np.full_like(tec, np.nan)
        for idx, k in enumerate(tec_numbers):
            if k in blocks["RMS"]:
                rms[idx] = blocks["RMS"][k][1]
    return IonexMaps(head, epochs, lat_axis, lon_axis, tec, rms)


def read_ionex(path: Path | str) -> IonexMaps:
    """Read an IONEX file (plain, ``.gz`` or ``.Z``)."""
    path = Path(path)
    with open_text(path) as handle:
        text = handle.read()
    return parse_ionex(text, path.name)


def to_unified_arrays(
    maps: IonexMaps,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]:
    """Latitude ascending and longitude in [-180, 180) without the repeated seam column."""
    lat, lon, tec, rms = maps.lat, maps.lon, maps.tec, maps.rms
    if lat.size > 1 and lat[1] < lat[0]:
        lat, tec = lat[::-1], tec[:, ::-1]
        rms = None if rms is None else rms[:, ::-1]
    if lon.size > 1 and lon[1] < lon[0]:
        lon, tec = lon[::-1], tec[:, :, ::-1]
        rms = None if rms is None else rms[:, :, ::-1]
    if lon.size > 2 and abs(lon[-1] - lon[0] - 360.0) < 1e-6:
        lon, tec = lon[:-1], tec[:, :, :-1]
        rms = None if rms is None else rms[:, :, :-1]
    wrapped = (lon + 180.0) % 360.0 - 180.0
    order = np.argsort(wrapped, kind="stable")
    tec = tec[:, :, order]
    rms = None if rms is None else rms[:, :, order]
    return lat, wrapped[order], tec, rms


# -- analysis centres and products -------------------------------------------------------------------


@dataclass(frozen=True)
class GimCentre:
    key: str  # source id prefix: <key>-gim
    code: str  # long-name analysis centre code, e.g. COD
    title: str
    final_short: str  # legacy short-name prefix of the final product, e.g. codg
    rapid_short: str | None


GIM_CENTRES: dict[str, GimCentre] = {
    c.key: c
    for c in (
        GimCentre("igs", "IGS", "IGS combined global ionosphere maps", "igsg", "igrg"),
        GimCentre("cod", "COD", "CODE (University of Bern) global ionosphere maps", "codg", "corg"),
        GimCentre("jpl", "JPL", "NASA JPL global ionosphere maps", "jplg", "jprg"),
        GimCentre("esa", "ESA", "ESA/ESOC global ionosphere maps", "esag", "esrg"),
        GimCentre("upc", "UPC", "UPC (Barcelona) global ionosphere maps", "upcg", "uqrg"),
        GimCentre("emr", "EMR", "NRCan global ionosphere maps", "emrg", "ehrg"),
        GimCentre(
            "cas", "CAS", "Chinese Academy of Sciences global ionosphere maps", "casg", "carg"
        ),
    )
}

_LONG = re.compile(
    r"^(?P<ac>[A-Z]{3})0OPS(?P<sol>FIN|RAP)_(?P<y>\d{4})(?P<doy>\d{3})0000_01D_(?P<smp>\d\d[SMHD])_GIM\.INX(\.gz)?$",
    re.I,
)
_SHORT = re.compile(r"^(?P<prefix>[a-z]{4})(?P<doy>\d{3})0\.(?P<yy>\d\d)i(\.Z|\.gz)?$", re.I)


def product_of(filename: str) -> str | None:
    """``final`` or ``rapid`` from an IONEX file name (long or legacy short form)."""
    if m := _LONG.match(filename):
        return "final" if m["sol"].upper() == "FIN" else "rapid"
    if m := _SHORT.match(filename):
        prefix = m["prefix"].lower()
        for centre in GIM_CENTRES.values():
            if prefix == centre.final_short:
                return "final"
            if prefix == centre.rapid_short:
                return "rapid"
    return None


def sampling_minutes(filename: str) -> float | None:
    m = _LONG.match(filename)
    if not m:
        return None
    value, unit = int(m["smp"][:2]), m["smp"][2].upper()
    return value * {"S": 1 / 60, "M": 1, "H": 60, "D": 1440}[unit]


class IonexAdapter(SourceAdapter):
    """Reads IONEX GIM files of one analysis centre into the unified dataset."""

    products = ("final", "rapid")
    typical_delay_hours: float | None = None
    licence = "IGS open data policy: free use with attribution (see docs/data-sources.md)"

    def __init__(self, centre: str = "igs") -> None:
        if centre not in GIM_CENTRES:
            raise ValueError(
                f"unknown analysis centre {centre!r}; use one of {sorted(GIM_CENTRES)}"
            )
        self.centre = GIM_CENTRES[centre]
        self.name = f"{centre}-gim"
        self.title = self.centre.title
        self.attribution = f"{self.centre.title}, International GNSS Service (IGS)"
        self.cadence_minutes = 120.0 if centre == "igs" else None

    def downloader(self) -> Downloader:
        from ionolander.ingest.registry import get_downloader, load_builtin_sources

        load_builtin_sources()
        return get_downloader(self.name)

    def read(self, paths: list[Path], *, archive: RawArchive | None = None) -> xr.Dataset:
        if not paths:
            raise ValueError("no files given")
        parsed = [(Path(p), read_ionex(p)) for p in paths]
        parsed.sort(key=lambda item: item[1].epochs[0])
        grids = {(m.lat.tobytes(), m.lon.tobytes()) for _, m in parsed}
        if len(grids) != 1:
            raise IonexError("the files use different grids; read them separately")

        epochs, tec, rms = [], [], []
        for _, maps in parsed:
            lat, lon, t, r = to_unified_arrays(maps)
            epochs.append(maps.epochs)
            tec.append(t)
            rms.append(np.full_like(t, np.nan) if r is None else r)
        all_epochs = np.concatenate(epochs)
        # a daily file ends with the 24:00 map, which is the next file's 00:00 map: keep the later one
        last = {e: k for k, e in enumerate(all_epochs)}
        keep = np.array(sorted(last.values(), key=lambda k: all_epochs[k]))
        all_tec = np.concatenate(tec)[keep]
        all_rms = np.concatenate(rms)[keep]
        has_rms = any(m.rms is not None for _, m in parsed)

        names = {product_of(p.name) for p, _ in parsed}
        product: str = next(iter(names)) or "final" if len(names) == 1 else "final"
        head = parsed[0][1].header
        provenance = self.provenance(
            [p for p, _ in parsed],
            product=product,
            archive=archive,
            quality_flag=product,
            version="; ".join(
                sorted(
                    {
                        f"IONEX {m.header.version:g} {m.header.program} {m.header.run_by} {m.header.run_date}".strip()
                        for _, m in parsed
                    }
                )
            ),
        )
        # the producer's processing date (PGM / RUN BY / DATE) is the best publication estimate;
        # a mirror's file time is only an upper bound (mirrors re-upload files)
        delays = [
            publication_delay_hours(_day_of(m), m.header.run_datetime)
            for _, m in parsed
            if m.header.run_datetime is not None
        ]
        if delays:
            provenance = replace(provenance, publication_delay_hours=max(delays))
        ds = unified_dataset(
            all_epochs[keep],
            lat,
            lon,
            all_tec,
            all_rms if has_rms else None,
            title=f"{self.centre.title} ({product})",
            provenance=provenance,
            comment=(
                f"Thin-shell VTEC at {head.hgt[0]:g} km ({head.mapping_function or 'unknown'} mapping), "
                f"native grid {abs(head.lat[2]):g} x {abs(head.lon[2]):g} deg; the repeated +180 degree "
                "column is dropped; IONEX 9999 values are NaN."
            ),
        )
        ds.attrs["shell_height_km"] = float(head.hgt[0])
        ds.attrs["base_radius_km"] = float(head.base_radius_km)
        return ds


def _day_of(maps: IonexMaps) -> date:
    return maps.header.first_epoch.date()


def _adapter_factory(centre: str) -> Callable[[], IonexAdapter]:
    return lambda: IonexAdapter(centre)


for _key in GIM_CENTRES:
    register_adapter(f"{_key}-gim", _adapter_factory(_key))
