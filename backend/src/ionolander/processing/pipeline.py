"""Process one event end to end (S4): products -> common grid -> merge -> 3D volume -> store.

    ionolander process --event storm-2024-05 --source igs-gim --source cod-gim
    ionolander demo --all            # synthetic products, no downloads

Stages and where they run:

=================  ===========================================  ========
stage              what                                         device
=================  ===========================================  ========
load               download if needed, read raw files           CPU
harmonize          resample every native map, interpolate time  GPU
merge              bias estimate, Eq. 5 weighted merge          GPU
drivers            Kp / F10.7 / Dst / storm age per epoch       CPU
volume             background model, Eq. 6 volume, derived     GPU
write              Zarr store and catalogue entry               CPU
=================  ===========================================  ========

The result is one Zarr store per (event, kind, grid) with the id ``<event>__<kind>__<grid>``
(``kind`` is ``observed`` for real products and ``demo`` for synthetic ones) and a catalogue entry
with the inputs, timings and the compute device.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from ionolander.compute import ops
from ionolander.events import Event, get_event
from ionolander.ingest.adapter import SourceAdapter
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.dataset import validate_or_raise
from ionolander.processing import synthetic
from ionolander.processing.config import FLAG_MODEL_FILLED, FLAG_NAMES, product_settings, raw_dir
from ionolander.processing.grid import DEFAULT_GRID, GridSpec
from ionolander.processing.harmonize import Harmonized, harmonize
from ionolander.processing.merge import MergeResult, merge
from ionolander.processing.store import (
    Catalogue,
    CatalogueEntry,
    iso,
    now_iso,
    product_path,
    relative_to_data,
    write_product,
)
from ionolander.processing.volume import (
    Drivers,
    background,
    build_epoch,
    drivers_from_daily,
    drivers_from_indices,
)

log = logging.getLogger("ionolander.processing")

KINDS = ("observed", "demo")
PRODUCT_VERSION = "1"


class ProcessingError(RuntimeError):
    """The event cannot be processed (no usable product, unknown source, ...)."""


@dataclass
class Timings:
    stages: dict[str, float] = field(default_factory=dict)

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.stages[name] = round(self.stages.get(name, 0.0) + time.perf_counter() - start, 3)

    @property
    def total(self) -> float:
        return round(sum(self.stages.values()), 3)


@dataclass
class ProcessResult:
    dataset_id: str
    path: Path
    entry: CatalogueEntry
    timings: Timings
    skipped: dict[str, str]  # source -> reason


def dataset_id(event_id: str, kind: str, grid: GridSpec) -> str:
    return f"{event_id}__{kind}__{grid.name}"


def event_times(event: Event, grid: GridSpec) -> np.ndarray:
    """Grid epochs from 00:00 UT on the first day to the last step before 24:00 UT on the last."""
    end = np.datetime64((event.end + timedelta(days=1)).isoformat(), "s") - np.timedelta64(1, "s")
    return grid.times(event.start, end.astype(object))


# -- inputs --------------------------------------------------------------------------------------------


def default_sources(event: Event) -> list[str]:
    """Sources the catalogue marks as available and ingestible for ``event``."""
    from ionolander.ingest import registry
    from ionolander.ingest.dataset import available_adapters

    registry.load_builtin_sources()  # adapters register themselves on import
    known = set(available_adapters())
    return [s for s, c in event.products.items() if c.available and c.ingestible and s in known]


def _adapter(source: str) -> SourceAdapter:
    from ionolander.ingest import dataset

    try:
        return dataset._ADAPTERS[source]()
    except KeyError:
        known = ", ".join(dataset.available_adapters())
        raise ProcessingError(f"no adapter for source {source!r}; available: {known}") from None


def load_observed(
    event: Event, sources: list[str], archive: RawArchive, *, download: bool
) -> tuple[list[xr.Dataset], dict[str, str]]:
    """Read (and if allowed download) every source; sources that fail are skipped with a reason."""
    from ionolander.ingest import registry

    registry.load_builtin_sources()
    days = event.dates()
    loaded, skipped = [], {}
    for source in sources:
        try:
            adapter = _adapter(source)
            if download:
                ds = adapter.ingest(days, archive)
            else:
                paths = adapter.archived_paths(archive, days)
                if not paths:
                    raise ProcessingError("no archived files (run without --offline to download)")
                ds = adapter.read(paths, archive=archive)
            validate_or_raise(ds)
            loaded.append(ds)
            log.info(
                "%s: %d epochs, %d x %d", source, ds.sizes["time"], ds.sizes["lat"], ds.sizes["lon"]
            )
        except Exception as exc:  # one source failing must not stop the others
            skipped[source] = f"{type(exc).__name__}: {exc}"
            log.warning("%s skipped: %s", source, skipped[source])
    return loaded, skipped


def load_drivers(
    event: Event, times: np.ndarray, archive: RawArchive | None, *, download: bool
) -> Drivers:
    """Hourly indices from the archive (downloaded if allowed), else the catalogue's daily values."""
    if archive is not None:
        from ionolander.ingest.indices import load_indices

        try:
            ds = load_indices(
                event.start - timedelta(days=1),
                event.end + timedelta(days=1),
                archive,
                download=download,
            )
            if np.isfinite(ds["kp"].values).any():
                return drivers_from_indices(ds, times)
        except Exception as exc:
            log.warning("indices unavailable (%s); using the catalogue's daily values", exc)
    return drivers_from_daily(synthetic.catalogue_daily_indices(event.id), times)


