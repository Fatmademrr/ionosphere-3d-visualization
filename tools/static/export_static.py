"""Export the catalogued datasets as static files, so the client runs without the back end.

The client's static data mode (``VITE_DATA_MODE=static``, see frontend/src/api/staticApi.ts) reads
these files instead of calling the REST API. Everything the API would compute per request (profiles,
time series, difference maps, slant TEC) is computed in the browser from the exported fields, with
the same formulas.

Layout written to ``--out`` (default ``frontend/public/static-data``):

    manifest.json                       health, compute info, events, dataset list, export settings
    <dataset>/detail.json               GET /api/datasets/<id> (times thinned to --step)
    <dataset>/timeline.json             GET /api/datasets/<id>/timeline (thinned)
    <dataset>/maps.bin.gz               uint16 fields [var][epoch][lat][lon], 65535 = no data
    <dataset>/volume.bin.gz             uint8 log10(Ne) volume [epoch][alt][lat][lon] at --lod

Each map variable is quantized linearly between its own minimum and maximum over the dataset
(65534 levels); the ranges are in detail.json under ``static``.

Usage (after ``ionolander demo --all`` or ``ionolander process ...``):

    IONOLANDER_DATA_DIR=... python tools/static/export_static.py --step 4 --lod 1
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from ionolander.api.app import create_app
from ionolander.api.data import ProductCache, downsample_volume

MAP_VARS = [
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
]
NODATA = 65535


def quantize(stack: np.ndarray) -> tuple[np.ndarray, float, float]:
    finite = stack[np.isfinite(stack)]
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
    if hi <= lo:
        hi = lo + 1.0
    q = np.full(stack.shape, NODATA, dtype=np.uint16)
    ok = np.isfinite(stack)
    q[ok] = np.round((stack[ok] - lo) / (hi - lo) * (NODATA - 1)).astype(np.uint16)
    return q, lo, hi


def write_gz(path: Path, data: bytes) -> int:
    path.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
    return path.stat().st_size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("frontend/public/static-data"))
    parser.add_argument(
        "--step", type=int, default=4, help="keep every n-th epoch (4 = hourly)"
    )
    parser.add_argument(
        "--lod", type=int, default=1, help="volume level of detail (0 = full)"
    )
    args = parser.parse_args()

    cache = ProductCache()
    client = TestClient(create_app(cache))
    get = lambda path: client.get(path).raise_for_status().json()

    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)

    datasets = get("/api/datasets")
    events = get("/api/events")
    health = get("/api/health")
    compute = get("/api/compute")
    total = 0
    exported = []
    for entry in datasets:
        did = entry["id"]
        p = cache.get(did)
        keep = np.arange(0, p.times.size, args.step)
        detail = get(f"/api/datasets/{did}")
        timeline = get(f"/api/datasets/{did}/timeline")

        stacks = []
        ranges = {}
        for var in MAP_VARS:
            if var not in p.ds:
                continue
            q, lo, hi = quantize(np.asarray(p.full(var), dtype=np.float64)[keep])
            stacks.append(q)
            ranges[var] = {"min": lo, "max": hi}
        product = np.asarray(p.full("product_vtec"), dtype=np.float64)[:, keep]
        for n, source in enumerate(p.sources):
            q, lo, hi = quantize(product[n])
            stacks.append(q)
            ranges[f"product:{source}"] = {"min": lo, "max": hi}

        vols = [downsample_volume(p.volume(int(k)), args.lod) for k in keep]
        vshape = list(vols[0].shape)

        folder = args.out / did
        folder.mkdir()
        size = write_gz(
            folder / "maps.bin.gz", np.stack(stacks).astype("<u2").tobytes()
        )
        size += write_gz(
            folder / "volume.bin.gz", np.stack(vols).astype(np.uint8).tobytes()
        )

        step_min = float(entry["time_step_minutes"]) * args.step
        for obj in (entry, detail):
            obj["n_epochs"] = int(keep.size)
            obj["time_step_minutes"] = step_min
        detail["times"] = [detail["times"][int(k)] for k in keep]
        for key, values in timeline.items():
            timeline[key] = [values[int(k)] for k in keep]
        detail["static"] = {
            "vars": list(ranges),
            "ranges": ranges,
            "shape": [int(keep.size), int(p.lat.size), int(p.lon.size)],
            "volume_shape": vshape,
            "volume_lod": args.lod,
            "log_range": list(p.log_range),
            "units": {
                v: str(p.ds[v].attrs.get("units", "")) for v in MAP_VARS if v in p.ds
            },
            "attribution_note": "Static export of the processed product (thinned to every "
            f"{args.step}th epoch, volume level of detail {args.lod}).",
        }
        (folder / "detail.json").write_text(json.dumps(detail))
        (folder / "timeline.json").write_text(json.dumps(timeline))
        total += size
        exported.append(did)
        print(
            f"{did}: {keep.size} epochs, {len(stacks)} fields, volume {vshape}, {size / 1e6:.1f} MB"
        )

    health.update(
        {"device": "static", "data_dir": "static-data", "readonly": True, "hint": None}
    )
    manifest = {
        "health": health,
        "compute": compute,
        "events": events,
        "datasets": [d for d in datasets if d["id"] in exported],
        "export": {"step": args.step, "lod": args.lod, "map_vars": MAP_VARS},
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest))
    print(f"total {total / 1e6:.1f} MB -> {args.out}")


if __name__ == "__main__":
    main()
