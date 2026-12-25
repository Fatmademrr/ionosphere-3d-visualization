"""Access to processed products for the API: open stores once, pick epochs and cells, cache bytes."""

from __future__ import annotations

import gzip
import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import numpy as np
import xarray as xr

from ionolander.compute import ops
from ionolander.processing.grid import GridSpec
from ionolander.processing.store import Catalogue, CatalogueEntry, open_product, resolve_data_path

MAP_VARIABLES = {
    "vtec": "merged VTEC (NaN without data)",
    "vtec_volume": "VTEC of the volume (model where no data)",
    "vtec_sigma": "uncertainty of the merged VTEC",
    "vtec_model": "empirical background VTEC",
    "hmf2": "F2 peak height",
    "scale_h": "scale height",
    "nmf2": "F2 peak density",
    "fof2": "F2 critical frequency",
    "flag": "quality flag bits",
    "n_products": "number of merged products",
}


class NotFound(LookupError):
    """Unknown dataset, variable or epoch (HTTP 404)."""


class BadRequest(ValueError):
    """Invalid query parameter (HTTP 400)."""


def _clean(values: np.ndarray, digits: int = 3) -> list[Any]:
    """Floats rounded for JSON, NaN as null."""
    flat = np.asarray(values, dtype=np.float64).ravel()
    rounded = np.round(flat, digits)
    return [None if not np.isfinite(v) else float(v) for v in rounded]


def iso(t: Any) -> str:
    return str(np.datetime_as_string(np.datetime64(t, "s"), unit="s")) + "Z"


@dataclass
class Product:
    """One opened product store with its catalogue entry."""

    entry: CatalogueEntry
    ds: xr.Dataset
    _arrays: dict[str, np.ndarray] = field(default_factory=dict, repr=False)

    @cached_property
    def times(self) -> np.ndarray:
        return np.asarray(self.ds["time"].values).astype("datetime64[s]")

    @cached_property
    def grid(self) -> GridSpec:
        return GridSpec.from_attrs(json.loads(str(self.ds.attrs["grid"])))

    @cached_property
    def lat(self) -> np.ndarray:
        return np.asarray(self.ds["lat"].values, dtype=np.float64)

    @cached_property
    def lon(self) -> np.ndarray:
        return np.asarray(self.ds["lon"].values, dtype=np.float64)

    @cached_property
    def alt(self) -> np.ndarray:
        return np.asarray(self.ds["alt"].values, dtype=np.float64)

    @cached_property
    def sources(self) -> list[str]:
        return [str(s) for s in self.ds["source"].values]

    @property
    def log_range(self) -> tuple[float, float]:
        attrs = self.ds["ne_q8"].attrs
        return float(attrs.get("log_min", ops.LOG_RANGE[0])), float(
            attrs.get("log_max", ops.LOG_RANGE[1])
        )

    def attr_json(self, key: str, default: Any = None) -> Any:
        value = self.ds.attrs.get(key)
        return default if value in (None, "") else json.loads(str(value))

    # -- selection -----------------------------------------------------------------------------------

    def time_index(self, t: str | None) -> int:
        """``t`` as an epoch index (``"12"``), an ISO time (nearest epoch) or None (first epoch)."""
        if t is None or t == "":
            return 0
        if t.lstrip("-").isdigit():
            k = int(t)
            if not -self.times.size <= k < self.times.size:
                raise NotFound(f"epoch index {k} out of range 0..{self.times.size - 1}")
            return k % self.times.size
        try:
            target = np.datetime64(t.rstrip("Z"), "s")
        except ValueError as exc:
            raise BadRequest(f"t must be an epoch index or an ISO time, got {t!r}") from exc
        k = int(np.argmin(np.abs((self.times - target).astype(np.int64))))
        if abs(int((self.times[k] - target).astype(np.int64))) > 3600 * 3:
            raise NotFound(
                f"no epoch near {t} (dataset covers {iso(self.times[0])} .. {iso(self.times[-1])})"
            )
        return k

    def cell(self, lat: float, lon: float) -> tuple[int, int]:
        if not -90.0 <= lat <= 90.0:
            raise BadRequest("lat must be in [-90, 90]")
        lon = (lon + 180.0) % 360.0 - 180.0
        i = int(np.argmin(np.abs(self.lat - lat)))
        dl = np.abs((self.lon - lon + 180.0) % 360.0 - 180.0)
        return i, int(np.argmin(dl))

    def variable(self, name: str) -> xr.DataArray:
        if name not in MAP_VARIABLES or name not in self.ds:
            raise NotFound(f"unknown map variable {name!r}; available: {', '.join(MAP_VARIABLES)}")
        return self.ds[name]

    def full(self, name: str) -> np.ndarray:
        """A whole (time, ...) variable, loaded once (maps and series read from memory)."""
        if name not in self._arrays:
            self._arrays[name] = np.asarray(self.ds[name].values)
        return self._arrays[name]

    def map(self, name: str, k: int) -> np.ndarray:
        self.variable(name)
        return np.asarray(self.full(name)[k])

    def volume(self, k: int) -> np.ndarray:
        return np.asarray(self.ds["ne_q8"].isel(time=k).values)

    def profile(self, k: int, i: int, j: int) -> np.ndarray:
        q = np.asarray(self.ds["ne_q8"].isel(time=k, lat=i, lon=j).values)
        return np.asarray(ops.dequantize_log(q, bits=8, log_range=self.log_range))

    # -- summaries -------------------------------------------------------------------------------------

    def describe(self) -> dict[str, Any]:
        ds = self.ds
        return {
            **self.entry.to_json(),
            "title": ds.attrs.get("title"),
            "event_type": ds.attrs.get("event_type"),
            "pair": ds.attrs.get("pair") or None,
            "times": [iso(t) for t in self.times],
            "axes": {
                "lat": {
                    "start": float(self.lat[0]),
                    "step": float(self.lat[1] - self.lat[0]),
                    "size": int(self.lat.size),
                },
                "lon": {
                    "start": float(self.lon[0]),
                    "step": float(self.lon[1] - self.lon[0]),
                    "size": int(self.lon.size),
                },
                "alt": {
                    "start": float(self.alt[0]),
                    "step": float(self.alt[1] - self.alt[0]),
                    "size": int(self.alt.size),
                },
            },
            "volume": {
                "order": "alt,lat,lon (lon fastest)",
                "dtype": "uint8",
                "log_min": self.log_range[0],
                "log_max": self.log_range[1],
                "encoding": ds["ne_q8"].attrs.get("encoding"),
                "bytes": int(self.alt.size * self.lat.size * self.lon.size),
            },
            "variables": {
                name: {"description": d, "units": str(ds[name].attrs.get("units", ""))}
                for name, d in MAP_VARIABLES.items()
                if name in ds
            },
            "sources": self.sources,
            "reference": ds.attrs.get("reference"),
            "bias": self.attr_json("bias", {}),
            "sigma_r": self.attr_json("sigma_r", {}),
            "methods": self.attr_json("methods", {}),
            "drivers_origin": ds.attrs.get("drivers_origin"),
            "device": self.attr_json("device", {}),
            "flags": {
                "full": 1,
                "partial": 2,
                "pole-filled": 4,
                "model-filled": 8,
                "time-interpolated": 16,
            },
        }


