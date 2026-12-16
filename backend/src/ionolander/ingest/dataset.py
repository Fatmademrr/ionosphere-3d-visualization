"""Unified dataset validation, writing and ingestion report (issue D9).

Adapters (D4 IONEX, D6 MAPGPS, D7 IMPC, ...) return an ``xarray.Dataset`` in the unified schema declared in
:mod:`ionolander.ingest.adapter`. This module is the only place that decides whether such a dataset is
acceptable and how it is stored, so S4 can read any source the same way:

* :func:`validate` / :func:`validate_or_raise` check dimensions, coordinates, units, CF attributes,
  provenance attributes and value ranges and return *all* problems at once;
* :func:`write_unified` validates, writes NetCDF or Zarr with a consistent name, and writes a short
  ingestion report next to it; invalid datasets are rejected before anything is written;
* :func:`build_event_dataset` is the glue from raw archive to processed dataset for one event.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import xarray as xr

from ionolander.ingest.adapter import (
    DIMS,
    QUALITY_FLAGS,
    REQUIRED_ATTRS,
    SIGMA_VAR,
    VTEC_UNITS,
    VTEC_VAR,
    SourceAdapter,
)
from ionolander.ingest.archive import RawArchive


class SchemaError(ValueError):
    """The dataset violates the unified schema; the message lists every problem found."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("invalid unified dataset:\n- " + "\n- ".join(problems))


@dataclass(frozen=True)
class Ranges:
    """Physically plausible limits in TECU. Tune once real data has been seen (see docs/ingestion.md)."""

    vtec_min: float = -5.0  # small negative bias values occur in some products
    vtec_max: float = 500.0
    sigma_max: float = 500.0


DEFAULT_RANGES = Ranges()


# -- validation ------------------------------------------------------------------------------------


def validate(ds: xr.Dataset, ranges: Ranges = DEFAULT_RANGES) -> list[str]:
    """Return a list of human-readable problems; empty means the dataset is valid."""
    problems: list[str] = []

    if VTEC_VAR not in ds.data_vars:
        problems.append(f"missing required variable {VTEC_VAR!r}")
    for name in (VTEC_VAR, SIGMA_VAR):
        if name in ds.data_vars and tuple(ds[name].dims) != DIMS:
            problems.append(f"{name}: dims must be {DIMS}, got {tuple(ds[name].dims)}")
    extra = set(ds.data_vars) - {VTEC_VAR, SIGMA_VAR}
    if extra:
        problems.append(
            f"unexpected variables {sorted(str(v) for v in extra)}; the unified schema has only vtec/vtec_sigma"
        )

    problems += _check_coordinates(ds)
    problems += _check_attributes(ds)
    problems += _check_values(ds, ranges)
    return problems


def validate_or_raise(ds: xr.Dataset, ranges: Ranges = DEFAULT_RANGES) -> None:
    problems = validate(ds, ranges)
    if problems:
        raise SchemaError(problems)


def _check_coordinates(ds: xr.Dataset) -> list[str]:
    problems: list[str] = []
    for name in DIMS:
        if name not in ds.coords:
            problems.append(f"missing coordinate {name!r}")
    if problems:
        return problems

    if not np.issubdtype(ds["time"].dtype, np.datetime64):
        problems.append(f"time must be datetime64, got {ds['time'].dtype}")
    elif ds.sizes["time"] > 1 and not (np.diff(ds["time"].values) > np.timedelta64(0, "ns")).all():
        problems.append("time must be strictly increasing (sorted, no duplicates)")
    for name, low, high_exclusive in (("lat", -90.0, False), ("lon", -180.0, True)):
        values = ds[name].values.astype("float64")
        high = 90.0 if name == "lat" else 180.0
        if not np.isfinite(values).all():
            problems.append(f"{name} contains non-finite values")
            continue
        too_high = (values >= high) if high_exclusive else (values > high)
        if (values < low).any() or too_high.any():
            bound = f"[{low:g}, {high:g})" if high_exclusive else f"[{low:g}, {high:g}]"
            problems.append(f"{name} must lie in {bound} degrees")
        if len(values) > 1 and not (np.diff(values) > 0).all():
            problems.append(f"{name} must be strictly increasing")
    units = {"lat": "degrees_north", "lon": "degrees_east"}
    for name, expected in units.items():
        if ds[name].attrs.get("units") != expected:
            problems.append(f"{name}: units attribute must be {expected!r}")
    return problems


