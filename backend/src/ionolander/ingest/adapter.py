"""Adapter interface and unified dataset schema (PLACEHOLDER for issue D1).

D1 defines the real adapter interface and provenance schema. The names below are the minimum that
D2, D3, D6 and D9 rely on, so replacing this file with the D1 version should only require renaming.
Everything the other modules assume about the schema is declared here in one place.

Assumed unified dataset (xarray): dims ``time``, ``lat``, ``lon`` (degrees, lon in -180..180);
data variable ``vtec`` in TECU; optional ``vtec_sigma`` (TECU) with NaN where a source gives no
error estimate; global attributes listed in :data:`REQUIRED_ATTRS`.

TODO(D1): confirm variable names/units/attrs and the adapter method signatures.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import xarray as xr

DIMS = ("time", "lat", "lon")
VTEC_VAR = "vtec"
SIGMA_VAR = "vtec_sigma"
VTEC_UNITS = "TECU"
REQUIRED_ATTRS = ("title", "source", "product", "retrieved_at", "source_files", "Conventions")


@dataclass(frozen=True)
class Provenance:
    """Where a dataset came from; written to dataset attributes by :meth:`to_attrs`."""

    source: str
    product: str
    retrieved_at: str  # ISO 8601, UTC
    source_files: tuple[str, ...]
    version: str | None = None
    publication_delay_hours: float | None = None
    access_notes: str | None = None

    def to_attrs(self) -> dict[str, str | float]:
        attrs: dict[str, str | float] = {}
        for key, value in asdict(self).items():
            if value is None:
                continue
            attrs[key] = ",".join(value) if isinstance(value, (tuple, list)) else value
        return attrs


class SourceAdapter(Protocol):
    """Reads files of one data product and returns a unified dataset."""

    name: str

    def read(self, paths: list[Path]) -> xr.Dataset: ...