class ProductCache:
    """Opened stores keyed by dataset id and creation time; byte cache for volume epochs."""

    def __init__(self, catalogue: Catalogue | None = None, max_bytes_items: int = 96) -> None:
        self._catalogue = catalogue
        self._products: dict[str, tuple[str, Product]] = {}
        self._bytes: OrderedDict[tuple[str, ...], bytes] = OrderedDict()
        self._max = max_bytes_items
        self._lock = threading.Lock()

    @property
    def catalogue(self) -> Catalogue:
        return self._catalogue or Catalogue()

    def get(self, dataset_id: str) -> Product:
        entry = self.catalogue.get(dataset_id)
        if entry is None:
            raise NotFound(f"unknown dataset {dataset_id!r}")
        with self._lock:
            cached = self._products.get(dataset_id)
            if cached and cached[0] == entry.created_at:
                return cached[1]
        path = resolve_data_path(entry.path)
        if not path.exists():
            raise NotFound(f"dataset {dataset_id} is catalogued but its store {path} is missing")
        product = Product(entry, open_product(path))
        with self._lock:
            self._products[dataset_id] = (entry.created_at, product)
        return product

    def cached_bytes(self, key: tuple[str, ...], make: Any) -> bytes:
        with self._lock:
            if key in self._bytes:
                self._bytes.move_to_end(key)
                return self._bytes[key]
        data: bytes = make()
        with self._lock:
            self._bytes[key] = data
            while len(self._bytes) > self._max:
                self._bytes.popitem(last=False)
        return data

    def clear(self) -> None:
        with self._lock:
            self._products.clear()
            self._bytes.clear()


def downsample_volume(q: np.ndarray, lod: int) -> np.ndarray:
    """Level of detail ``lod``: every 2**lod-th voxel along each axis (the poles and 1000 km kept)."""
    if lod <= 0:
        return q
    step = 2**lod

    def axis(n: int) -> np.ndarray:
        idx = np.arange(0, n, step)
        return idx if idx[-1] == n - 1 else np.append(idx, n - 1)

    a, la = axis(q.shape[0]), axis(q.shape[1])
    lo = np.arange(0, q.shape[2], step)  # longitude is periodic: no end point
    return np.ascontiguousarray(q[np.ix_(a, la, lo)])


def lod_shape(shape: tuple[int, int, int], lod: int) -> tuple[int, int, int]:
    """Shape of :func:`downsample_volume` without touching data."""
    if lod <= 0:
        return shape
    step = 2**lod

    def ends(n: int) -> int:
        k = len(range(0, n, step))
        return k if (k - 1) * step == n - 1 else k + 1

    return ends(shape[0]), ends(shape[1]), len(range(0, shape[2], step))


def gzip_bytes(data: bytes) -> bytes:
    return gzip.compress(data, compresslevel=6, mtime=0)


def etag(*parts: Any) -> str:
    return '"' + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:20] + '"'
