#!/usr/bin/env python3
"""Generate the shared synthetic electron-density volume used to benchmark every client prototype (issue C5).

All prototypes must load exactly this file so the comparison is fair and independent of real data.

Layout: ``size`` x ``size`` x ``size`` unsigned bytes, index order (altitude, latitude, longitude) with
longitude varying fastest. Altitude 80..1000 km, latitude -90..90, longitude -180..180 (periodic, so the last
longitude sample is 180 - 360/size, not 180). Values are log10(Ne) quantized to 8 bit between 1e9 and 1e12 m^-3,
the same scheme planned for the real volumes. The Ne field is a Chapman layer (peak 300 km, scale height 50 km)
modulated by a day/night bulge and an equatorial-anomaly-like latitude profile. Deterministic: no random numbers.

Usage: ``python make_synthetic_volume.py --size 128 --out volume-128`` writes ``volume-128.raw`` and
``volume-128.json`` (metadata with SHA-256 so everybody can check they use the same bytes).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

ALT_MIN_KM, ALT_MAX_KM = 80.0, 1000.0
LOG_MIN, LOG_MAX = 9.0, 12.0  # log10 of electron density in m^-3
PEAK_KM, SCALE_HEIGHT_KM = 300.0, 50.0
PEAK_DENSITY = 1.0e12


def synthetic_volume(size: int = 128) -> np.ndarray:
    """Return a ``(size, size, size)`` uint8 array ordered (altitude, latitude, longitude)."""
    if size < 8:
        raise ValueError("size must be at least 8")
    alt = np.linspace(ALT_MIN_KM, ALT_MAX_KM, size)[:, None, None]
    lat = np.deg2rad(np.linspace(-90.0, 90.0, size))[None, :, None]
    lon = np.deg2rad(-180.0 + 360.0 * np.arange(size) / size)[None, None, :]

    z = (alt - PEAK_KM) / SCALE_HEIGHT_KM
    chapman = np.exp(0.5 * (1.0 - z - np.exp(-z)))
    day_night = 0.55 + 0.45 * np.cos(lon)  # sub-solar point at lon = 0
    equatorial = (
        0.6
        + 0.4 * np.exp(-(((lat - np.deg2rad(15.0)) / 0.35) ** 2))
        + 0.4 * np.exp(-(((lat + np.deg2rad(15.0)) / 0.35) ** 2))
    )
    polar_falloff = np.cos(lat) ** 0.5
    density = PEAK_DENSITY * chapman * day_night * equatorial * polar_falloff

    scaled = (np.log10(np.maximum(density, 1.0)) - LOG_MIN) / (LOG_MAX - LOG_MIN)
    return np.round(255.0 * np.clip(scaled, 0.0, 1.0)).astype(np.uint8)


def write_volume(size: int, out: Path) -> dict:
    volume = synthetic_volume(size)
    raw = out.with_suffix(".raw")
    raw.write_bytes(volume.tobytes(order="C"))
    meta = {
        "name": raw.name,
        "size": size,
        "dtype": "uint8",
        "order": "altitude, latitude, longitude (longitude fastest)",
        "altitude_km": [ALT_MIN_KM, ALT_MAX_KM],
        "latitude_deg": [-90.0, 90.0],
        "longitude_deg": [-180.0, 180.0 - 360.0 / size],
        "value_mapping": f"log10(Ne [m^-3]) = {LOG_MIN} + {LOG_MAX - LOG_MIN} * byte / 255",
        "bytes": int(volume.nbytes),
        "sha256": hashlib.sha256(volume.tobytes()).hexdigest(),
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--out", type=Path, default=Path("volume-128"))
    args = parser.parse_args()
    meta = write_volume(args.size, args.out)
    print(
        f"wrote {args.out.with_suffix('.raw')} ({meta['bytes']} bytes, sha256 {meta['sha256'][:16]}...)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
