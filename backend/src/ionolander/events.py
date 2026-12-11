"""Event catalogue (PLACEHOLDER for issue B4).

B4 selects the candidate events. This minimal stand-in lets the ingestion CLI (D2) address events by id.
Replace the body of :func:`load_catalogue` with the real catalogue; keep the :class:`Event` interface
(``id`` and ``dates()``) and nothing else in the ingestion code needs to change.

TODO(B4): add the quiet reference day and any further events once chosen; verify the date ranges.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Event:
    id: str
    name: str
    start: date
    end: date  # inclusive

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days + 1)]


_PLACEHOLDER_EVENTS = (
    Event("storm-2015-03", "St. Patrick's Day storm", date(2015, 3, 17), date(2015, 3, 17)),
    Event("storm-2024-05", "May 2024 extreme storm", date(2024, 5, 10), date(2024, 5, 11)),
)


def load_catalogue() -> dict[str, Event]:
    return {event.id: event for event in _PLACEHOLDER_EVENTS}


def get_event(event_id: str) -> Event:
    catalogue = load_catalogue()
    try:
        return catalogue[event_id]
    except KeyError:
        known = ", ".join(sorted(catalogue))
        raise KeyError(f"unknown event {event_id!r}; known events: {known}") from None
