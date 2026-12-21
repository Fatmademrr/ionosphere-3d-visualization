"""Common 4D grid G = {lat_i, lon_j, h_k, t_n} shared by every processing step (issue E1, #29).

Every source product is resampled onto this grid, so it is defined in exactly one place. The default is
the proposal's coarse candidate: the whole Earth at 2.5 x 5 degrees, 80-1000 km altitude in 10 km steps
(93 levels). The finer 1 x 1 degree candidate is available as :data:`GRID_1X1`; the final resolution is
chosen after the technical investigation, so code should take a ``GridSpec`` argument instead of
hard-coding either one.

Conventions
-----------
* Latitude runs from -90 to +90 inclusive: both poles are grid rows.
* Longitude runs over -180..180 with +180 identified with -180, so there is no duplicated column
  (``lon[-1] == 180 - lon_step``). Use :func:`wrap_longitude` to bring any longitude into this range.
* Altitude is in km above the reference sphere, both ends inclusive.
* Times are UTC, as ``numpy.datetime64[ns]``.
* Array axis order is ``(time, lat, lon, alt)``, matching :attr:`GridSpec.dims`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import numpy as np
import numpy.typing as npt

EARTH_RADIUS_KM = 6371.0
"""Mean Earth radius used for cell areas (spherical Earth)."""

_TOL = 1e-9


def _whole_number_of_steps(span: float, step: float) -> int:
    """Return ``span / step`` if it is a whole number, otherwise raise ``ValueError``."""
    n = span / step
    if not math.isclose(n, round(n), rel_tol=0.0, abs_tol=1e-6):
        raise ValueError(f"step {step} does not divide the span {span} into whole steps")
    return round(n)


def wrap_longitude(lon: npt.ArrayLike) -> npt.NDArray[np.float64]:
    """Wrap longitudes in degrees into the grid convention ``[-180, 180)``.

    ``180`` maps to ``-180`` and ``190`` to ``-170``, so values on either side of the 180 degree
    meridian land next to each other on the grid.
    """
    wrapped = np.mod(np.asarray(lon, dtype=np.float64) + 180.0, 360.0) - 180.0
    # np.mod can return 360 - tiny for inputs just below a multiple of 360; fold that back too.
    return np.where(wrapped >= 180.0 - _TOL, wrapped - 360.0, wrapped)


@dataclass(frozen=True)
class GridSpec:
    """Configuration of the common grid.

    All fields have the proposal's defaults, so ``GridSpec()`` is the 2.5 x 5 degree grid. Invalid
    values (non-positive steps, steps that do not divide the range evenly) raise ``ValueError`` when
    the object is created, so a ``GridSpec`` that exists is always usable.
    """

    lat_step: float = 2.5
    lon_step: float = 5.0
    alt_min_km: float = 80.0
    alt_max_km: float = 1000.0
    alt_step_km: float = 10.0
    time_step: timedelta = field(default=timedelta(minutes=15))

    dims: ClassVar[tuple[str, str, str, str]] = ("time", "lat", "lon", "alt")

    def __post_init__(self) -> None:
        for name in ("lat_step", "lon_step", "alt_step_km"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive, got {getattr(self, name)}")
        if self.time_step <= timedelta(0):
            raise ValueError(f"time_step must be positive, got {self.time_step}")
        if self.alt_min_km < 0:
            raise ValueError(f"alt_min_km must not be negative, got {self.alt_min_km}")
        if self.alt_max_km <= self.alt_min_km:
            raise ValueError(
                f"alt_max_km ({self.alt_max_km}) must be greater than alt_min_km ({self.alt_min_km})"
            )
        _whole_number_of_steps(180.0, self.lat_step)
        _whole_number_of_steps(360.0, self.lon_step)
        _whole_number_of_steps(self.alt_max_km - self.alt_min_km, self.alt_step_km)

    # --- sizes -------------------------------------------------------------------------------

    @property
    def n_lat(self) -> int:
        return _whole_number_of_steps(180.0, self.lat_step) + 1

    @property
    def n_lon(self) -> int:
        return _whole_number_of_steps(360.0, self.lon_step)

    @property
    def n_alt(self) -> int:
        return _whole_number_of_steps(self.alt_max_km - self.alt_min_km, self.alt_step_km) + 1

    @property
    def shape(self) -> tuple[int, int, int]:
        """Shape of one epoch, ordered ``(lat, lon, alt)``."""
        return (self.n_lat, self.n_lon, self.n_alt)

    # --- coordinates -------------------------------------------------------------------------

    @property
    def lat(self) -> npt.NDArray[np.float64]:
        """Latitudes from -90 to +90 inclusive (both poles are grid rows)."""
        return np.linspace(-90.0, 90.0, self.n_lat)

    @property
    def lon(self) -> npt.NDArray[np.float64]:
        """Longitudes in -180..180, with +180 identified with -180 (no duplicated column)."""
        return -180.0 + self.lon_step * np.arange(self.n_lon)

    @property
    def alt(self) -> npt.NDArray[np.float64]:
        """Altitudes in km, ``alt_min_km`` to ``alt_max_km`` inclusive."""
        return self.alt_min_km + self.alt_step_km * np.arange(self.n_alt)

    def times(self, start: datetime, end: datetime) -> npt.NDArray[np.datetime64]:
        """Epochs from ``start`` to ``end`` (inclusive when ``end`` falls on a step), in UTC.

        Time-zone-aware datetimes are converted to UTC; naive ones are taken to be UTC already.
        """
        start_ns, end_ns = _to_utc_datetime64(start), _to_utc_datetime64(end)
        if end_ns < start_ns:
            raise ValueError(f"end ({end}) is before start ({start})")
        step = np.timedelta64(int(self.time_step.total_seconds() * 1e9), "ns")
        n = int((end_ns - start_ns) // step) + 1
        return start_ns + step * np.arange(n)

    # --- weights and areas -------------------------------------------------------------------

    def lat_weights(self) -> npt.NDArray[np.float64]:
        """``cos(lat)`` weights for area-weighted statistics, shape ``(n_lat,)``.

        The pole rows get weight 0: each pole is one point repeated ``n_lon`` times, so giving it
        weight would count it ``n_lon`` times over. Broadcast against ``(lat, lon)`` arrays with
        ``weights[:, None]``.
        """
        weights = np.cos(np.deg2rad(self.lat))
        weights[[0, -1]] = 0.0  # cos(+-90) is ~6e-17 in floating point, make it exactly zero
        return weights

    def cell_areas_km2(self) -> npt.NDArray[np.float64]:
        """Surface area of each horizontal cell in km^2, shape ``(n_lat, n_lon)``.

        Each grid point owns the band from half a step below to half a step above it (clipped at the
        poles), split evenly in longitude. The areas add up to the whole sphere, ``4 * pi * R^2``.
        """
        half = self.lat_step / 2.0
        lower = np.deg2rad(np.clip(self.lat - half, -90.0, 90.0))
        upper = np.deg2rad(np.clip(self.lat + half, -90.0, 90.0))
        band = EARTH_RADIUS_KM**2 * np.deg2rad(self.lon_step) * (np.sin(upper) - np.sin(lower))
        return np.repeat(band[:, None], self.n_lon, axis=1)

    # --- size estimates ----------------------------------------------------------------------

    def voxel_count(self, n_epochs: int = 1) -> int:
        """Number of voxels in ``n_epochs`` epochs (``n_lat * n_lon * n_alt * n_epochs``)."""
        if n_epochs < 0:
            raise ValueError(f"n_epochs must not be negative, got {n_epochs}")
        return self.n_lat * self.n_lon * self.n_alt * n_epochs

    def nbytes(self, n_epochs: int = 1, dtype: npt.DTypeLike = np.float32) -> int:
        """Memory needed for ``n_epochs`` epochs of one variable stored as ``dtype``."""
        return self.voxel_count(n_epochs) * np.dtype(dtype).itemsize

    def epochs_per_day(self) -> float:
        return timedelta(days=1) / self.time_step

    def summary(self) -> dict[str, Any]:
        """Sizes and memory estimates, for logs and the documentation table."""
        return {
            "resolution": f"{self.lat_step:g} x {self.lon_step:g} deg",
            "shape": self.shape,
            "voxels_per_epoch": self.voxel_count(),
            "float32_mb_per_epoch": self.nbytes() / 1e6,
            "uint8_mb_per_epoch": self.nbytes(dtype=np.uint8) / 1e6,
            "float32_mb_per_day": self.nbytes(dtype=np.float32) * self.epochs_per_day() / 1e6,
        }

    # --- configuration -----------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Plain values (time step in minutes) for config files and dataset attributes."""
        values = asdict(self)
        values["time_step_minutes"] = self.time_step.total_seconds() / 60.0
        del values["time_step"]
        return values

    @classmethod
    def from_dict(cls, values: Mapping[str, Any]) -> GridSpec:
        """Build a grid from a config mapping such as ``{"lat_step": 1, "lon_step": 1}``.

        Missing keys keep their defaults; the time step is given as ``time_step_minutes``. Unknown
        keys raise ``ValueError`` so that typos in config files are not silently ignored.
        """
        known = {"lat_step", "lon_step", "alt_min_km", "alt_max_km", "alt_step_km"}
        unknown = set(values) - known - {"time_step_minutes"}
        if unknown:
            raise ValueError(f"unknown grid settings: {sorted(unknown)}")
        kwargs: dict[str, Any] = {key: float(values[key]) for key in known & set(values)}
        if "time_step_minutes" in values:
            kwargs["time_step"] = timedelta(minutes=float(values["time_step_minutes"]))
        return cls(**kwargs)


def _to_utc_datetime64(value: datetime) -> np.datetime64:
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return np.datetime64(value, "ns")


GRID_2P5X5 = GridSpec()
"""Coarse candidate grid: 2.5 x 5 degrees (the default)."""

GRID_1X1 = GridSpec(lat_step=1.0, lon_step=1.0)
"""Fine candidate grid: 1 x 1 degree."""
