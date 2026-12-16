"""REST API for the browser client (S5). Everything lives under ``/api``; see docs/api.md.

    ionolander serve            # http://127.0.0.1:8000/api/health, client at / when built

The API only reads processed products (``ionolander demo`` / ``ionolander process``); the one write
endpoint, ``POST /api/demo``, builds demo datasets and can be disabled with IONOLANDER_READONLY=1.
Heavy work runs on the compute device: slant TEC and sky maps call the ``slant_tec`` kernel.
"""

from __future__ import annotations

import io
import json
import logging
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ionolander import __version__
from ionolander.api.data import (
    MAP_VARIABLES,
    BadRequest,
    NotFound,
    Product,
    ProductCache,
    _clean,
    downsample_volume,
    etag,
    gzip_bytes,
    iso,
    lod_shape,
)
from ionolander.compute import ops
from ionolander.processing.config import data_dir, product_settings, raw_dir

log = logging.getLogger("ionolander.api")

ENV_CORS = "IONOLANDER_CORS_ORIGINS"
ENV_READONLY = "IONOLANDER_READONLY"
ENV_FRONTEND = "IONOLANDER_FRONTEND_DIST"
DEFAULT_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173"
)
VOLUME_HEADERS = [
    "ETag",
    "X-Volume-Shape",
    "X-Volume-Order",
    "X-Log-Range",
    "X-Time",
    "X-Epoch",
    "X-Axes",
    "X-Map-Info",
]


def frontend_dist() -> Path | None:
    explicit = os.environ.get(ENV_FRONTEND)
    path = Path(explicit) if explicit else Path(__file__).resolve().parents[4] / "frontend" / "dist"
    return path if (path / "index.html").is_file() else None


def _float_list(value: str, name: str) -> np.ndarray:
    try:
        return np.array([float(v) for v in value.split(",") if v.strip()], dtype=np.float64)
    except ValueError as exc:
        raise BadRequest(f"{name} must be a comma-separated list of numbers") from exc


def _attribution(sources: list[str]) -> list[str]:
    """One "source: attribution (licence)" line per source, for exported files."""
    from ionolander.ingest import dataset, registry

    registry.load_builtin_sources()
    lines = []
    for name in sources:
        if name.startswith("synthetic"):
            lines.append(f"{name}: IONOLANDER demo data from an empirical model, not observations")
        elif name in dataset._ADAPTERS:
            adapter = dataset._ADAPTERS[name]()
            lines.append(f"{name}: {adapter.attribution} ({adapter.licence})")
        else:
            lines.append(name)
    return lines


def _pair_product(cache: ProductCache, product: Product, explicit: str | None) -> Product:
    """The dataset to compare with: an explicit id, or the paired event's dataset of the same kind and grid
    (observed is never silently compared with demo data)."""
    if explicit and explicit != "pair":
        return cache.get(explicit)
    pair = product.ds.attrs.get("pair") or ""
    if not pair:
        raise NotFound(f"{product.entry.id} has no paired event to compare with")
    candidate = f"{pair}__{product.entry.kind}__{product.entry.grid}"
    if cache.catalogue.get(candidate) is None:
        how = "demo --event" if product.entry.kind == "demo" else "process --event"
        raise NotFound(
            f"no {product.entry.kind} dataset of the paired event {pair} on grid {product.entry.grid}; run `ionolander {how} {pair}`"
        )
    return cache.get(candidate)


def _same_time_of_day(product: Product, k: int, other: Product) -> int:
    """Epoch of ``other`` at the same UT, on its first day plus the same day offset if it has it."""
    offset = product.times[k] - product.times[0]
    day = np.timedelta64(86400, "s")
    days_other = max(
        1, int(np.ceil((other.times[-1] - other.times[0] + np.timedelta64(1, "s")) / day))
    )
    wanted = other.times[0] + (offset % (day * days_other))
    return int(np.argmin(np.abs((other.times - wanted).astype(np.int64))))