# -- dataset assembly ----------------------------------------------------------------------------------


def _inputs(datasets: list[xr.Dataset]) -> list[dict[str, Any]]:
    rows = []
    for ds in datasets:
        files = [f for f in str(ds.attrs.get("source_files", "")).split(",") if f]
        sums = [s for s in str(ds.attrs.get("source_sha256", "")).split(",") if s]
        delay = ds.attrs.get("publication_delay_hours")
        for i, name in enumerate(files):
            rows.append(
                {
                    "source": ds.attrs.get("source"),
                    "product": ds.attrs.get("product"),
                    "file": name,
                    "sha256": sums[i] if i < len(sums) else None,
                    "retrieved_at": ds.attrs.get("retrieved_at"),
                    "quality_flag": ds.attrs.get("quality_flag"),
                    "publication_delay_hours": None if delay is None else float(delay),
                }
            )
    return rows


def assemble(
    *,
    ds_id: str,
    event: Event,
    kind: str,
    grid: GridSpec,
    times: np.ndarray,
    products: list[Harmonized],
    merged: MergeResult,
    drivers: Drivers,
    epochs: list[Any],
    inputs: list[dict[str, Any]],
    device: dict[str, Any],
) -> xr.Dataset:
    t3 = ("time", "lat", "lon")
    stack = {
        name: np.stack([getattr(e, name) for e in epochs])
        for name in ("vtec", "flag", "hmf2", "scale_h", "nmf2", "fof2", "model_vtec")
    }
    ne = np.stack([e.ne_q8 for e in epochs])
    tecu = {"units": "TECU"}
    data_vars: dict[str, Any] = {
        "vtec": (
            t3,
            merged.vtec,
            {**tecu, "long_name": "merged VTEC (Eq. 5); NaN where no product has data"},
        ),
        "vtec_sigma": (
            t3,
            merged.sigma,
            {**tecu, "long_name": "1-sigma uncertainty of the merged VTEC"},
        ),
        "vtec_volume": (
            t3,
            stack["vtec"],
            {**tecu, "long_name": "VTEC the volume integrates to (merged, model where empty)"},
        ),
        "vtec_model": (
            t3,
            stack["model_vtec"].astype(np.float32),
            {**tecu, "long_name": "empirical background VTEC"},
        ),
        "flag": (
            t3,
            stack["flag"],
            {
                "long_name": "quality flag bits",
                "flag_masks": list(FLAG_NAMES),
                "flag_meanings": " ".join(FLAG_NAMES.values()),
            },
        ),
        "n_products": (
            t3,
            merged.count.astype(np.uint8),
            {"long_name": "number of products merged"},
        ),
        "product_mask": (
            t3,
            merged.mask.astype(np.uint8),
            {"long_name": "bit i set when product i (coordinate source) contributed"},
        ),
        "hmf2": (
            t3,
            stack["hmf2"].astype(np.float32),
            {"units": "km", "long_name": "F2 peak height (background)"},
        ),
        "scale_h": (
            t3,
            stack["scale_h"].astype(np.float32),
            {"units": "km", "long_name": "Chapman scale height (background)"},
        ),
        "nmf2": (t3, stack["nmf2"], {"units": "m-3", "long_name": "F2 peak density (Eq. 6)"}),
        "fof2": (t3, stack["fof2"], {"units": "MHz", "long_name": "F2 critical frequency"}),
        "product_vtec": (
            ("source", *t3),
            np.stack([p.vtec for p in products]),
            {**tecu, "long_name": "each product on the grid, before bias removal"},
        ),
        "product_flag": (
            ("source", *t3),
            np.stack([p.flag for p in products]),
            {"long_name": "harmonisation flag of each product"},
        ),
        "ne_q8": (
            ("time", "alt", "lat", "lon"),
            ne,
            {
                "long_name": "electron density, 8-bit log10 levels",
                "encoding": "0 = no data; level q in 1..255 -> log10(Ne) = log_min + (q - 1) / 254 * (log_max - log_min)",
                "log_min": ops.LOG_RANGE[0],
                "log_max": ops.LOG_RANGE[1],
            },
        ),
        "fill_ratio": (
            "time",
            np.array([e.fill_ratio for e in epochs], np.float32),
            {"long_name": "observed / model VTEC ratio used to fill gaps"},
        ),
        "kp": ("time", drivers.kp.astype(np.float32), {"long_name": "Kp index"}),
        "f107": (
            "time",
            drivers.f107.astype(np.float32),
            {"units": "sfu", "long_name": "F10.7 solar flux"},
        ),
        "dst": ("time", drivers.dst.astype(np.float32), {"units": "nT", "long_name": "Dst index"}),
        "storm_age": (
            "time",
            drivers.storm_age_hours.astype(np.float32),
            {"units": "h", "long_name": "hours since the first Kp >= 5"},
        ),
    }
    coords = {
        "time": ("time", times.astype("datetime64[ns]")),
        "lat": ("lat", grid.lat, {"units": "degrees_north"}),
        "lon": ("lon", grid.lon, {"units": "degrees_east"}),
        "alt": ("alt", grid.alt, {"units": "km"}),
        "source": ("source", np.array(merged.sources, dtype=str)),
    }
    attrs = {
        "title": f"IONOLANDER {kind} product: {event.name}",
        "Conventions": "CF-1.8",
        "dataset_id": ds_id,
        "event_id": event.id,
        "event_type": event.type,
        "pair": event.pair or "",
        "kind": kind,
        "product_version": PRODUCT_VERSION,
        "grid": json.dumps(grid.to_attrs()),
        "reference": merged.reference,
        "bias": json.dumps(merged.bias),
        "sigma_r": json.dumps(merged.sigma_r),
        "bias_overlap": json.dumps(merged.overlap),
        "methods": json.dumps({p.source: p.method for p in products}),
        "drivers_origin": drivers.origin,
        "inputs": json.dumps(inputs),
        "device": json.dumps(device),
        "created_at": now_iso(),
        "history": "ionolander.processing.pipeline",
    }
    return xr.Dataset(data_vars, coords=coords, attrs=attrs)


