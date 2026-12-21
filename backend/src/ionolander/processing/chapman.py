"""Synthetic Chapman test volumes with a known VTEC (issue #12).

The proposal's profile is

    Ne(h) = NmF2 * exp(0.5 * (1 - z - exp(-z))),   z = (h - hmF2) / H

and its integral over all heights is NmF2 * H * sqrt(2 pi e). Over a finite range [h0, h1] the
integral is exact as well (substitute t = sqrt(exp(-z) / 2)):

    NmF2 * H * sqrt(2 pi e) * (erf(sqrt(exp(-z0) / 2)) - erf(sqrt(exp(-z1) / 2)))

:func:`generate` builds NmF2, hmF2 and H fields from a seed (smooth, deterministic), computes the
volume on the GPU (kernel ``chapman_volume``) and returns it with the analytic and the numerical
VTEC of every column, so tests and benchmarks can check integration. Use :func:`write_u8` for the
8-bit binary used by the client prototypes and :func:`write_dataset` for NetCDF or Zarr.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr
from scipy import special

from ionolander.compute import ops
from ionolander.processing.grid import GridSpec

SQRT_2PI_E = float(np.sqrt(2.0 * np.pi * np.e))
KM_TO_TECU = 1.0e-13  # m^-3 * km -> TECU (1e3 m/km / 1e16 m^-2)


@dataclass(frozen=True)
class ChapmanFields:
    nmf2: np.ndarray  # (lat, lon) m^-3
    hmf2: np.ndarray  # (lat, lon) km
    scale_h: np.ndarray  # (lat, lon) km


def synthetic_fields(lat: np.ndarray, lon: np.ndarray, seed: int = 0) -> ChapmanFields:
    """Smooth, plausible peak parameters: a day side, equatorial crests, and seeded large-scale
    perturbations (low-order waves with random amplitudes and phases)."""
    rng = np.random.default_rng(seed)
    la, lo = np.meshgrid(np.deg2rad(lat), np.deg2rad(lon), indexing="ij")
    day = 0.25 + 0.75 * np.clip(np.cos(lo) * np.cos(la), 0.0, None) ** 0.8
    crests = 1.0 + 0.5 * (
        np.exp(-(((la - 0.26) / 0.17) ** 2)) + np.exp(-(((la + 0.26) / 0.17) ** 2))
    )
    waves = np.zeros_like(la)
    for m in range(1, 4):
        for n in range(1, 4):
            amp, phase_lat, phase_lon = (
                rng.uniform(0.0, 0.06),
                rng.uniform(0, 2 * np.pi),
                rng.uniform(0, 2 * np.pi),
            )
            waves += amp * np.cos(m * la + phase_lat) * np.cos(n * lo + phase_lon)
    nmf2 = 1.0e12 * day * crests * (1.0 + waves) * (0.35 + 0.65 * np.cos(la) ** 0.5)
    hmf2 = 300.0 + 50.0 * np.cos(la) ** 2 * (0.6 + 0.4 * np.cos(lo)) + 15.0 * waves / 0.18
    scale_h = 45.0 + 15.0 * np.sin(la) ** 2 + 8.0 * np.cos(lo) * np.cos(la)
    return ChapmanFields(
        nmf2.astype(np.float64), hmf2.astype(np.float64), scale_h.astype(np.float64)
    )


def analytic_vtec(
    fields: ChapmanFields, alt_min: float | None = None, alt_max: float | None = None
) -> np.ndarray:
    """Column VTEC in TECU: over [alt_min, alt_max] (exact), or over all heights when omitted."""
    nm, hm, scale = fields.nmf2, fields.hmf2, fields.scale_h
    if alt_min is None or alt_max is None:
        return np.asarray(nm * scale * SQRT_2PI_E * KM_TO_TECU)
    t0 = special.erf(np.sqrt(np.exp(-(alt_min - hm) / scale) / 2.0))
    t1 = special.erf(np.sqrt(np.exp(-(alt_max - hm) / scale) / 2.0))
    return np.asarray(nm * scale * SQRT_2PI_E * (t0 - t1) * KM_TO_TECU)


def generate(lat: np.ndarray, lon: np.ndarray, alt: np.ndarray, *, seed: int = 0) -> xr.Dataset:
    """Volume ``ne`` (alt, lat, lon) with its fields and analytic/numerical column VTEC."""
    fields = synthetic_fields(lat, lon, seed)
    ne = ops.chapman_volume(fields.nmf2, fields.hmf2, fields.scale_h, alt)
    numeric = ops.column_derived(ne, alt)["vtec"]
    exact = analytic_vtec(fields, float(alt[0]), float(alt[-1]))
    coords = {
        "alt": ("alt", np.asarray(alt, np.float64), {"units": "km"}),
        "lat": ("lat", np.asarray(lat, np.float64), {"units": "degrees_north"}),
        "lon": ("lon", np.asarray(lon, np.float64), {"units": "degrees_east"}),
    }
    two_d = ("lat", "lon")
    return xr.Dataset(
        {
            "ne": (("alt", "lat", "lon"), ne, {"units": "m-3", "long_name": "electron density"}),
            "nmf2": (two_d, fields.nmf2.astype(np.float32), {"units": "m-3"}),
            "hmf2": (two_d, fields.hmf2.astype(np.float32), {"units": "km"}),
            "scale_h": (two_d, fields.scale_h.astype(np.float32), {"units": "km"}),
            "vtec_analytic": (
                two_d,
                exact.astype(np.float32),
                {"units": "TECU", "long_name": "exact integral over the altitude range"},
            ),
            "vtec_analytic_infinite": (
                two_d,
                analytic_vtec(fields).astype(np.float32),
                {"units": "TECU", "long_name": "NmF2 * H * sqrt(2 pi e)"},
            ),
            "vtec_numeric": (
                two_d,
                numeric.astype(np.float32),
                {"units": "TECU", "long_name": "trapezoid integral of the volume"},
            ),
        },
        coords=coords,
        attrs={
            "title": "Synthetic Chapman test volume (IONOLANDER issue #12)",
            "Conventions": "CF-1.8",
            "seed": seed,
            "profile": "Ne = NmF2 exp(0.5 (1 - z - exp(-z))), z = (h - hmF2)/H",
            "volume_order": "alt,lat,lon (lon fastest)",
        },
    )


def generate_on_grid(grid: GridSpec, seed: int = 0) -> xr.Dataset:
    return generate(grid.lat, grid.lon, grid.alt, seed=seed)


def prototype_axes(size: int = 128) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Axes of the ``size``^3 prototype volume: global, 80-1000 km, periodic longitude."""
    lat = np.linspace(-90.0, 90.0, size)
    lon = -180.0 + 360.0 * np.arange(size) / size
    alt = np.linspace(80.0, 1000.0, size)
    return lat, lon, alt


