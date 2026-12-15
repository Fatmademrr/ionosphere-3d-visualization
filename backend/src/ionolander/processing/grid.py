"""Common 4D grid (PLACEHOLDER for issue E1).

E1 delivers the full ``GridSpec`` (cell areas, voxel counts, memory estimates, tests). E2 only needs
the horizontal coordinates, so this stand-in provides those with the same attribute names the issue
text lists. Replace the file with the E1 version when it lands.

TODO(E1): cell-area helpers, voxel counts, memory estimates, time axis, validation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class GridSpec:
    lat_step: float = 2.5
    lon_step: float = 5.0
    alt_min_km: float = 80.0
    alt_max_km: float = 1000.0
    alt_step_km: float = 10.0

    @property
    def lat(self) -> np.ndarray:
        """Latitudes from -90 to +90 inclusive (both poles are grid rows)."""
        n = round(180.0 / self.lat_step) + 1
        return np.linspace(-90.0, 90.0, n)

    @property
    def lon(self) -> np.ndarray:
        """Longitudes in -180..180, with +180 identified with -180 (no duplicated column)."""
        n = round(360.0 / self.lon_step)
        return -180.0 + self.lon_step * np.arange(n)

    @property
    def alt(self) -> np.ndarray:
        n = round((self.alt_max_km - self.alt_min_km) / self.alt_step_km) + 1
        return self.alt_min_km + self.alt_step_km * np.arange(n)