def _summary(
    ds: xr.Dataset, merged: MergeResult, timings: Timings, skipped: dict[str, str]
) -> dict[str, Any]:
    vtec = ds["vtec_volume"].values
    observed = np.isfinite(ds["vtec"].values)
    flag = ds["flag"].values
    return {
        "event_type": ds.attrs["event_type"],
        "pair": ds.attrs["pair"] or None,
        "vtec_max": round(float(np.nanmax(vtec)), 1),
        "vtec_mean": round(float(np.nanmean(vtec)), 2),
        "observed_fraction": round(float(observed.mean()), 4),
        "model_filled_fraction": round(float(((flag & FLAG_MODEL_FILLED) > 0).mean()), 4),
        "reference": merged.reference,
        "bias": merged.bias,
        "kp_max": round(float(np.nanmax(ds["kp"].values)), 3),
        "dst_min": round(float(np.nanmin(ds["dst"].values)), 1),
        "drivers": ds.attrs["drivers_origin"],
        "timings_s": timings.stages,
        "total_s": timings.total,
        "skipped": skipped,
        "product_settings": {s: product_settings(s).label for s in merged.sources},
    }


# -- the pipeline ----------------------------------------------------------------------------------------


def run(
    event: Event,
    datasets: list[xr.Dataset],
    *,
    kind: str,
    grid: GridSpec,
    drivers_fn: Callable[[np.ndarray], Drivers],
    catalogue: Catalogue | None = None,
    out: Path | None = None,
    skipped: dict[str, str] | None = None,
    timings: Timings | None = None,
) -> ProcessResult:
    """Harmonise, merge, build the volume and store; ``datasets`` are validated unified datasets."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    if not datasets:
        raise ProcessingError(
            f"{event.id}: no usable product" + (f" ({skipped})" if skipped else "")
        )
    timings = timings or Timings()
    skipped = dict(skipped or {})
    times = event_times(event, grid)
    ds_id = dataset_id(event.id, kind, grid)
    device = ops.describe_device()

    with timings.stage("harmonize"):
        products = [harmonize(ds, grid, times) for ds in datasets]
    for p in products:
        log.info("%s on %s: %s, coverage %.1f %%", p.source, grid.name, p.method, 100 * p.coverage)
    with timings.stage("merge"):
        merged = merge(products)
    log.info("merged %s; reference %s; bias %s", merged.sources, merged.reference, merged.bias)
    with timings.stage("drivers"):
        drivers = drivers_fn(times)
    with timings.stage("volume"):
        epochs = []
        for k in range(times.size):
            bg = background(grid, drivers, k)
            epochs.append(build_epoch(merged.vtec[k], merged.flag[k], bg, grid.alt))
    with timings.stage("write"):
        result = assemble(
            ds_id=ds_id,
            event=event,
            kind=kind,
            grid=grid,
            times=times,
            products=products,
            merged=merged,
            drivers=drivers,
            epochs=epochs,
            inputs=_inputs(datasets),
            device=device,
        )
        path = write_product(result, out or product_path(ds_id))
    entry = CatalogueEntry(
        id=ds_id,
        event_id=event.id,
        kind=kind,
        grid=grid.name,
        path=relative_to_data(path),
        time_start=iso(times[0]),
        time_end=iso(times[-1]),
        n_epochs=int(times.size),
        time_step_minutes=grid.time_step_minutes,
        sources=merged.sources,
        created_at=str(result.attrs["created_at"]),
        device=str(device.get("device")),
        summary=_summary(result, merged, timings, skipped),
    )
    (catalogue or Catalogue()).register(entry, _inputs(datasets))
    log.info(
        "%s: %d epochs written to %s in %.1f s (%s)",
        ds_id,
        times.size,
        path,
        timings.total,
        entry.device,
    )
    return ProcessResult(ds_id, path, entry, timings, skipped)


def process_event(
    event_id: str,
    *,
    sources: list[str] | None = None,
    grid: GridSpec = DEFAULT_GRID,
    archive_root: Path | None = None,
    download: bool = True,
    catalogue: Catalogue | None = None,
) -> ProcessResult:
    """Real products of ``event_id`` (default: every ingestible source in the catalogue)."""
    event = get_event(event_id)
    sources = sources or default_sources(event)
    if not sources:
        raise ProcessingError(f"{event_id}: no ingestible source in the catalogue; pass --source")
    archive = RawArchive(archive_root or raw_dir())
    timings = Timings()
    with timings.stage("load"):
        datasets, skipped = load_observed(event, sources, archive, download=download)
    return run(
        event,
        datasets,
        kind="observed",
        grid=grid,
        drivers_fn=lambda times: load_drivers(event, times, archive, download=download),
        catalogue=catalogue,
        skipped=skipped,
        timings=timings,
    )


def make_demo(
    event_id: str,
    *,
    grid: GridSpec = DEFAULT_GRID,
    seed: int = 0,
    archive_root: Path | None = None,
    catalogue: Catalogue | None = None,
) -> ProcessResult:
    """Synthetic products of ``event_id`` driven by its indices (archived hourly ones if present)."""
    event = get_event(event_id)
    archive = (
        RawArchive(archive_root or raw_dir()) if (archive_root or raw_dir()).exists() else None
    )
    timings = Timings()
    with timings.stage("load"):
        hourly = np.datetime64(event.start.isoformat(), "s") + np.arange(
            24 * len(event.dates())
        ) * np.timedelta64(3600, "s")
        drivers = load_drivers(event, hourly, archive, download=False)
        datasets = [synthetic.make_product(s, event, drivers, seed=seed) for s in synthetic.SOURCES]
        for ds in datasets:
            validate_or_raise(ds)
    return run(
        event,
        datasets,
        kind="demo",
        grid=grid,
        drivers_fn=lambda times: load_drivers(event, times, archive, download=False),
        catalogue=catalogue,
        timings=timings,
    )
