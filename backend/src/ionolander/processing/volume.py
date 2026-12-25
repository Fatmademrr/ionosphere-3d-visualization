"""3D electron density from the merged VTEC (proposal Eq. 6) and the derived 2D fields.

For every grid column the empirical background (kernel ``empirical_maps``: hmF2 and scale height H
driven by local time, season, F10.7, Kp and storm phase) gives the shape of a Chapman profile; the
peak density is set so that the profile integrates to the observed VTEC between the bottom and the
top of the grid:

    NmF2 = VTEC / integral(exp(0.5 (1 - z - exp(-z))) dh),   z = (h - hmF2) / H

The volume is written directly as 8-bit log10(Ne) levels by the GPU kernel. Cells where no product
has data are filled with the background VTEC scaled by the epoch's median ratio of observed to
background VTEC and flagged ``FLAG_MODEL_FILLED``, so the renderer always has a complete volume and
the client can show which parts are model.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import xarray as xr

from ionolander.compute import ops
from ionolander.processing.config import FLAG_MODEL_FILLED
from ionolander.processing.grid import GridSpec

FOF2_PER_SQRT_NE = 8.98e-6  # foF2 [MHz] = 8.98e-6 * sqrt(NmF2 [m^-3])
STORM_ONSET_KP = 5.0


@dataclass
class Drivers:
    """Space-weather drivers of the background model at every grid time."""

    times: np.ndarray  # datetime64[s]
    kp: np.ndarray
    f107: np.ndarray
    dst: np.ndarray
    storm_age_hours: np.ndarray  # hours since the first Kp >= 5 (0 before it)
    origin: str  # "indices" (hourly archive) or "catalogue" (daily values in events.yaml)


def _storm_age(times: np.ndarray, kp: np.ndarray) -> np.ndarray:
    stormy = np.flatnonzero(np.nan_to_num(kp) >= STORM_ONSET_KP)
    if stormy.size == 0:
        return np.zeros(times.size, dtype=np.float64)
    onset = times[stormy[0]]
    age = (times - onset).astype("timedelta64[s]").astype(float) / 3600.0
    return np.asarray(np.maximum(age, 0.0), dtype=np.float64)


def drivers_from_indices(indices: xr.Dataset, times: np.ndarray) -> Drivers:
    """Hourly index values (``ionolander.ingest.indices``) at the grid times."""
    hourly = indices["time"].values.astype("datetime64[s]")
    t = times.astype("datetime64[s]")
    idx = np.clip(np.searchsorted(hourly, t, side="right") - 1, 0, hourly.size - 1)

    def pick(name: str, default: float) -> np.ndarray:
        values = indices[name].values.astype(np.float64)[idx]
        if np.isnan(values).all():
            return np.full(t.size, default)
        filled = np.where(np.isnan(values), np.nanmedian(values), values)
        return np.asarray(filled)

    kp = pick("kp", 2.0)
    return Drivers(t, kp, pick("f107", 120.0), pick("dst", 0.0), _storm_age(t, kp), "indices")


def drivers_from_daily(daily: dict[date, dict[str, Any]], times: np.ndarray) -> Drivers:
    """Daily ``kp_max``/``f107``/``dst_min`` (events.yaml) spread over each day."""
    t = times.astype("datetime64[s]")
    days = t.astype("datetime64[D]").astype(object)

    def value(day: date, key: str, default: float) -> float:
        """The day's value, else the nearest day's that has one, else ``default``."""
        known = [d for d in daily if daily[d].get(key) is not None]
        if not known:
            return default
        return float(daily[min(known, key=lambda d: (abs((d - day).days), d))][key])

    kp = np.array([value(d, "kp_max", 2.0) for d in days])
    f107 = np.array([value(d, "f107", 120.0) for d in days])
    dst = np.array([value(d, "dst_min", 0.0) for d in days])
    return Drivers(t, kp, f107, dst, _storm_age(t, kp), "catalogue")


def background(grid: GridSpec, drivers: Drivers, k: int) -> ops.EmpiricalMaps:
    t = drivers.times[k]
    day_start = t.astype("datetime64[D]")
    ut = float((t - day_start).astype("timedelta64[s]").astype(float)) / 3600.0
    doy = float((day_start - day_start.astype("datetime64[Y]")).astype(int)) + 1.0
    return ops.empirical_maps(
        grid.lat,
        grid.lon,
        ut_hours=ut,
        day_of_year=doy,
        f107=float(drivers.f107[k]),
        kp=float(drivers.kp[k]),
        storm_age_hours=float(drivers.storm_age_hours[k]),
    )


@dataclass
class VolumeEpoch:
    ne_q8: np.ndarray  # (alt, lat, lon) uint8 log10(Ne) levels
    vtec: np.ndarray  # (lat, lon) VTEC used for the volume (observed or model-filled)
    flag: np.ndarray  # merged flag with FLAG_MODEL_FILLED where the model filled the gap
    hmf2: np.ndarray
    scale_h: np.ndarray
    nmf2: np.ndarray
    fof2: np.ndarray
    model_vtec: np.ndarray  # background VTEC (unscaled)
    fill_ratio: float


def fill_gaps(
    vtec: np.ndarray, model: np.ndarray, flag: np.ndarray
) -> tuple[np.ndarray, np.ndarray, float]:
    valid = np.isfinite(vtec)
    ratio = 1.0
    if valid.sum() >= 20:
        ratio = float(np.clip(np.median(vtec[valid] / np.maximum(model[valid], 0.1)), 0.3, 3.0))
    filled = np.where(valid, vtec, model * ratio).astype(np.float32)
    new_flag = np.where(valid, flag, flag | FLAG_MODEL_FILLED).astype(np.uint8)
    return filled, new_flag, ratio


def build_epoch(
    vtec: np.ndarray,
    flag: np.ndarray,
    bg: ops.EmpiricalMaps,
    alt: np.ndarray,
    *,
    log_range: tuple[float, float] = ops.LOG_RANGE,
) -> VolumeEpoch:
    filled, new_flag, ratio = fill_gaps(vtec, bg.vtec, flag)
    q = ops.profile_volume(filled, bg.hmf2, bg.scale_h, alt, bits=8, log_range=log_range).ne
    nmf2 = ops.profile_volume(filled, bg.hmf2, bg.scale_h, alt).nmf2
    assert nmf2 is not None
    return VolumeEpoch(
        ne_q8=q,
        vtec=filled,
        flag=new_flag,
        hmf2=bg.hmf2,
        scale_h=bg.scale_h,
        nmf2=nmf2.astype(np.float32),
        fof2=(FOF2_PER_SQRT_NE * np.sqrt(np.maximum(nmf2, 0.0))).astype(np.float32),
        model_vtec=bg.vtec,
        fill_ratio=ratio,
    )