def _check_attributes(ds: xr.Dataset) -> list[str]:
    problems: list[str] = []
    for key in REQUIRED_ATTRS:
        value = ds.attrs.get(key)
        if value is None or str(value).strip() == "":
            problems.append(f"missing global attribute {key!r} (provenance/CF)")
    if "Conventions" in ds.attrs and not str(ds.attrs["Conventions"]).startswith("CF-"):
        problems.append(f"Conventions must start with 'CF-', got {ds.attrs['Conventions']!r}")
    flag = ds.attrs.get("quality_flag")
    if flag is not None and str(flag) not in QUALITY_FLAGS:
        problems.append(f"quality_flag must be one of {', '.join(QUALITY_FLAGS)}, got {flag!r}")
    files = [f for f in str(ds.attrs.get("source_files", "")).split(",") if f]
    sums = [s for s in str(ds.attrs.get("source_sha256", "")).split(",") if s]
    if sums and len(sums) != len(files):
        problems.append(f"source_sha256 lists {len(sums)} checksums for {len(files)} source files")
    if any(len(s) != 64 or any(c not in "0123456789abcdef" for c in s) for s in sums):
        problems.append("source_sha256 must hold lowercase hexadecimal SHA-256 digests")
    for name in (VTEC_VAR, SIGMA_VAR):
        if name in ds.data_vars:
            if ds[name].attrs.get("units") != VTEC_UNITS:
                problems.append(f"{name}: units attribute must be {VTEC_UNITS!r}")
            if not ds[name].attrs.get("long_name"):
                problems.append(f"{name}: missing long_name attribute")
    return problems


def _check_values(ds: xr.Dataset, ranges: Ranges) -> list[str]:
    problems: list[str] = []
    if VTEC_VAR not in ds.data_vars:
        return problems
    vtec = ds[VTEC_VAR].values
    if np.isinf(vtec).any():
        problems.append("vtec contains infinite values (missing cells must be NaN)")
    finite = vtec[np.isfinite(vtec)]
    if finite.size == 0:
        problems.append("vtec has no valid (finite) values")
    elif finite.min() < ranges.vtec_min or finite.max() > ranges.vtec_max:
        problems.append(
            f"vtec outside plausible range [{ranges.vtec_min:g}, {ranges.vtec_max:g}] TECU "
            f"(min {finite.min():.1f}, max {finite.max():.1f})"
        )
    if SIGMA_VAR in ds.data_vars:
        sigma = ds[SIGMA_VAR].values
        if np.isinf(sigma).any():
            problems.append("vtec_sigma contains infinite values (missing cells must be NaN)")
        fs = sigma[np.isfinite(sigma)]
        if fs.size and (fs.min() < 0 or fs.max() > ranges.sigma_max):
            problems.append(
                f"vtec_sigma outside [0, {ranges.sigma_max:g}] TECU (min {fs.min():.2f}, max {fs.max():.2f})"
            )
    return problems


