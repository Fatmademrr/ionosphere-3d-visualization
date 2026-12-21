"""Synthetic Chapman test-volume generator (issue C1, #12).

Builds a deterministic 3D electron-density volume Ne(lat, lon, alt) from Chapman layers whose peak density
NmF2, peak height hmF2 and scale height H vary with latitude and longitude. Because every column is an exact
Chapman layer, the true VTEC of every column is known analytically (:mod:`ionolander.processing.chapman`),
so later steps (S4 profile scaling, S6 rendering, S7 consistency checks) can be tested against it.

The volume is synthetic: it is shaped like the ionosphere (day/night asymmetry, equatorial anomaly crests,
higher and thicker layers at low latitudes) but it is not data and must never be presented as such.

Outputs
-------
* :func:`to_dataset` - an ``xarray.Dataset`` with ``ne(lat, lon, alt)``, the parameter fields and the
  analytic VTEC; :func:`write_netcdf` and :func:`write_zarr` store it.
* :func:`write_raw` - log-scaled, 8-bit quantized ``.raw`` bytes plus a ``.json`` description, in the same
  layout as ``tools/bench/make_synthetic_volume.py`` (altitude, latitude, longitude; longitude fastest),
  so the client prototypes can load either file.

Command line: ``ionolander synthetic --size 128 --out data/synthetic/volume-128`` (see ``--help``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import xarray as xr

from ionolander.processing.chapman import (
    chapman_profile,
    chapman_vtec_tecu,
    chapman_vtec_tecu_between,
    numerical_vtec_tecu,
)

FloatArray = npt.NDArray[np.float64]

ALT_MIN_KM = 80.0
ALT_MAX_KM = 1000.0
LOG10_MIN = 9.0  # 8-bit mapping range of log10(Ne [m^-3]); matches the S2 benchmark volume
LOG10_MAX = 12.0
DEFAULT_SEED = 0
GENERATOR = "ionolander.processing.synthetic"


@dataclass(frozen=True)
class ChapmanFields:
    """Horizontal Chapman parameter fields on a ``(lat, lon)`` grid."""

    lat: FloatArray
    lon: FloatArray
    nmf2: FloatArray  # m^-3, shape (lat, lon)
    hmf2_km: FloatArray  # km, shape (lat, lon)
    scale_height_km: FloatArray  # km, shape (lat, lon)
    seed: int | None = None

    def __post_init__(self) -> None:
        shape = (self.lat.size, self.lon.size)
        for name in ("nmf2", "hmf2_km", "scale_height_km"):
            if getattr(self, name).shape != shape:
                raise ValueError(f"{name} must have shape {shape}, got {getattr(self, name).shape}")
        if np.any(self.nmf2 <= 0) or np.any(self.scale_height_km <= 0):
            raise ValueError("nmf2 and scale_height_km must be positive")


# --- axes ------------------------------------------------------------------------------------


def cube_axes(size: int = 128) -> tuple[FloatArray, FloatArray, FloatArray]:
    """``(lat, lon, alt)`` axes of a ``size**3`` cube, as used for the client prototype comparison.

    Latitude -90..90 inclusive, longitude -180..180 periodic (no duplicated column), altitude 80..1000 km.
    """
    if size < 8:
        raise ValueError("size must be at least 8")
    lat = np.linspace(-90.0, 90.0, size)
    lon = -180.0 + 360.0 * np.arange(size) / size
    alt = np.linspace(ALT_MIN_KM, ALT_MAX_KM, size)
    return lat, lon, alt


def grid_axes(grid: Any) -> tuple[FloatArray, FloatArray, FloatArray]:
    """``(lat, lon, alt)`` axes of a :class:`ionolander.processing.grid.GridSpec`."""
    return (
        np.asarray(grid.lat, dtype=np.float64),
        np.asarray(grid.lon, dtype=np.float64),
        np.asarray(grid.alt, dtype=np.float64),
    )


# --- parameter fields ------------------------------------------------------------------------


def default_fields(
    lat: npt.ArrayLike,
    lon: npt.ArrayLike,
    seed: int | None = DEFAULT_SEED,
    noise: float = 0.05,
) -> ChapmanFields:
    """Ionosphere-like parameter fields; deterministic for a given ``seed``.

    * NmF2: 1e12 m^-3 at the sub-solar longitude (0 deg), lower on the night side, with two equatorial
      anomaly crests at +-15 deg latitude and lower values towards the poles.
    * hmF2: 350 km at the equator, 250 km at the poles.
    * H: 60 km at the equator, 40 km at the poles.

    ``noise`` is the relative standard deviation of a seeded random perturbation of NmF2 (0 disables it;
    ``seed=None`` also disables it, giving the smooth fields only).
    """
    lat = np.asarray(lat, dtype=np.float64)
    lon = np.asarray(lon, dtype=np.float64)
    phi = np.deg2rad(lat)[:, None]
    lam = np.deg2rad(lon)[None, :]

    day_night = 0.55 + 0.45 * np.cos(lam)
    crests = (
        0.6
        + 0.4 * np.exp(-(((phi - np.deg2rad(15.0)) / 0.35) ** 2))
        + 0.4 * np.exp(-(((phi + np.deg2rad(15.0)) / 0.35) ** 2))
    )
    polar = 0.3 + 0.7 * np.cos(phi)  # stays positive at the poles
    nmf2 = 1.0e12 * day_night * crests * polar / 1.4  # crests peak at 1.4

    if seed is not None and noise > 0:
        rng = np.random.default_rng(seed)
        nmf2 = nmf2 * np.exp(noise * rng.standard_normal(nmf2.shape))

    cos2 = np.cos(phi) ** 2 * np.ones_like(lam)
    hmf2 = 250.0 + 100.0 * cos2
    scale_height = 40.0 + 20.0 * cos2
    return ChapmanFields(lat, lon, nmf2, hmf2, scale_height, seed)


# --- volume and dataset ----------------------------------------------------------------------


def chapman_volume(fields: ChapmanFields, alt: npt.ArrayLike) -> FloatArray:
    """Electron density ``Ne`` in m^-3, shape ``(lat, lon, alt)``."""
    alt = np.asarray(alt, dtype=np.float64)
    return chapman_profile(
        alt[None, None, :],
        fields.nmf2[:, :, None],
        fields.hmf2_km[:, :, None],
        fields.scale_height_km[:, :, None],
    )


def to_dataset(fields: ChapmanFields, alt: npt.ArrayLike) -> xr.Dataset:
    """The synthetic volume with its parameters and analytic VTEC, with CF-style attributes."""
    alt = np.asarray(alt, dtype=np.float64)
    ne = chapman_volume(fields, alt)
    vtec_exact = chapman_vtec_tecu_between(
        fields.nmf2, fields.hmf2_km, fields.scale_height_km, float(alt[0]), float(alt[-1])
    )
    vtec_inf = chapman_vtec_tecu(fields.nmf2, fields.scale_height_km)
    horizontal = ("lat", "lon")
    ds = xr.Dataset(
        data_vars={
            "ne": (
                ("lat", "lon", "alt"),
                ne,
                {"long_name": "electron density", "units": "m-3"},
            ),
            "nmf2": (horizontal, fields.nmf2, {"long_name": "F2 peak density", "units": "m-3"}),
            "hmf2": (horizontal, fields.hmf2_km, {"long_name": "F2 peak height", "units": "km"}),
            "scale_height": (
                horizontal,
                fields.scale_height_km,
                {"long_name": "Chapman scale height", "units": "km"},
            ),
            "vtec_analytic": (
                horizontal,
                vtec_exact,
                {
                    "long_name": "exact VTEC of each column between the lowest and highest altitude",
                    "units": "TECU",
                },
            ),
            "vtec_analytic_inf": (
                horizontal,
                vtec_inf,
                {
                    "long_name": "VTEC of each column over all heights, NmF2 * H * sqrt(2*pi*e)",
                    "units": "TECU",
                },
            ),
        },
        coords={
            "lat": ("lat", fields.lat, {"standard_name": "latitude", "units": "degrees_north"}),
            "lon": ("lon", fields.lon, {"standard_name": "longitude", "units": "degrees_east"}),
            "alt": ("alt", alt, {"long_name": "altitude", "units": "km", "positive": "up"}),
        },
        attrs={
            "title": "IONOLANDER synthetic Chapman test volume",
            "comment": "Synthetic test data, not an observation or a model of a real event.",
            "profile": "Ne(h) = NmF2 * exp(0.5 * (1 - z - exp(-z))), z = (h - hmF2) / H",
            "generator": GENERATOR,
            "seed": -1 if fields.seed is None else int(fields.seed),
            "Conventions": "CF-1.10",
        },
    )
    return ds


def synthetic_dataset(
    size: int = 128, seed: int | None = DEFAULT_SEED, grid: Any | None = None
) -> xr.Dataset:
    """Shortcut: the default fields on a ``size**3`` cube, or on ``grid`` (a ``GridSpec``) if given."""
    lat, lon, alt = grid_axes(grid) if grid is not None else cube_axes(size)
    return to_dataset(default_fields(lat, lon, seed=seed), alt)


def volume_vtec_tecu(ds: xr.Dataset) -> FloatArray:
    """Numerical (trapezoidal) VTEC of every column of ``ds["ne"]``, shape ``(lat, lon)``."""
    return numerical_vtec_tecu(ds["ne"].transpose("lat", "lon", "alt").values, ds["alt"].values)


# --- exports ---------------------------------------------------------------------------------


def quantize_log10(
    ne: npt.ArrayLike, log10_min: float = LOG10_MIN, log10_max: float = LOG10_MAX
) -> npt.NDArray[np.uint8]:
    """Map ``log10(Ne)`` linearly onto 0..255, clipping values outside ``[log10_min, log10_max]``."""
    if log10_max <= log10_min:
        raise ValueError("log10_max must be greater than log10_min")
    scaled = (np.log10(np.maximum(np.asarray(ne, dtype=np.float64), 1.0)) - log10_min) / (
        log10_max - log10_min
    )
    return np.round(255.0 * np.clip(scaled, 0.0, 1.0)).astype(np.uint8)


def dequantize_log10(
    values: npt.ArrayLike, log10_min: float = LOG10_MIN, log10_max: float = LOG10_MAX
) -> FloatArray:
    """Inverse of :func:`quantize_log10` (up to the quantization step)."""
    return np.asarray(
        10.0 ** (log10_min + (log10_max - log10_min) * np.asarray(values, dtype=np.float64) / 255.0)
    )


def write_raw(
    ds: xr.Dataset,
    out: Path,
    log10_min: float = LOG10_MIN,
    log10_max: float = LOG10_MAX,
) -> dict[str, Any]:
    """Write ``<out>.raw`` (uint8, altitude-latitude-longitude order) and ``<out>.json``; return the metadata."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    volume = quantize_log10(ds["ne"].transpose("alt", "lat", "lon").values, log10_min, log10_max)
    data = volume.tobytes(order="C")
    raw = out.with_suffix(".raw")
    raw.write_bytes(data)
    lat, lon, alt = ds["lat"].values, ds["lon"].values, ds["alt"].values
    meta: dict[str, Any] = {
        "name": raw.name,
        "shape": {"alt": int(alt.size), "lat": int(lat.size), "lon": int(lon.size)},
        "dtype": "uint8",
        "order": "altitude, latitude, longitude (longitude fastest)",
        "altitude_km": [float(alt[0]), float(alt[-1])],
        "latitude_deg": [float(lat[0]), float(lat[-1])],
        "longitude_deg": [float(lon[0]), float(lon[-1])],
        "value_mapping": f"log10(Ne [m^-3]) = {log10_min} + {log10_max - log10_min} * byte / 255",
        "log10_min": log10_min,
        "log10_max": log10_max,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "generator": GENERATOR,
        "seed": int(ds.attrs.get("seed", -1)),
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def write_netcdf(ds: xr.Dataset, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(path, engine="netcdf4")
    return path


def write_zarr(ds: xr.Dataset, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_zarr(path, mode="w", consolidated=False)  # same choice as ingest.dataset.write_unified
    return path