def create_app(cache: ProductCache | None = None) -> FastAPI:
    cache = cache or ProductCache()
    app = FastAPI(
        title="IONOLANDER API",
        version=__version__,
        description="Global 3D/4D ionosphere: processed VTEC, electron density volumes and derived products.",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    origins = [o.strip() for o in os.environ.get(ENV_CORS, DEFAULT_ORIGINS).split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
        expose_headers=VOLUME_HEADERS,
    )
    app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=5)
    app.state.cache = cache

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc.args[0] if exc.args else exc)}, status_code=404)

    @app.exception_handler(BadRequest)
    async def _bad_request(_: Request, exc: BadRequest) -> JSONResponse:
        return JSONResponse({"detail": str(exc.args[0] if exc.args else exc)}, status_code=400)

    # -- system ------------------------------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        entries = cache.catalogue.entries()
        return {
            "status": "ok",
            "version": __version__,
            "device": ops.describe_device()["device"],
            "datasets": len(entries),
            "data_dir": str(data_dir().resolve()),
            "readonly": os.environ.get(ENV_READONLY) == "1",
            "hint": None
            if entries
            else "no processed datasets: run `ionolander demo --all` or POST /api/demo",
        }

    @app.get("/api/compute")
    def compute(
        bench: bool = False, repeats: Annotated[int, Query(ge=1, le=20)] = 3
    ) -> dict[str, Any]:
        info = ops.describe_device()
        if bench:
            info["benchmark"] = ops.benchmark(repeats=repeats)
        return info

    @app.get("/api/grid")
    def grid() -> dict[str, Any]:
        from ionolander.processing.grid import PRESETS, configured_grid

        return {
            "configured": configured_grid().name,
            "presets": {k: g.describe() for k, g in PRESETS.items()},
        }

    @app.get("/api/sources")
    def sources() -> list[dict[str, Any]]:
        from ionolander.ingest import dataset, registry

        registry.load_builtin_sources()
        downloaders = set(registry.available_sources())
        out = []
        for name in dataset.available_adapters():
            adapter = dataset._ADAPTERS[name]()
            settings = product_settings(name)
            out.append(
                {
                    "name": name,
                    "title": adapter.title,
                    "products": list(adapter.products),
                    "cadence_minutes": adapter.cadence_minutes,
                    "typical_delay_hours": adapter.typical_delay_hours,
                    "licence": adapter.licence,
                    "attribution": adapter.attribution,
                    "download": name in downloaders,
                    "merge": {
                        "sigma_r": settings.sigma_r,
                        "default_sigma": settings.default_sigma,
                        "priority": settings.priority,
                    },
                }
            )
        return out

    # -- events and indices -----------------------------------------------------------------------------------

    def _event_json(
        event: Any, daily: dict[date, dict[str, Any]], datasets: list[str]
    ) -> dict[str, Any]:
        return {
            "id": event.id,
            "name": event.name,
            "type": event.type,
            "start": event.start.isoformat(),
            "end": event.end.isoformat(),
            "pair": event.pair,
            "notes": event.notes,
            "indices": {d.isoformat(): v for d, v in sorted(daily.items())},
            "products": {
                s: {"available": c.available, "ingestible": c.ingestible, "note": c.note}
                for s, c in event.products.items()
            },
            "datasets": datasets,
        }

    @app.get("/api/events")
    def events() -> list[dict[str, Any]]:
        from ionolander.events import load_catalogue
        from ionolander.processing.synthetic import catalogue_daily_indices

        entries = cache.catalogue.entries()
        out = []
        for event in sorted(load_catalogue().values(), key=lambda e: (e.start, e.id)):
            ids = [e.id for e in entries if e.event_id == event.id]
            out.append(_event_json(event, catalogue_daily_indices(event.id), ids))
        return out

    @app.get("/api/events/{event_id}")
    def event(event_id: str) -> dict[str, Any]:
        from ionolander.events import get_event
        from ionolander.processing.synthetic import catalogue_daily_indices

        try:
            ev = get_event(event_id)
        except KeyError as exc:
            raise NotFound(exc.args[0]) from None
        return _event_json(
            ev, catalogue_daily_indices(event_id), [e.id for e in cache.catalogue.entries(event_id)]
        )

    @app.get("/api/indices")
    def indices(
        event: str | None = None, start: date | None = None, end: date | None = None
    ) -> dict[str, Any]:
        """Hourly Kp, ap, F10.7 and Dst from the raw archive (never downloads)."""
        from ionolander.events import get_event
        from ionolander.ingest.archive import RawArchive
        from ionolander.ingest.indices import load_indices

        if event:
            try:
                ev = get_event(event)
            except KeyError as exc:
                raise NotFound(exc.args[0]) from None
            start, end = ev.start - timedelta(days=1), ev.end + timedelta(days=1)
        if start is None:
            raise BadRequest("give event or start (and end)")
        end = end or start
        if (end - start).days > 62:
            raise BadRequest("at most 62 days per request")
        if not raw_dir().exists():
            raise NotFound("no raw archive; run `ionolander indices --event <id>` first")
        ds = load_indices(start, end, RawArchive(raw_dir()), download=False)
        if not any(np.isfinite(ds[v].values).any() for v in ("kp", "ap", "f107", "dst")):
            raise NotFound(
                f"no archived indices for {start} .. {end}; run `ionolander indices --start {start} --end {end}`"
            )
        return {
            "time": [iso(t) for t in ds["time"].values],
            **{v: _clean(ds[v].values, 3) for v in ("kp", "ap", "f107", "dst")},
            "licence": ds.attrs.get("licence"),
        }

    # -- datasets ---------------------------------------------------------------------------------------------

    @app.get("/api/datasets")
    def datasets(event: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
        return [
            e.to_json() for e in cache.catalogue.entries(event) if kind is None or e.kind == kind
        ]

    @app.get("/api/datasets/{dataset_id}")
    def dataset(dataset_id: str) -> dict[str, Any]:
        product = cache.get(dataset_id)
        return {**product.describe(), "inputs": cache.catalogue.inputs(dataset_id)}

    @app.get("/api/datasets/{dataset_id}/timeline")
    def timeline(dataset_id: str) -> dict[str, Any]:
        """Per-epoch global numbers for the timeline: area-mean and max VTEC, observed share, drivers."""
        p = cache.get(dataset_id)
        vtec = p.full("vtec_volume")
        observed = np.isfinite(p.full("vtec"))
        weights = p.grid.area_weights()
        return {
            "time": [iso(t) for t in p.times],
            "vtec_mean": _clean(np.einsum("tij,ij->t", np.nan_to_num(vtec), weights), 2),
            "vtec_max": _clean(np.nanmax(vtec, axis=(1, 2)), 1),
            "observed": _clean(np.einsum("tij,ij->t", observed.astype(np.float64), weights), 4),
            **{
                v: _clean(p.ds[v].values, 3)
                for v in ("kp", "f107", "dst", "storm_age", "fill_ratio")
            },
        }

    @app.get("/api/datasets/{dataset_id}/volume")
    def volume(
        request: Request,
        dataset_id: str,
        t: str | None = None,
        lod: Annotated[int, Query(ge=0, le=3)] = 0,
    ) -> Response:
        """One epoch of the 8-bit log10(Ne) volume: raw bytes, order alt/lat/lon (lon fastest)."""
        p = cache.get(dataset_id)
        k = p.time_index(t)
        tag = etag(dataset_id, p.entry.created_at, k, lod)
        q_shape = lod_shape((p.alt.size, p.lat.size, p.lon.size), lod)
        axes = {
            "alt": [float(p.alt[0]), float(p.alt[-1])],
            "lat": [float(p.lat[0]), float(p.lat[-1])],
            "lon": [float(p.lon[0]), float(p.lon[0] + (p.lon[1] - p.lon[0]) * p.lon.size)],
            "lon_periodic": True,
        }
        headers = {
            "ETag": tag,
            "Cache-Control": "public, max-age=86400",
            "X-Volume-Shape": ",".join(map(str, q_shape)),
            "X-Volume-Order": "alt,lat,lon",
            "X-Log-Range": f"{p.log_range[0]:g},{p.log_range[1]:g}",
            "X-Time": iso(p.times[k]),
            "X-Epoch": str(k),
            "X-Axes": json.dumps(axes),
        }
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers=headers)
        raw = cache.cached_bytes(
            (dataset_id, p.entry.created_at, str(k), str(lod)),
            lambda: downsample_volume(p.volume(k), lod).tobytes(),
        )
        if "gzip" in request.headers.get("accept-encoding", ""):
            body = cache.cached_bytes(
                (dataset_id, p.entry.created_at, str(k), str(lod), "gz"), lambda: gzip_bytes(raw)
            )
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
            return Response(body, media_type="application/octet-stream", headers=headers)
        return Response(raw, media_type="application/octet-stream", headers=headers)

    def _map_values(
        p: Product, var: str, k: int, delta: str | None, mode: str
    ) -> tuple[np.ndarray, dict[str, Any]]:
        values = p.map(var, k).astype(np.float64)
        meta: dict[str, Any] = {}
        if delta:
            if var in ("flag", "n_products"):
                raise BadRequest(f"no difference map for {var}")
            other = _pair_product(cache, p, delta)
            if other.lat.size != p.lat.size or other.lon.size != p.lon.size:
                raise BadRequest(f"{other.entry.id} is on a different grid")
            kq = _same_time_of_day(p, k, other)
            ref = other.map(var, kq).astype(np.float64)
            with np.errstate(divide="ignore", invalid="ignore"):
                values = (
                    values - ref
                    if mode == "abs"
                    else 100.0 * (values - ref) / np.where(ref > 0, ref, np.nan)
                )
            meta = {
                "reference_dataset": other.entry.id,
                "reference_time": iso(other.times[kq]),
                "mode": mode,
            }
        return values, meta

    @app.get("/api/datasets/{dataset_id}/map")
    def map_(
        dataset_id: str,
        var: str = "vtec_volume",
        t: str | None = None,
        delta: str | None = None,
        mode: str = "abs",
        format: str = "json",
    ) -> Response:
        """A 2D field at one epoch; ``delta=pair`` (or a dataset id) subtracts the quiet reference at the same UT."""
        if mode not in ("abs", "pct"):
            raise BadRequest("mode must be abs or pct")
        p = cache.get(dataset_id)
        k = p.time_index(t)
        values, meta = _map_values(p, var, k, delta, mode)
        finite = values[np.isfinite(values)]
        units = "%" if delta and mode == "pct" else str(p.ds[var].attrs.get("units", ""))
        info = {
            "dataset": dataset_id,
            "var": var,
            "units": units,
            "time": iso(p.times[k]),
            "epoch": k,
            "shape": list(values.shape),
            "lat": {"start": float(p.lat[0]), "step": float(p.lat[1] - p.lat[0])},
            "lon": {"start": float(p.lon[0]), "step": float(p.lon[1] - p.lon[0])},
            "min": float(finite.min()) if finite.size else None,
            "max": float(finite.max()) if finite.size else None,
            **meta,
        }
        if format == "f32":
            headers = {
                "X-Map-Info": json.dumps(info),
                "Access-Control-Expose-Headers": "X-Map-Info",
            }
            return Response(
                values.astype("<f4").tobytes(),
                media_type="application/octet-stream",
                headers=headers,
            )
        if format == "csv":
            buf = io.StringIO()
            buf.write(f"# {var} [{units}] at {info['time']} from {dataset_id}\n")
            buf.write(
                f"# sources: {', '.join(p.sources)}; reference {p.ds.attrs.get('reference', '')}\n"
            )
            for line in _attribution(p.sources):
                buf.write(f"# attribution: {line}\n")
            buf.write(
                "# note: hmF2, NmF2, foF2 and the 3D density are a model-based estimate (Chapman "
                "profile scaled to the observed VTEC), not a tomographic reconstruction\n"
            )
            buf.write("lat,lon,value\n")
            for i, la in enumerate(p.lat):
                for j, lo in enumerate(p.lon):
                    v = values[i, j]
                    buf.write(f"{la:g},{lo:g},{'' if not np.isfinite(v) else f'{v:.4g}'}\n")
            name = f"{dataset_id}_{var}_{info['time'].replace(':', '')}.csv"
            return Response(
                buf.getvalue(),
                media_type="text/csv",
                headers={"Content-Disposition": f'attachment; filename="{name}"'},
            )
        if format != "json":
            raise BadRequest("format must be json, f32 or csv")
        return JSONResponse({**info, "values": _clean(values, 3)})

    @app.get("/api/datasets/{dataset_id}/profile")
    def profile(dataset_id: str, lat: float, lon: float, t: str | None = None) -> dict[str, Any]:
        """Electron density column at the nearest cell, with the column's derived values."""
        p = cache.get(dataset_id)
        k = p.time_index(t)
        i, j = p.cell(lat, lon)
        ne = p.profile(k, i, j)
        out: dict[str, Any] = {
            "dataset": dataset_id,
            "time": iso(p.times[k]),
            "epoch": k,
            "lat": float(p.lat[i]),
            "lon": float(p.lon[j]),
            "alt": _clean(p.alt, 1),
            "ne": [None if not np.isfinite(v) else float(f"{v:.4g}") for v in ne],
        }
        for var in (
            "vtec",
            "vtec_volume",
            "vtec_sigma",
            "vtec_model",
            "hmf2",
            "scale_h",
            "nmf2",
            "fof2",
            "flag",
            "n_products",
        ):
            v = float(p.full(var)[k, i, j])
            out[var] = (
                None if not np.isfinite(v) else round(v, 4) if var != "nmf2" else float(f"{v:.4g}")
            )
        out["products"] = {
            s: (None if not np.isfinite(x) else round(float(x), 2))
            for s, x in zip(p.sources, p.full("product_vtec")[:, k, i, j], strict=True)
        }
        return out

    @app.get("/api/datasets/{dataset_id}/series")
    def series(
        dataset_id: str,
        lat: float,
        lon: float,
        var: str = "vtec,vtec_volume,vtec_sigma,vtec_model,hmf2,fof2",
        compare: str | None = None,
    ) -> dict[str, Any]:
        """Time series at the nearest cell; ``compare=pair`` adds the quiet reference at the same UT."""
        p = cache.get(dataset_id)
        i, j = p.cell(lat, lon)
        names = [v.strip() for v in var.split(",") if v.strip()]
        for name in names:
            p.variable(name)
        out: dict[str, Any] = {
            "dataset": dataset_id,
            "lat": float(p.lat[i]),
            "lon": float(p.lon[j]),
            "time": [iso(t) for t in p.times],
            "series": {name: _clean(p.full(name)[:, i, j], 3) for name in names},
            "products": {
                s: _clean(p.full("product_vtec")[n, :, i, j], 2) for n, s in enumerate(p.sources)
            },
            "kp": _clean(p.ds["kp"].values, 3),
            "dst": _clean(p.ds["dst"].values, 1),
        }
        if compare:
            other = _pair_product(cache, p, compare)
            oi, oj = other.cell(float(p.lat[i]), float(p.lon[j]))
            idx = [_same_time_of_day(p, k, other) for k in range(p.times.size)]
            out["reference"] = {
                "dataset": other.entry.id,
                "series": {
                    name: _clean(other.full(name)[idx, oi, oj], 3)
                    for name in names
                    if name in other.ds
                },
            }
        return out

    def _slant(
        p: Product,
        k: int,
        az: np.ndarray,
        el: np.ndarray,
        *,
        lat: float,
        lon: float,
        height_km: float = 0.0,
    ) -> ops.Slant:
        return ops.slant_tec(
            az,
            el,
            station_lat=lat,
            station_lon=lon,
            station_h_km=height_km,
            nmf2=p.full("nmf2")[k],
            hmf2=p.full("hmf2")[k],
            scale_h=p.full("scale_h")[k],
            lat=p.lat,
            lon=p.lon,
        )

    @app.get("/api/datasets/{dataset_id}/slant")
    def slant(
        dataset_id: str,
        lat: float,
        lon: float,
        az: str,
        el: str,
        t: str | None = None,
        height_m: float = 0.0,
    ) -> dict[str, Any]:
        """Slant TEC from a ground station (lat, lon) along rays (az, el lists in degrees), Eqs. 1-3."""
        p = cache.get(dataset_id)
        k = p.time_index(t)
        a, e = _float_list(az, "az"), _float_list(el, "el")
        if a.size != e.size and 1 not in (a.size, e.size):
            raise BadRequest("az and el need the same length (or one value)")
        if a.size * e.size == 0 or max(a.size, e.size) > 2000:
            raise BadRequest("between 1 and 2000 rays")
        if (e <= 0).any() or (e > 90).any():
            raise BadRequest("elevations must be in (0, 90] degrees")
        s = _slant(p, k, a, e, lat=lat, lon=lon, height_km=height_m / 1000.0)
        vtec = p.full("vtec_volume")[k]
        ipp_vtec = np.array(
            [
                vtec[p.cell(float(la), float(lo))]
                for la, lo in zip(s.ipp_lat.ravel(), s.ipp_lon.ravel(), strict=True)
            ]
        )
        mapped = ipp_vtec * ops.mapping_function(np.broadcast_to(e, s.stec.shape).ravel())
        return {
            "dataset": dataset_id,
            "time": iso(p.times[k]),
            "station": {"lat": lat, "lon": lon, "height_m": height_m},
            "az": _clean(np.broadcast_to(a, s.stec.shape), 2),
            "el": _clean(np.broadcast_to(e, s.stec.shape), 2),
            "stec": _clean(s.stec, 3),
            "delay_l1_m": _clean(s.delay_l1_m, 3),
            "ipp_lat": _clean(s.ipp_lat, 3),
            "ipp_lon": _clean(s.ipp_lon, 3),
            "stec_single_layer": _clean(mapped, 3),
            "note": "stec integrates the 3D model; stec_single_layer maps the VTEC at the 450 km pierce point (Eq. 3)",
        }

    @app.get("/api/datasets/{dataset_id}/skymap")
    def skymap(
        dataset_id: str,
        lat: float,
        lon: float,
        t: str | None = None,
        el_min: Annotated[float, Query(ge=1, le=60)] = 10.0,
        az_step: Annotated[float, Query(ge=2, le=45)] = 10.0,
        el_step: Annotated[float, Query(ge=2, le=30)] = 5.0,
    ) -> dict[str, Any]:
        """Slant TEC over the whole sky above a station (polar grid of azimuth and elevation)."""
        p = cache.get(dataset_id)
        k = p.time_index(t)
        az = np.arange(0.0, 360.0, az_step)
        el = np.append(np.arange(el_min, 90.0, el_step), 90.0)
        aa, ee = np.meshgrid(az, el, indexing="ij")
        s = _slant(p, k, aa, ee, lat=lat, lon=lon)
        return {
            "dataset": dataset_id,
            "time": iso(p.times[k]),
            "station": {"lat": lat, "lon": lon},
            "az": _clean(az, 2),
            "el": _clean(el, 2),
            "stec": [_clean(row, 2) for row in s.stec],
            "delay_l1_m": [_clean(row, 3) for row in s.delay_l1_m],
            "max_stec": round(float(np.nanmax(s.stec)), 2),
        }

    # -- demo data ----------------------------------------------------------------------------------------------

    @app.post("/api/demo")
    def demo(event: str | None = None) -> dict[str, Any]:
        """Build synthetic demo datasets (one event, or all) so a fresh install has something to show."""
        if os.environ.get(ENV_READONLY) == "1":
            raise HTTPException(403, "read-only server (IONOLANDER_READONLY=1)")
        from ionolander.events import load_catalogue
        from ionolander.processing.pipeline import make_demo

        catalogue = load_catalogue()
        if event and event not in catalogue:
            raise NotFound(f"unknown event {event!r}")
        built = []
        for event_id in [event] if event else sorted(catalogue):
            result = make_demo(event_id)
            built.append({"id": result.dataset_id, "seconds": result.timings.total})
        cache.clear()
        return {"built": built}

    # -- client ---------------------------------------------------------------------------------------------------

    dist = frontend_dist()
    if dist is not None:
        app.mount("/", StaticFiles(directory=dist, html=True), name="client")
    else:

        @app.get("/", include_in_schema=False)
        def root() -> dict[str, Any]:
            return {
                "name": "IONOLANDER API",
                "docs": "/api/docs",
                "client": "not built: run `npm run build` in frontend/ (or `npm run dev` on :5173)",
                "variables": MAP_VARIABLES,
            }

    return app