def write_u8(
    ds: xr.Dataset, out: Path, log_range: tuple[float, float] = ops.LOG_RANGE
) -> dict[str, Any]:
    """Write ``<out>.raw`` (uint8 log10(Ne), order alt/lat/lon) and ``<out>.json`` metadata."""
    q = ops.quantize_log(ds["ne"].values, bits=8, log_range=log_range)
    raw = out.with_suffix(".raw")
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(np.ascontiguousarray(q).tobytes(order="C"))
    meta = {
        "name": raw.name,
        "shape": list(q.shape),
        "order": "alt,lat,lon (lon fastest)",
        "dtype": "uint8",
        "encoding": "0 = no data; 1..255 = log10(Ne/m^-3) linearly from log_min to log_max",
        "log_min": log_range[0],
        "log_max": log_range[1],
        "alt_km": [float(ds["alt"][0]), float(ds["alt"][-1])],
        "lat": [float(ds["lat"][0]), float(ds["lat"][-1])],
        "lon": [float(ds["lon"][0]), float(ds["lon"][-1])],
        "seed": int(ds.attrs.get("seed", 0)),
        "sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def write_dataset(ds: xr.Dataset, path: Path) -> Path:
    """NetCDF (``.nc``) or Zarr (``.zarr``) by suffix."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".zarr":
        ds.to_zarr(path, mode="w", consolidated=False, zarr_format=3)
    else:
        ds.to_netcdf(path, encoding={v: {"zlib": True, "complevel": 4} for v in ds.data_vars})
    return path
