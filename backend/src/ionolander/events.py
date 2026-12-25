"""Event catalogue (issue #10, B4).

The catalogue lives in ``data/events.yaml`` and lists the archived quiet days and storms the project works
with. The ingestion CLI addresses events by id (``ionolander ingest --event storm-2024-05``); the selection
criteria and the reasons for each event are documented in ``docs/events.md``.

The file is found in this order:

1. ``$IONOLANDER_EVENTS`` (path to a YAML file)
2. ``$IONOLANDER_DATA_DIR/events.yaml``
3. ``./data/events.yaml`` (the repository root is the working directory)
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

EVENT_TYPES = ("quiet", "storm")
ENV_EVENTS = "IONOLANDER_EVENTS"
ENV_DATA_DIR = "IONOLANDER_DATA_DIR"


class CatalogueError(ValueError):
    """The event catalogue file is malformed."""


@dataclass(frozen=True)
class ProductCoverage:
    """Whether a source has data for every day of an event, and whether our adapter can ingest it."""

    available: bool | None  # None: not yet verified
    ingestible: bool | None = None
    note: str = ""


@dataclass(frozen=True)
class Event:
    id: str
    name: str
    start: date
    end: date  # inclusive; the event covers 00:00 UT on ``start`` to 24:00 UT on ``end``
    type: str = "storm"
    pair: str | None = None  # id of the matching quiet day or storm
    notes: str = ""
    products: Mapping[str, ProductCoverage] = field(default_factory=dict)

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days + 1)]


def catalogue_path() -> Path:
    """Return the path of the catalogue file (see the module docstring for the search order)."""
    if explicit := os.environ.get(ENV_EVENTS):
        return Path(explicit)
    default = Path("data") / "events.yaml"
    if data_dir := os.environ.get(ENV_DATA_DIR):
        in_data_dir = Path(data_dir) / "events.yaml"
        # A data directory outside the checkout usually has no catalogue of its own.
        if in_data_dir.is_file() or not default.is_file():
            return in_data_dir
    return default


def load_catalogue(path: Path | None = None) -> dict[str, Event]:
    """Read and validate the catalogue; return events by id."""
    path = path or catalogue_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"event catalogue not found at {path}; run from the repository root or set "
            f"{ENV_EVENTS} or {ENV_DATA_DIR}"
        )
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise CatalogueError(f"{path}: invalid YAML ({exc})") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
        raise CatalogueError(f"{path}: expected a mapping with an 'events' list")

    events: dict[str, Event] = {}
    for index, item in enumerate(raw["events"]):
        event = _parse_event(item, f"{path}: events[{index}]")
        if event.id in events:
            raise CatalogueError(f"{path}: duplicate event id {event.id!r}")
        events[event.id] = event
    _check_pairs(events, path)
    return events


def get_event(event_id: str) -> Event:
    catalogue = load_catalogue()
    try:
        return catalogue[event_id]
    except KeyError:
        known = ", ".join(sorted(catalogue))
        raise KeyError(f"unknown event {event_id!r}; known events: {known}") from None


def _parse_event(item: Any, where: str) -> Event:
    if not isinstance(item, dict):
        raise CatalogueError(f"{where}: expected a mapping")
    missing = [key for key in ("id", "name", "type", "start", "end") if key not in item]
    if missing:
        raise CatalogueError(f"{where}: missing {', '.join(missing)}")
    event_id = str(item["id"])
    where = f"{where} ({event_id})"
    start, end = _as_date(item["start"], f"{where}.start"), _as_date(item["end"], f"{where}.end")
    if end < start:
        raise CatalogueError(f"{where}: end {end} is before start {start}")
    if item["type"] not in EVENT_TYPES:
        raise CatalogueError(f"{where}: type must be one of {EVENT_TYPES}, got {item['type']!r}")
    products = item.get("products") or {}
    if not isinstance(products, dict):
        raise CatalogueError(f"{where}.products: expected a mapping of source name to coverage")
    return Event(
        id=event_id,
        name=str(item["name"]),
        start=start,
        end=end,
        type=item["type"],
        pair=item.get("pair"),
        notes=str(item.get("notes") or "").strip(),
        products={
            source: _parse_coverage(value, f"{where}.products.{source}")
            for source, value in products.items()
        },
    )


def _parse_coverage(value: Any, where: str) -> ProductCoverage:
    if not isinstance(value, dict) or "available" not in value:
        raise CatalogueError(f"{where}: expected a mapping with 'available'")
    for key in ("available", "ingestible"):
        if value.get(key) not in (True, False, None):
            raise CatalogueError(f"{where}.{key}: expected true, false or null")
    return ProductCoverage(
        available=value["available"],
        ingestible=value.get("ingestible"),
        note=str(value.get("note") or "").strip(),
    )


def _as_date(value: Any, where: str) -> date:
    # YAML reads 2015-03-17 as a date; accept ISO strings too. Events are whole UTC days, so a
    # timestamp is rejected rather than silently truncated.
    if isinstance(value, datetime):
        raise CatalogueError(f"{where}: expected a date (YYYY-MM-DD), got a timestamp {value}")
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise CatalogueError(f"{where}: expected an ISO date (YYYY-MM-DD), got {value!r}") from exc


def _check_pairs(events: dict[str, Event], path: Path) -> None:
    for event in events.values():
        if event.pair is None:
            continue
        partner = events.get(event.pair)
        if partner is None:
            raise CatalogueError(f"{path}: {event.id} pairs with unknown event {event.pair!r}")
        if partner.type == event.type:
            raise CatalogueError(
                f"{path}: {event.id} and {partner.id} are both {event.type} events"
            )
        if partner.pair != event.id:
            raise CatalogueError(f"{path}: {partner.id} must pair back with {event.id}")
