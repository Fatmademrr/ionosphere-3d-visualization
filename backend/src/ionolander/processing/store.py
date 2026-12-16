"""Processed products (Zarr) and the metadata catalogue (SQLite); see ADR-0002.

One processed event is one Zarr store ``<data>/products/<dataset id>.zarr`` holding the merged
maps, the per-product maps, the 8-bit Ne volume (one chunk per epoch, so the API reads one epoch
without touching the others) and the drivers. The catalogue ``<data>/catalogue.sqlite`` lists the
stores with their time range, grid, sources and the raw input files (with checksums), so the API
can answer "what exists" without opening every store.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import xarray as xr

from ionolander.processing.config import catalogue_file, data_dir, products_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    event_id TEXT,
    kind TEXT NOT NULL,
    grid TEXT NOT NULL,
    path TEXT NOT NULL,
    time_start TEXT NOT NULL,
    time_end TEXT NOT NULL,
    n_epochs INTEGER NOT NULL,
    time_step_minutes REAL NOT NULL,
    sources TEXT NOT NULL,
    created_at TEXT NOT NULL,
    device TEXT,
    summary TEXT
);
CREATE TABLE IF NOT EXISTS inputs (
    dataset_id TEXT NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    product TEXT,
    file TEXT NOT NULL,
    sha256 TEXT,
    retrieved_at TEXT,
    quality_flag TEXT,
    publication_delay_hours REAL
);
CREATE INDEX IF NOT EXISTS inputs_dataset ON inputs(dataset_id);
"""


@dataclass(frozen=True)
class CatalogueEntry:
    id: str
    event_id: str | None
    kind: str  # "observed" (real products) or "demo" (synthetic products)
    grid: str
    path: str  # relative to the data directory
    time_start: str
    time_end: str
    n_epochs: int
    time_step_minutes: float
    sources: list[str]
    created_at: str
    device: str | None
    summary: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


class Catalogue:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path or catalogue_file())

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.executescript(SCHEMA)
            yield conn
            conn.commit()
        finally:
            conn.close()

    def register(self, entry: CatalogueEntry, inputs: list[dict[str, Any]] | None = None) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM datasets WHERE id = ?", (entry.id,))
            conn.execute(
                "INSERT INTO datasets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.id,
                    entry.event_id,
                    entry.kind,
                    entry.grid,
                    entry.path,
                    entry.time_start,
                    entry.time_end,
                    entry.n_epochs,
                    entry.time_step_minutes,
                    json.dumps(entry.sources),
                    entry.created_at,
                    entry.device,
                    json.dumps(entry.summary),
                ),
            )
            for item in inputs or []:
                conn.execute(
                    "INSERT INTO inputs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry.id,
                        item.get("source"),
                        item.get("product"),
                        item.get("file"),
                        item.get("sha256"),
                        item.get("retrieved_at"),
                        item.get("quality_flag"),
                        item.get("publication_delay_hours"),
                    ),
                )

    def _row(self, row: tuple[Any, ...]) -> CatalogueEntry:
        return CatalogueEntry(
            id=row[0],
            event_id=row[1],
            kind=row[2],
            grid=row[3],
            path=row[4],
            time_start=row[5],
            time_end=row[6],
            n_epochs=row[7],
            time_step_minutes=row[8],
            sources=json.loads(row[9]),
            created_at=row[10],
            device=row[11],
            summary=json.loads(row[12] or "{}"),
        )

    def entries(self, event_id: str | None = None) -> list[CatalogueEntry]:
        if not self.path.exists():
            return []
        with self._connect() as conn:
            if event_id:
                rows = conn.execute(
                    "SELECT * FROM datasets WHERE event_id = ? ORDER BY id", (event_id,)
                )
            else:
                rows = conn.execute("SELECT * FROM datasets ORDER BY event_id, kind, id")
            return [self._row(r) for r in rows.fetchall()]

    def get(self, dataset_id: str) -> CatalogueEntry | None:
        if not self.path.exists():
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
            return None if row is None else self._row(row)

    def inputs(self, dataset_id: str) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT source, product, file, sha256, retrieved_at, quality_flag, publication_delay_hours "
                "FROM inputs WHERE dataset_id = ? ORDER BY source, file",
                (dataset_id,),
            ).fetchall()
        keys = (
            "source",
            "product",
            "file",
            "sha256",
            "retrieved_at",
            "quality_flag",
            "publication_delay_hours",
        )
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def remove(self, dataset_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))


def _encoding(ds: xr.Dataset) -> dict[str, dict[str, Any]]:
    encoding: dict[str, dict[str, Any]] = {}
    for name, var in ds.data_vars.items():
        if "time" not in var.dims:
            continue
        chunks = tuple(1 if d == "time" else ds.sizes[d] for d in var.dims)
        encoding[str(name)] = {"chunks": chunks}
    return encoding


def write_product(ds: xr.Dataset, path: Path) -> Path:
    """Write a product store atomically (to a temporary folder, then rename)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".tmp-{path.name}")
    if tmp.exists():
        shutil.rmtree(tmp)
    ds.to_zarr(tmp, mode="w", consolidated=False, zarr_format=3, encoding=_encoding(ds))
    if path.exists():
        shutil.rmtree(path)
    tmp.rename(path)
    return path


def open_product(path: Path) -> xr.Dataset:
    """Open a product store lazily (arrays are read on access)."""
    return xr.open_zarr(path, consolidated=False, zarr_format=3)


def product_path(dataset_id: str) -> Path:
    return products_dir() / f"{dataset_id}.zarr"


def relative_to_data(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(data_dir().resolve()))
    except ValueError:
        return str(path)


def resolve_data_path(relative: str) -> Path:
    path = Path(relative)
    return path if path.is_absolute() else data_dir() / path


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def iso(t: Any) -> str:
    return str(np.datetime_as_string(np.datetime64(t, "s"), unit="s")) + "Z"
