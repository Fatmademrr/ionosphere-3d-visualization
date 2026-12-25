"""Synthetic VTEC products for the demo mode: the whole system runs without downloads.

Two made-up products observe the same "truth" for an event, so the merge, the bias estimate and the
gap filling have something real to do:

* ``synthetic-gim``: global 2.5 x 5 degree maps every 2 hours (IONEX-like layout, latitudes
  -87.5..87.5, so the polar caps are filled by the harmonisation), white noise and an RMS map
  (sigma = 0.8 + 6 % of VTEC), values rounded to 0.1 TECU.
* ``synthetic-dense``: 1 x 1 degree maps every 15 minutes, only over land-like areas (a few
  ellipses roughly where receiver networks are dense), a +1 TECU bias and smaller noise.

The truth is the empirical model of the kernel ``empirical_maps`` driven by the event's indices
(Kp, F10.7, storm age), modulated by a seeded drifting perturbation, large-scale travelling
ionospheric disturbances (stronger with Kp) and, during storms, a storm-enhanced density plume in
the American afternoon sector. Every dataset is labelled ``quality_flag = synthetic``; none of it is
a measurement.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr
import yaml

from ionolander.compute import ops
from ionolander.events import Event, catalogue_path
from ionolander.ingest.adapter import Provenance, unified_dataset
from ionolander.processing.store import now_iso
from ionolander.processing.volume import Drivers

SOURCES = ("synthetic-gim", "synthetic-dense")

# Land-like ellipses: (centre lat, centre lon, half-height deg, half-width deg)
_LAND = (
    (45.0, -100.0, 20.0, 30.0),  # North America
    (62.0, -120.0, 10.0, 25.0),
    (-15.0, -60.0, 22.0, 15.0),  # South America
    (50.0, 15.0, 13.0, 25.0),  # Europe
    (5.0, 20.0, 25.0, 20.0),  # Africa
    (45.0, 90.0, 20.0, 45.0),  # Asia
    (25.0, 78.0, 10.0, 10.0),  # India
    (36.0, 138.0, 7.0, 6.0),  # Japan
    (-25.0, 134.0, 12.0, 17.0),  # Australia
)


@dataclass(frozen=True)
class SyntheticSpec:
    source: str
    lat: np.ndarray
    lon: np.ndarray
    cadence_minutes: int
    noise_tecu: float
    bias_tecu: float
    land_only: bool
    title: str


def spec(source: str) -> SyntheticSpec:
    if source == "synthetic-gim":
        return SyntheticSpec(
            source,
            np.arange(-87.5, 87.5 + 1e-6, 2.5),
            np.arange(-180.0, 180.0, 5.0),
            120,
            1.0,
            0.0,
            False,
            "Synthetic global ionosphere map (demo, not a measurement)",
        )
    if source == "synthetic-dense":
        return SyntheticSpec(
            source,
            np.arange(-89.5, 90.0, 1.0),
            np.arange(-179.5, 180.0, 1.0),
            15,
            0.7,
            1.0,
            True,
            "Synthetic dense-network VTEC (demo, not a measurement)",
        )
    raise KeyError(f"unknown synthetic source {source!r}; known: {', '.join(SOURCES)}")


def land_mask(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    la, lo = np.meshgrid(lat, lon, indexing="ij")
    mask = np.zeros(la.shape, bool)
    for clat, clon, dlat, dlon in _LAND:
        dl = (lo - clon + 180.0) % 360.0 - 180.0
        mask |= ((la - clat) / dlat) ** 2 + (dl / dlon) ** 2 <= 1.0
    return mask


def _ut_doy(t: np.datetime64) -> tuple[float, float]:
    day = t.astype("datetime64[D]")
    ut = float((t - day).astype("timedelta64[s]").astype(float)) / 3600.0
    doy = float((day - day.astype("datetime64[Y]")).astype(int)) + 1.0
    return ut, doy


def truth_map(
    lat: np.ndarray, lon: np.ndarray, t: np.datetime64, drivers: Drivers, k: int, seed: int
) -> np.ndarray:
    """The synthetic "true" VTEC at epoch ``t`` (driver index ``k``)."""
    ut, doy = _ut_doy(t)
    kp = float(drivers.kp[k])
    age = float(drivers.storm_age_hours[k])
    model = ops.empirical_maps(
        lat,
        lon,
        ut_hours=ut,
        day_of_year=doy,
        f107=float(drivers.f107[k]),
        kp=kp,
        storm_age_hours=age,
    ).vtec.astype(np.float64)
    la, lo = np.meshgrid(np.deg2rad(lat), np.deg2rad(lon), indexing="ij")
    hours = ut + 24.0 * (doy - 1.0)

    rng = np.random.default_rng(seed)
    pert = np.zeros_like(la)
    for m in (1, 2, 3):
        amp, phase, drift = (
            rng.uniform(0.02, 0.05),
            rng.uniform(0, 2 * np.pi),
            rng.uniform(-0.3, 0.3),
        )
        pert += (
            amp * np.sin(m * (lo + np.deg2rad(15.0 * ut)) + phase + drift * hours) * np.cos(la) ** m
        )
    # Large-scale TIDs: equatorward waves from both auroral ovals, ~700 m/s, period ~1.5 h.
    colat = np.abs(np.rad2deg(la))
    tid = np.cos(2.0 * np.pi * (colat / 15.0 + hours / 1.5)) * np.exp(
        -(((colat - 50.0) / 18.0) ** 2)
    )
    pert += 0.02 * (1.0 + kp) / 3.0 * tid
    vtec = model * (1.0 + pert)

    if kp >= 5.0 and 1.0 <= age <= 36.0:
        # Storm-enhanced density plume: a ridge from the US mid-latitudes towards the pole at ~16 LT.
        plume_lon = np.deg2rad(((16.0 - ut) * 15.0 + 180.0) % 360.0 - 180.0)
        dl = np.angle(np.exp(1j * (lo - plume_lon)))
        along = np.exp(-(((np.rad2deg(la) - 50.0) / 12.0) ** 2))
        across = np.exp(-((np.rad2deg(dl) / 9.0) ** 2))
        strength = min((kp - 4.0) / 5.0, 1.0) * np.exp(-age / 24.0)
        vtec += 35.0 * strength * along * across
    return np.asarray(np.maximum(vtec, 0.5))


def make_product(source: str, event: Event, drivers: Drivers, *, seed: int = 0) -> xr.Dataset:
    """A validated unified dataset of a synthetic product over the event's days."""
    s = spec(source)
    step = np.timedelta64(s.cadence_minutes * 60, "s")
    t0 = np.datetime64(event.start.isoformat(), "s")
    t1 = np.datetime64(event.end.isoformat(), "s") + np.timedelta64(1, "D")
    times = t0 + step * np.arange(int((t1 - t0) // step) + 1)
    driver_times = drivers.times.astype("datetime64[s]")
    rng = np.random.default_rng(seed + (17 if s.land_only else 0))
    mask = land_mask(s.lat, s.lon) if s.land_only else None

    vtec = np.empty((times.size, s.lat.size, s.lon.size), np.float32)
    sigma = np.empty_like(vtec)
    for i, t in enumerate(times):
        k = int(
            np.clip(np.searchsorted(driver_times, t, side="right") - 1, 0, driver_times.size - 1)
        )
        truth = truth_map(s.lat, s.lon, t, drivers, k, seed)
        observed = truth + s.bias_tecu + rng.normal(0.0, s.noise_tecu, truth.shape)
        observed = np.maximum(observed, 0.0)
        rms = 0.8 + 0.06 * truth if not s.land_only else 0.6 + 0.03 * truth
        if not s.land_only:
            observed = np.round(observed, 1)
        if mask is not None:
            observed = np.where(mask, observed, np.nan)
            rms = np.where(mask, rms, np.nan)
        vtec[i], sigma[i] = observed, rms

    provenance = Provenance(
        source=source,
        product="demo",
        retrieved_at=now_iso(),
        source_files=(f"generated:{source}:{event.id}:seed={seed}",),
        source_sha256=(hashlib.sha256(vtec.tobytes()).hexdigest(),),  # of the generated maps
        quality_flag="synthetic",
        version="1",
        access_notes="Generated by ionolander.processing.synthetic; not a measurement.",
        licence="CC0 (synthetic)",
    )
    ds = unified_dataset(times, s.lat, s.lon, vtec, sigma, title=s.title, provenance=provenance)
    ds.attrs["event_id"] = event.id
    ds.attrs["seed"] = seed
    return ds


def catalogue_daily_indices(event_id: str, path: Path | None = None) -> dict[date, dict[str, Any]]:
    """The daily ``indices.days`` summary of an event in events.yaml (Kp max, F10.7, Dst min, Ap)."""
    raw = yaml.safe_load((path or catalogue_path()).read_text(encoding="utf-8"))
    for item in raw.get("events", []):
        if item.get("id") == event_id:
            days = (item.get("indices") or {}).get("days") or {}
            return {
                d if isinstance(d, date) else date.fromisoformat(str(d)): dict(v)
                for d, v in days.items()
            }
    raise KeyError(f"unknown event {event_id!r}")
