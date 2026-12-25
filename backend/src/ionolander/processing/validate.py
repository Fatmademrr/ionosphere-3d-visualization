"""Validation of a processed dataset against the measurable requirements (docs/requirements/requirements.md).

Three groups of checks, each tied to a requirement where one exists:

* **Volume consistency (NFR-1).** The stored 8-bit volume is decoded and integrated over altitude
  on the compute device (``dequantize_log`` and ``column_derived`` kernels); the result must match
  the VTEC the volume was built from (``vtec_volume``) to a relative RMS of at most 5 %. This is the
  proposal's "VTEC consistency" success criterion, measured on what the client actually receives.
* **Product agreement (no limit, reported).** Each product against the reference product on the
  cells where both have data: median bias, RMSE before and after removing the bias, and the share
  of cells where the bias-corrected product lies inside the merged 1-sigma band.
* **API latency (NFR-3, NFR-4).** Loading one epoch's volume (cold, through the full HTTP stack of
  the app in-process, gzip included) within 2 s, and a profile query within 300 ms. In-process
  timings leave out the network, so they are a lower bound for a remote client.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import xarray as xr

from ionolander.compute import ops

VTEC_REL_RMS_LIMIT = 0.05  # NFR-1
EPOCH_LOAD_LIMIT_S = 2.0  # NFR-3
PROFILE_LIMIT_S = 0.3  # NFR-4
MIN_VTEC_TECU = 1.0  # cells below this are left out of relative errors (division by ~0)


@dataclass
class Check:
    requirement: str
    name: str
    value: float
    limit: float
    unit: str
    passed: bool
    note: str = ""


@dataclass
class Report:
    dataset_id: str
    device: str
    epochs_checked: int
    checks: list[Check] = field(default_factory=list)
    consistency: dict[str, Any] = field(default_factory=dict)
    products: list[dict[str, Any]] = field(default_factory=list)
    latency: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def to_json(self) -> dict[str, Any]:
        out = asdict(self)
        out["passed"] = self.passed
        return out


def _epochs(n: int, max_epochs: int | None) -> list[int]:
    if not max_epochs or max_epochs >= n:
        return list(range(n))
    return sorted({round(i) for i in np.linspace(0, n - 1, max_epochs)})


def volume_consistency(ds: xr.Dataset, epochs: list[int]) -> dict[str, Any]:
    """Relative error of the decoded, integrated volume against ``vtec_volume`` (NFR-1)."""
    attrs = ds["ne_q8"].attrs
    log_range = (
        float(attrs.get("log_min", ops.LOG_RANGE[0])),
        float(attrs.get("log_max", ops.LOG_RANGE[1])),
    )
    alt = ds["alt"].values.astype(np.float32)
    sq = 0.0
    n = 0
    worst = 0.0
    abs_err = 0.0
    hmf2_err: list[float] = []
    for t in epochs:
        q = np.asarray(ds["ne_q8"].isel(time=t).values)
        ne = ops.dequantize_log(q, 8, log_range)
        col = ops.column_derived(ne, alt)
        integrated = np.asarray(col["vtec"], dtype=np.float64)
        target = np.asarray(ds["vtec_volume"].isel(time=t).values, dtype=np.float64)
        ok = np.isfinite(target) & np.isfinite(integrated) & (target >= MIN_VTEC_TECU)
        rel = (integrated[ok] - target[ok]) / target[ok]
        sq += float(np.sum(rel**2))
        n += int(ok.sum())
        worst = max(worst, float(np.max(np.abs(rel))) if rel.size else 0.0)
        abs_err += float(np.sum(np.abs(integrated[ok] - target[ok])))
        peak = np.asarray(col["hmf2"], dtype=np.float64)
        bg = np.asarray(ds["hmf2"].isel(time=t).values, dtype=np.float64)
        both = np.isfinite(peak) & np.isfinite(bg)
        hmf2_err.append(float(np.median(np.abs(peak[both] - bg[both]))) if both.any() else 0.0)
    return {
        "cells": n,
        "rel_rms": float(np.sqrt(sq / n)) if n else float("nan"),
        "rel_max": worst,
        "mean_abs_tecu": abs_err / n if n else float("nan"),
        "hmf2_median_abs_km": float(np.median(hmf2_err)) if hmf2_err else float("nan"),
        "alt_step_km": float(alt[1] - alt[0]) if alt.size > 1 else float("nan"),
        "log_range": list(log_range),
    }


def product_agreement(ds: xr.Dataset) -> list[dict[str, Any]]:
    """Each product against the reference product (bias, RMSE) and against the merged 1-sigma band."""
    if "product_vtec" not in ds:
        return []
    sources = [str(s) for s in ds["source"].values]
    reference = str(ds.attrs.get("reference", sources[0]))
    bias = json.loads(ds.attrs.get("bias", "{}"))
    products = np.asarray(ds["product_vtec"].values, dtype=np.float64)
    merged = np.asarray(ds["vtec"].values, dtype=np.float64)
    sigma = np.asarray(ds["vtec_sigma"].values, dtype=np.float64)
    ref = products[sources.index(reference)] if reference in sources else None
    rows = []
    for i, source in enumerate(sources):
        p = products[i]
        b = float(bias.get(source, 0.0))
        row: dict[str, Any] = {"source": source, "reference": source == reference, "bias_tecu": b}
        if ref is not None and source != reference:
            both = np.isfinite(p) & np.isfinite(ref)
            d = p[both] - ref[both]
            row.update(
                cells_vs_reference=int(both.sum()),
                median_diff_tecu=float(np.median(d)) if d.size else float("nan"),
                rmse_tecu=float(np.sqrt(np.mean(d**2))) if d.size else float("nan"),
                rmse_debiased_tecu=float(np.sqrt(np.mean((d - b) ** 2)))
                if d.size
                else float("nan"),
                rel_rmse_debiased=float(np.sqrt(np.mean((d - b) ** 2)) / np.mean(ref[both]))
                if d.size
                else float("nan"),
            )
        band = np.isfinite(p) & np.isfinite(merged) & np.isfinite(sigma)
        inside = np.abs(p[band] - b - merged[band]) <= sigma[band]
        row["cells_vs_merged"] = int(band.sum())
        row["within_merged_1sigma"] = float(inside.mean()) if inside.size else float("nan")
        rows.append(row)
    return rows


def api_latency(dataset_id: str, epochs: list[int], profile_points: int = 20) -> dict[str, Any]:
    """Volume and profile timings through the app's HTTP stack, in-process (NFR-3, NFR-4)."""
    import logging
    import warnings

    with warnings.catch_warnings():  # starlette's notice about a future httpx replacement
        warnings.simplefilter("ignore")
        from fastapi.testclient import TestClient

    from ionolander.api.app import create_app

    logging.getLogger("httpx").setLevel(logging.WARNING)  # one INFO line per request otherwise

    rng = np.random.default_rng(7)
    volume_s: list[float] = []
    profile_s: list[float] = []
    with TestClient(create_app()) as client:
        base = f"/api/datasets/{dataset_id}"
        for t in epochs:
            t0 = time.perf_counter()
            r = client.get(f"{base}/volume", params={"t": t}, headers={"Accept-Encoding": "gzip"})
            volume_s.append(time.perf_counter() - t0)
            r.raise_for_status()
        for _ in range(profile_points):
            lat, lon = float(rng.uniform(-80, 80)), float(rng.uniform(-180, 180))
            t = int(rng.choice(epochs))
            t0 = time.perf_counter()
            r = client.get(f"{base}/profile", params={"lat": lat, "lon": lon, "t": t})
            profile_s.append(time.perf_counter() - t0)
            r.raise_for_status()
    return {
        "volume_cold_s": {"median": float(np.median(volume_s)), "max": float(np.max(volume_s))},
        "volume_epochs": len(volume_s),
        "profile_s": {
            "median": float(np.median(profile_s)),
            "p95": float(np.percentile(profile_s, 95)),
        },
        "profile_queries": len(profile_s),
        "note": "in-process through the full app (middleware, gzip); network time not included",
    }


def validate(
    ds: xr.Dataset,
    dataset_id: str,
    *,
    max_epochs: int | None = 24,
    latency: bool = True,
) -> Report:
    epochs = _epochs(ds.sizes["time"], max_epochs)
    report = Report(
        dataset_id=dataset_id,
        device=str(ops.describe_device().get("device")),
        epochs_checked=len(epochs),
    )
    report.consistency = volume_consistency(ds, epochs)
    rel = report.consistency["rel_rms"]
    report.checks.append(
        Check(
            "NFR-1",
            "VTEC consistency: relative RMS of the integrated volume vs its input VTEC",
            rel,
            VTEC_REL_RMS_LIMIT,
            "fraction",
            bool(np.isfinite(rel) and rel <= VTEC_REL_RMS_LIMIT),
            f"{report.consistency['cells']} columns over {len(epochs)} epochs; cells under {MIN_VTEC_TECU} TECU left out",
        )
    )
    report.products = product_agreement(ds)
    if latency:
        report.latency = api_latency(dataset_id, epochs[: min(len(epochs), 8)])
        worst = report.latency["volume_cold_s"]["max"]
        report.checks.append(
            Check(
                "NFR-3",
                "epoch loading: one volume epoch through the API (cold, worst case)",
                worst,
                EPOCH_LOAD_LIMIT_S,
                "s",
                worst <= EPOCH_LOAD_LIMIT_S,
                report.latency["note"],
            )
        )
        p95 = report.latency["profile_s"]["p95"]
        report.checks.append(
            Check(
                "NFR-4",
                "profile query through the API (95th percentile)",
                p95,
                PROFILE_LIMIT_S,
                "s",
                p95 <= PROFILE_LIMIT_S,
                report.latency["note"],
            )
        )
    return report
