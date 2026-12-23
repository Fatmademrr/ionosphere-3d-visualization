"""Bring a unified dataset onto the common grid (S4, issue #30): space first, then time.

Horizontal: every native epoch is resampled on the GPU (:func:`ionolander.compute.ops.resample`):
bilinear when the source is about as coarse as the grid or coarser, an area-weighted mean of
the source cells when the source is clearly finer (e.g. MAPGPS 1 x 1 degree onto 2.5 x 5).
Global products whose coverage stops short of the poles get the flagged polar-cap fill, so a
constant field stays constant everywhere, poles included. Cells without data stay NaN.

Time: sources coarser than the grid step are interpolated between their two neighbouring maps
with the IONEX rotation correction (the Sun-fixed pattern moves 15 degrees per hour), up to
``max_gap_hours`` apart; sources finer than the step are averaged over each step window.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import xarray as xr

from ionolander.compute import ops
from ionolander.ingest.adapter import SIGMA_VAR, VTEC_VAR
from ionolander.processing.config import FLAG_FULL, FLAG_TIME_INTERPOLATED
from ionolander.processing.grid import GridSpec


@dataclass
class Harmonized:
    """One product on the common grid and time axis."""

    source: str
    times: np.ndarray  # datetime64[s], the grid times
    vtec: np.ndarray  # (time, lat, lon) float32 TECU, NaN without data
    sigma: np.ndarray  # same; NaN where the product gives no uncertainty
    flag: np.ndarray  # (time, lat, lon) uint8, processing.config FLAG_* bits
    method: str
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def coverage(self) -> float:
        return float(np.isfinite(self.vtec).mean())


def _step(axis: np.ndarray) -> float:
    return float(abs(axis[1] - axis[0])) if axis.size > 1 else 360.0


def choose_method(ds: xr.Dataset, grid: GridSpec) -> str:
    """``area-mean`` when the source is clearly finer than the grid in both directions."""
    finer = (
        _step(ds["lat"].values) < 0.75 * grid.lat_step
        and _step(ds["lon"].values) < 0.75 * grid.lon_step
    )
    return "area-mean" if finer else "bilinear"


def is_global(ds: xr.Dataset) -> bool:
    lon = ds["lon"].values
    lat = ds["lat"].values
    spans_lon = lon.size > 1 and abs(_step(lon) * lon.size - 360.0) < 1e-3
    return bool(spans_lon and lat.min() <= -80.0 and lat.max() >= 80.0)


def horizontal(
    ds: xr.Dataset,
    grid: GridSpec,
    *,
    method: str = "auto",
    min_weight: float = 0.5,
    pole_fill: bool | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, str]:
    """Resample every epoch of ``ds`` onto the grid: (vtec, sigma, flag, method), native times."""
    method = choose_method(ds, grid) if method == "auto" else method
    pole_fill = is_global(ds) if pole_fill is None else pole_fill
    vtec = ds[VTEC_VAR].values
    sigma = ds[SIGMA_VAR].values if SIGMA_VAR in ds else None
    shape = (vtec.shape[0], *grid.horizontal_shape)
    out_v = np.empty(shape, np.float32)
    out_s = np.empty(shape, np.float32)
    out_f = np.empty(shape, np.uint8)
    for k in range(vtec.shape[0]):
        r = ops.resample(
            vtec[k],
            None if sigma is None else sigma[k],
            ds["lat"].values,
            ds["lon"].values,
            grid.lat,
            grid.lon,
            method=method,
            min_weight=min_weight,
            pole_fill=pole_fill,
        )
        out_v[k], out_s[k], out_f[k] = r.value, r.sigma, r.flag
    return out_v, out_s, out_f, method


def _cadence_hours(times: np.ndarray) -> float:
    if times.size < 2:
        return 24.0
    return float(np.median(np.diff(times).astype("timedelta64[s]").astype(float))) / 3600.0


def temporal(
    times_native: np.ndarray,
    vtec: np.ndarray,
    sigma: np.ndarray,
    flag: np.ndarray,
    grid: GridSpec,
    times: np.ndarray,
    *,
    max_gap_hours: float = 3.0,
    rotate: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Maps at ``times`` from maps at ``times_native`` (both datetime64, sorted)."""
    src = times_native.astype("datetime64[s]")
    dst = times.astype("datetime64[s]")
    shape = (dst.size, *vtec.shape[1:])
    out_v = np.full(shape, np.nan, np.float32)
    out_s = np.full(shape, np.nan, np.float32)
    out_f = np.zeros(shape, np.uint8)
    step_h = grid.time_step_minutes / 60.0
    cadence = _cadence_hours(src)

    if cadence < 0.75 * step_h:  # finer than the grid: average each step window
        half = np.timedelta64(round(step_h * 1800), "s")
        for k, t in enumerate(dst):
            sel = (src >= t - half) & (src < t + half)
            if not sel.any():
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                out_v[k] = np.nanmean(vtec[sel], axis=0)
                out_s[k] = np.sqrt(np.nanmean(sigma[sel].astype(np.float64) ** 2, axis=0))
            valid = np.isfinite(out_v[k])
            out_f[k] = np.where(valid, np.bitwise_or.reduce(flag[sel], axis=0) | FLAG_FULL, 0)
        return out_v, out_s, out_f

    hour = np.timedelta64(3600, "s")
    for k, t in enumerate(dst):
        j = int(np.searchsorted(src, t, side="right")) - 1  # last native epoch <= t
        if j >= 0 and src[j] == t:
            out_v[k], out_s[k], out_f[k] = vtec[j], sigma[j], flag[j]
            continue
        if j < 0 or j + 1 >= src.size:
            continue
        ta, tb = src[j], src[j + 1]
        if (tb - ta) / hour > max_gap_hours:
            continue
        w = float((t - ta) / (tb - ta))
        dt_a, dt_b = float((t - ta) / hour), float((t - tb) / hour)
        out_v[k] = ops.time_interp(
            vtec[j], vtec[j + 1], grid.lon, w, dt_a_hours=dt_a, dt_b_hours=dt_b, rotate=rotate
        )
        out_s[k] = ops.time_interp(
            sigma[j], sigma[j + 1], grid.lon, w, dt_a_hours=dt_a, dt_b_hours=dt_b, rotate=rotate
        )
        valid = np.isfinite(out_v[k])
        out_f[k] = np.where(valid, (flag[j] | flag[j + 1]) | FLAG_TIME_INTERPOLATED, 0)
    return out_v, out_s, out_f


def harmonize(
    ds: xr.Dataset,
    grid: GridSpec,
    times: np.ndarray,
    *,
    method: str = "auto",
    min_weight: float = 0.5,
    max_gap_hours: float = 3.0,
) -> Harmonized:
    """A unified dataset on the common grid at ``times``."""
    v, s, f, used = horizontal(ds, grid, method=method, min_weight=min_weight)
    tv, ts, tf = temporal(ds["time"].values, v, s, f, grid, times, max_gap_hours=max_gap_hours)
    return Harmonized(
        source=str(ds.attrs.get("source", "unknown")),
        times=times.astype("datetime64[s]"),
        vtec=tv,
        sigma=ts,
        flag=tf,
        method=used,
        attrs=dict(ds.attrs),
    )