# -- report ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IngestionReport:
    event_id: str | None
    source: str
    product: str
    n_epochs: int
    time_start: str
    time_end: str
    median_cadence_minutes: float | None
    n_gaps: int  # intervals longer than 1.5 x the median cadence
    missing_fraction: float  # share of NaN vtec cells over the whole dataset
    n_empty_epochs: int  # epochs where every cell is NaN
    vtec_min: float
    vtec_max: float
    vtec_mean: float
    sigma_available_fraction: float | None
    source_files: list[str]
    source_versions: str | None
    retrieved_at: str
    written_path: str | None = None
    validated_at: str = ""

    def to_markdown(self) -> str:
        cadence = (
            "n/a" if self.median_cadence_minutes is None else f"{self.median_cadence_minutes:g} min"
        )
        sigma = (
            "none"
            if self.sigma_available_fraction is None
            else f"{self.sigma_available_fraction:.1%}"
        )
        return "\n".join(
            [
                f"# Ingestion report: {self.source} / {self.product}"
                + (f" / {self.event_id}" if self.event_id else ""),
                "",
                f"- Epochs: {self.n_epochs} ({self.time_start} to {self.time_end}), median cadence {cadence}, "
                f"{self.n_gaps} gap(s)",
                f"- Missing cells: {self.missing_fraction:.1%}; completely empty epochs: {self.n_empty_epochs}",
                f"- VTEC (TECU): min {self.vtec_min:.1f}, mean {self.vtec_mean:.1f}, max {self.vtec_max:.1f}",
                f"- Uncertainty (vtec_sigma) available for {sigma} of valid cells",
                f"- Source files: {', '.join(self.source_files)}",
                f"- Source version/status: {self.source_versions or 'unknown'}; retrieved {self.retrieved_at}",
                f"- Validated at {self.validated_at}"
                + (f"; written to `{self.written_path}`" if self.written_path else ""),
                "",
            ]
        )


