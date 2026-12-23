"""Registry of downloaders, so the CLI can address sources by name (issue D2).

A downloader module registers itself at import time::

    register_source("igs-gim", CddisGimDownloader)

:func:`load_builtin_sources` imports the known downloader modules; modules that do not exist yet
(because their issue is not merged) are skipped.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from datetime import date
from typing import Protocol

from ionolander.ingest.archive import ManifestEntry, RawArchive

BUILTIN_SOURCE_MODULES = (
    "ionolander.ingest.cddis",
    "ionolander.ingest.gssc",
    "ionolander.ingest.ionex",
    "ionolander.ingest.madrigal",
    "ionolander.ingest.impc",
    "ionolander.ingest.indices",
)


class DownloadError(Exception):
    """A file could not be downloaded (network, authentication, server error)."""


class NotAvailableError(DownloadError):
    """The product does not exist (yet) for the requested day, e.g. not published."""


class Downloader(Protocol):
    """Fetches the files of one source for one day into the raw archive.

    Implementations must be idempotent: check ``archive.find(...)`` before downloading and return the
    existing entries without touching the network when the file is already archived.
    """

    def download(
        self, day: date, archive: RawArchive, *, product: str | None = None
    ) -> list[ManifestEntry]: ...


_SOURCES: dict[str, Callable[[], Downloader]] = {}


def register_source(name: str, factory: Callable[[], Downloader]) -> None:
    _SOURCES[name] = factory


def available_sources() -> list[str]:
    return sorted(_SOURCES)


def get_downloader(name: str) -> Downloader:
    try:
        return _SOURCES[name]()
    except KeyError:
        known = ", ".join(available_sources()) or "none registered"
        raise KeyError(f"unknown source {name!r}; available: {known}") from None


def load_builtin_sources() -> None:
    for module in BUILTIN_SOURCE_MODULES:
        try:
            importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise
