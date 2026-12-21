"""The common 4D grid G = {lat_i, lon_j, h_k, t_n} that every product is resampled onto (issue #29).

Conventions (used by every processing step, the API and the client):

- latitude runs from -90 to +90 degrees *including both poles*, so each pole is one grid row
  that holds a single value;
- longitude runs from -180 (inclusive) to +180 (exclusive) degrees; +180 is the same meridian as
  -180, so there is no duplicated seam column and interpolation is periodic;
- altitude runs from ``alt_min_km`` to ``alt_max_km`` inclusive (default 80-1000 km in 10 km steps,
  93 levels, as in the proposal);
- volumes are stored as (alt, lat, lon) with longitude fastest, the order of the WebGL 3D texture;
- time is UTC on a regular ``time_step_minutes`` axis.

The grid is chosen once, by name (``2.5x5`` or ``1x1``, see :data:`PRESETS`) or with
``IONOLANDER_GRID``; :func:`configured_grid` is the only place that reads that setting.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np

EARTH_RADIUS_KM = 6371.0
ENV_VAR = "IONOLANDER_GRID"
_BYTES = {"float32": 4, "uint16": 2, "uint8": 1}


def wrap_lon(lon: Any) -> Any:
    """Map longitudes to the grid convention [-180, 180)."""
    return (np.asarray(lon, dtype=np.float64) + 180.0) % 360.0 - 180.0


def _is_multiple(total: float, step: float) -> bool:
    n = total / step
    return abs(n - round(n)) < 1e-9 and round(n) >= 1


@dataclass(frozen=True)
class GridSpec:
    """A regular global grid. Construct directly or with :func:`grid_from_name`."""

    lat_step: float = 2.5
    lon_step: float = 5.0
    alt_min_km: float = 80.0
    alt_max_km: float = 1000.0
    alt_step_km: float = 10.0
    time_step_minutes: float = 15.0

    def __post_init__(self) -> None:
        problems = []
        if not (self.lat_step > 0 and _is_multiple(180.0, self.lat_step)):
            problems.append(f"lat_step {self.lat_step} must divide 180 degrees")
        if not (self.lon_step > 0 and _is_multiple(360.0, self.lon_step)):
            problems.append(f"lon_step {self.lon_step} must divide 360 degrees")
        if not (0 <= self.alt_min_km < self.alt_max_km):
            problems.append("altitude range must satisfy 0 <= alt_min_km < alt_max_km")
        elif not (
            self.alt_step_km > 0
            and _is_multiple(self.alt_max_km - self.alt_min_km, self.alt_step_km)
        ):
            problems.append(f"alt_step_km {self.alt_step_km} must divide the altitude range")
        if not self.time_step_minutes > 0:
            problems.append("time_step_minutes must be positive")
        if problems:
            raise ValueError("invalid grid: " + "; ".join(problems))

    # -- axes ----------------------------------------------------------------------------------------

    @property
    def name(self) -> str:
        """Short horizontal name, e.g. ``2.5x5`` (used in dataset and LOD names)."""
        return f"{self.lat_step:g}x{self.lon_step:g}"

    @property
    def nlat(self) -> int:
        return round(180.0 / self.lat_step) + 1

    @property
    def nlon(self) -> int:
        return round(360.0 / self.lon_step)

    @property
    def nalt(self) -> int:
        return round((self.alt_max_km - self.alt_min_km) / self.alt_step_km) + 1

    @property
    def lat(self) -> np.ndarray:
        """Latitudes from -90 to +90 inclusive (both poles are grid rows)."""
        return np.linspace(-90.0, 90.0, self.nlat)

    @property
    def lon(self) -> np.ndarray:
        """Longitudes in [-180, 180): +180 is the same meridian as -180 (no duplicated column)."""
        return -180.0 + self.lon_step * np.arange(self.nlon)

    @property
    def alt(self) -> np.ndarray:
        """Altitudes in km, bottom to top."""
        return self.alt_min_km + self.alt_step_km * np.arange(self.nalt)

    @property
    def horizontal_shape(self) -> tuple[int, int]:
        return (self.nlat, self.nlon)

    @property
    def volume_shape(self) -> tuple[int, int, int]:
        """Shape of one epoch's volume: (alt, lat, lon), longitude fastest."""
        return (self.nalt, self.nlat, self.nlon)

    @property
    def n_columns(self) -> int:
        return self.nlat * self.nlon

    @property
    def voxels_per_epoch(self) -> int:
        return self.nalt * self.n_columns

    def times(self, start: Any, end: Any) -> np.ndarray:
        """UTC epochs from ``start`` to ``end`` inclusive, ``time_step_minutes`` apart."""
        t0 = np.datetime64(_naive(start), "s")
        t1 = np.datetime64(_naive(end), "s")
        if t1 < t0:
            raise ValueError("end is before start")
        step = np.timedelta64(round(self.time_step_minutes * 60), "s")
        n = int((t1 - t0) // step) + 1
        return t0 + step * np.arange(n)

    # -- areas ---------------------------------------------------------------------------------------

    def cell_area_km2(self) -> np.ndarray:
        """Area of each grid cell in km^2, shape (lat, lon); the cells tile the sphere exactly.

        A cell spans half a step on each side of its node; the pole rows are polar caps of half a
        latitude step. The areas sum to 4 pi R^2.
        """
        lat = self.lat
        hi = np.deg2rad(np.minimum(lat + self.lat_step / 2, 90.0))
        lo = np.deg2rad(np.maximum(lat - self.lat_step / 2, -90.0))
        band = EARTH_RADIUS_KM**2 * np.deg2rad(self.lon_step) * (np.sin(hi) - np.sin(lo))
        return np.repeat(band[:, None], self.nlon, axis=1)

    def area_weights(self) -> np.ndarray:
        """Normalised area weights (lat, lon) summing to 1: the cos(latitude) weighting of the grid."""
        area = self.cell_area_km2()
        return np.asarray(area / area.sum())

    def area_mean(self, field: Any) -> float:
        """Area-weighted mean of a (lat, lon) field, ignoring NaN cells."""
        values = np.asarray(field, dtype=np.float64)
        weights = self.area_weights()
        ok = np.isfinite(values)
        if not ok.any():
            return float("nan")
        return float(np.sum(weights[ok] * values[ok]) / np.sum(weights[ok]))

    # -- sizes ---------------------------------------------------------------------------------------

    def bytes_per_epoch(self, dtype: str = "uint8") -> int:
        """Size of one epoch's Ne volume (uncompressed)."""
        return self.voxels_per_epoch * _BYTES[dtype]

    def memory_estimate(self, epochs_per_day: int | None = None) -> dict[str, Any]:
        """Voxel counts and uncompressed sizes per epoch and per day (see docs/architecture.md)."""
        per_day = epochs_per_day or round(24 * 60 / self.time_step_minutes)
        return {
            "grid": self.name,
            "shape": list(self.volume_shape),
            "voxels_per_epoch": self.voxels_per_epoch,
            "epochs_per_day": per_day,
            "mib_per_epoch": {k: round(self.bytes_per_epoch(k) / 2**20, 2) for k in _BYTES},
            "mib_per_day": {k: round(per_day * self.bytes_per_epoch(k) / 2**20, 1) for k in _BYTES},
        }

    # -- (de)serialisation ---------------------------------------------------------------------------

    def to_attrs(self) -> dict[str, float | str]:
        attrs: dict[str, float | str] = {f"grid_{k}": v for k, v in asdict(self).items()}
        attrs["grid_name"] = self.name
        return attrs

    @classmethod
    def from_attrs(cls, attrs: dict[str, Any]) -> GridSpec:
        fields = cls.__dataclass_fields__
        return cls(**{k: float(attrs[f"grid_{k}"]) for k in fields if f"grid_{k}" in attrs})

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            **asdict(self),
            "nlat": self.nlat,
            "nlon": self.nlon,
            "nalt": self.nalt,
            "lat_range": [-90.0, 90.0],
            "lon_range": [-180.0, 180.0 - self.lon_step],
            "volume_order": "alt,lat,lon (lon fastest)",
            **self.memory_estimate(),
        }


def _naive(value: Any) -> Any:
    """datetime64 has no time zones: convert aware datetimes to naive UTC."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


#: The two candidate resolutions of the proposal.
PRESETS: dict[str, GridSpec] = {
    "2.5x5": GridSpec(lat_step=2.5, lon_step=5.0),
    "1x1": GridSpec(lat_step=1.0, lon_step=1.0),
}
DEFAULT_GRID_NAME = "2.5x5"
DEFAULT_GRID = PRESETS[DEFAULT_GRID_NAME]

_NAME = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*$")


def grid_from_name(name: str, **overrides: float) -> GridSpec:
    """``2.5x5``, ``1x1`` or any ``<lat_step>x<lon_step>``; keyword overrides set the other fields."""
    match = _NAME.match(name)
    if not match:
        raise ValueError(f"grid name must look like '2.5x5' or '1x1', got {name!r}")
    base = PRESETS.get(f"{float(match[1]):g}x{float(match[2]):g}")
    params = asdict(base) if base else {"lat_step": float(match[1]), "lon_step": float(match[2])}
    params.update(overrides)
    return GridSpec(**params)


def configured_grid() -> GridSpec:
    """The grid selected by ``IONOLANDER_GRID`` (default ``2.5x5``)."""
    return grid_from_name(os.environ.get(ENV_VAR, DEFAULT_GRID_NAME))