def make_report(
    ds: xr.Dataset, event_id: str | None = None, written_path: Path | None = None
) -> IngestionReport:
    vtec = ds[VTEC_VAR].values
    times = ds["time"].values
    valid = np.isfinite(vtec)
    deltas = (
        np.diff(times).astype("timedelta64[s]").astype(float) if len(times) > 1 else np.array([])
    )
    median = float(np.median(deltas)) if deltas.size else None
    sigma_fraction = None
    if SIGMA_VAR in ds.data_vars and valid.any():
        sigma_fraction = float(np.isfinite(ds[SIGMA_VAR].values)[valid].mean())
    files = str(ds.attrs.get("source_files", "")).split(",")
    return IngestionReport(
        event_id=event_id,
        source=str(ds.attrs["source"]),
        product=str(ds.attrs["product"]),
        n_epochs=int(ds.sizes["time"]),
        time_start=_iso(times[0]),
        time_end=_iso(times[-1]),
        median_cadence_minutes=None if median is None else round(median / 60.0, 3),
        n_gaps=int((deltas > 1.5 * median).sum()) if median else 0,
        missing_fraction=float(1.0 - valid.mean()),
        n_empty_epochs=int((~valid.reshape(len(times), -1).any(axis=1)).sum()),
        vtec_min=float(np.nanmin(vtec)),
        vtec_max=float(np.nanmax(vtec)),
        vtec_mean=float(np.nanmean(vtec)),
        sigma_available_fraction=sigma_fraction,
        source_files=[f for f in files if f],
        source_versions=str(ds.attrs["version"]) if "version" in ds.attrs else None,
        retrieved_at=str(ds.attrs["retrieved_at"]),
        written_path=None if written_path is None else str(written_path),
        validated_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def _iso(value: Any) -> str:
    return str(np.datetime_as_string(value, unit="s")) + "Z"


# -- writing ---------------------------------------------------------------------------------------

Format = Literal["netcdf", "zarr"]


@dataclass(frozen=True)
class WrittenDataset:
    path: Path
    report_json: Path
    report_markdown: Path
    report: IngestionReport


def dataset_name(ds: xr.Dataset) -> str:
    """``<source>__<product>__<start>_<end>`` with UTC timestamps, e.g. igs-gim__final__20150317T0000Z_20150317T2300Z."""

    def stamp(value: Any) -> str:
        return str(np.datetime_as_string(value, unit="m")).replace("-", "").replace(":", "") + "Z"

    return f"{ds.attrs['source']}__{ds.attrs['product']}__{stamp(ds['time'].values[0])}_{stamp(ds['time'].values[-1])}"


def write_unified(
    ds: xr.Dataset,
    processed_dir: Path | str,
    *,
    event_id: str | None = None,
    fmt: Format = "netcdf",
    ranges: Ranges = DEFAULT_RANGES,
) -> WrittenDataset:
    """Validate and store ``ds`` as ``<processed_dir>/<event|adhoc>/<name>.nc|.zarr`` plus a report.

    Raises :class:`SchemaError` before touching the disk if the dataset is invalid.
    """
    validate_or_raise(ds, ranges)
    folder = Path(processed_dir) / (event_id or "adhoc")
    folder.mkdir(parents=True, exist_ok=True)
    base = dataset_name(ds)
    path = folder / (base + (".zarr" if fmt == "zarr" else ".nc"))

    tmp = folder / f".tmp-{os.getpid()}-{path.name}"
    try:
        if fmt == "zarr":
            ds.to_zarr(tmp, mode="w", consolidated=False)
        else:
            encoding = {
                v: {"zlib": True, "complevel": 4, "dtype": "float32", "_FillValue": np.nan}
                for v in ds.data_vars
            }
            ds.to_netcdf(tmp, encoding=encoding)
        if path.is_dir():
            shutil.rmtree(path)
        os.replace(tmp, path)
    finally:
        if tmp.is_dir():
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            tmp.unlink(missing_ok=True)

    report = make_report(ds, event_id, path)
    report_json = folder / f"{base}.report.json"
    report_md = folder / f"{base}.report.md"
    report_json.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
    report_md.write_text(report.to_markdown(), encoding="utf-8")
    return WrittenDataset(path, report_json, report_md, report)


def read_unified(path: Path | str, ranges: Ranges = DEFAULT_RANGES) -> xr.Dataset:
    """Open a stored dataset (NetCDF or Zarr) and validate it again."""
    path = Path(path)
    ds = xr.open_zarr(path, consolidated=False) if path.suffix == ".zarr" else xr.open_dataset(path)
    ds = ds.load()
    validate_or_raise(ds, ranges)
    return ds


# -- raw archive -> processed dataset --------------------------------------------------------------

_ADAPTERS: dict[str, Callable[[], SourceAdapter]] = {}


def register_adapter(source: str, factory: Callable[[], SourceAdapter]) -> None:
    """Make a source's adapter available to :func:`build_event_dataset` and the ``build-dataset`` command."""
    _ADAPTERS[source] = factory


def available_adapters() -> list[str]:
    return sorted(_ADAPTERS)


def build_event_dataset(
    archive: RawArchive,
    source: str,
    days: list[date],
    processed_dir: Path | str,
    *,
    event_id: str | None = None,
    product: str | None = None,
    fmt: Format = "netcdf",
    adapter: SourceAdapter | None = None,
) -> WrittenDataset:
    """Read the archived raw files of ``source`` for ``days`` with its adapter and write the unified dataset."""
    if adapter is None:
        try:
            adapter = _ADAPTERS[source]()
        except KeyError:
            known = ", ".join(available_adapters()) or "none registered"
            raise KeyError(f"no adapter for source {source!r}; available: {known}") from None
    wanted = {d.isoformat() for d in days}
    entries = [
        e
        for e in archive.entries()
        if e.source == source and e.date in wanted and (product is None or e.product == product)
    ]
    if not entries:
        raise FileNotFoundError(
            f"no archived {source} files for {sorted(wanted)}; run `ionolander ingest` first"
        )
    paths = [archive.root / e.path for e in sorted(entries, key=lambda e: (e.date, e.filename))]
    kwargs = {"archive": archive} if "archive" in _read_params(adapter) else {}
    ds = adapter.read(paths, **kwargs)
    return write_unified(ds, processed_dir, event_id=event_id, fmt=fmt)


def _read_params(adapter: SourceAdapter) -> set[str]:
    import inspect

    return set(inspect.signature(adapter.read).parameters)
