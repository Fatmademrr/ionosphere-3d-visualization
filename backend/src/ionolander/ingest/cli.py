"""``ionolander ingest`` and ``ionolander verify-archive`` (issue D2)."""

from __future__ import annotations

import argparse
import logging
import os
from datetime import date
from pathlib import Path

from ionolander.cli import register_command
from ionolander.events import CatalogueError, get_event, load_catalogue
from ionolander.ingest import dataset, registry
from ionolander.ingest.archive import RawArchive

log = logging.getLogger("ionolander.ingest")


def default_archive_root() -> Path:
    """``$IONOLANDER_DATA_DIR/raw`` if set, else ``./data/raw``."""
    return Path(os.environ.get("IONOLANDER_DATA_DIR", "data")) / "raw"


def _configure_ingest(parser: argparse.ArgumentParser) -> None:
    parser.description = "Download raw source files for an event into the raw archive."
    parser.add_argument("--source", required=True, help="source name, e.g. igs-gim")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event", help="event id from the event catalogue")
    group.add_argument(
        "--date", type=date.fromisoformat, action="append", help="ISO date (repeatable)"
    )
    parser.add_argument("--product", help="source-specific product, e.g. final or rapid")
    parser.add_argument("--archive-root", type=Path, default=None, help="default: data/raw")


def run_ingest(args: argparse.Namespace) -> int:
    registry.load_builtin_sources()
    try:
        downloader = registry.get_downloader(args.source)
        days = get_event(args.event).dates() if args.event else sorted(set(args.date))
    except (KeyError, FileNotFoundError, CatalogueError) as exc:
        log.error("%s", exc.args[0])
        return 2

    archive = RawArchive(args.archive_root or default_archive_root())
    stored = skipped = failed = 0
    for day in days:
        try:
            before = {e.path for e in archive.entries()}
            entries = downloader.download(day, archive, product=args.product)
        except registry.NotAvailableError as exc:
            log.warning("%s: not available (%s)", day, exc)
            failed += 1
            continue
        except registry.DownloadError as exc:
            log.error("%s: download failed (%s)", day, exc)
            failed += 1
            continue
        for entry in entries:
            if entry.path in before:
                skipped += 1
                log.info("%s: already archived", entry.path)
            else:
                stored += 1
                log.info("%s: stored (%d bytes)", entry.path, entry.size)

    log.info("done: %d stored, %d already archived, %d failed", stored, skipped, failed)
    return 1 if failed else 0


def _configure_verify(parser: argparse.ArgumentParser) -> None:
    parser.description = "Re-hash every archived file and compare with the manifest."
    parser.add_argument("--archive-root", type=Path, default=None)


def run_verify(args: argparse.Namespace) -> int:
    archive = RawArchive(args.archive_root or default_archive_root())
    problems = archive.verify()
    for problem in problems:
        log.error("%s", problem)
    log.info("verified %d files, %d problems", len(archive.entries()), len(problems))
    return 1 if problems else 0


register_command("ingest", _configure_ingest, run_ingest)
register_command("verify-archive", _configure_verify, run_verify)


def default_processed_root() -> Path:
    """``$IONOLANDER_DATA_DIR/processed`` if set, else ``./data/processed``."""
    return Path(os.environ.get("IONOLANDER_DATA_DIR", "data")) / "processed"


def _configure_build(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Convert archived raw files into a validated unified dataset plus report (issue D9)."
    )
    parser.add_argument("--source", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event")
    group.add_argument("--date", type=date.fromisoformat, action="append")
    parser.add_argument("--product")
    parser.add_argument("--format", choices=["netcdf", "zarr"], default="netcdf")
    parser.add_argument("--archive-root", type=Path, default=None)
    parser.add_argument("--processed-root", type=Path, default=None)


def run_build(args: argparse.Namespace) -> int:
    registry.load_builtin_sources()
    try:
        days = get_event(args.event).dates() if args.event else sorted(set(args.date))
        written = dataset.build_event_dataset(
            RawArchive(args.archive_root or default_archive_root()),
            args.source,
            days,
            args.processed_root or default_processed_root(),
            event_id=args.event,
            product=args.product,
            fmt=args.format,
        )
    except (KeyError, FileNotFoundError, CatalogueError) as exc:
        log.error("%s", exc.args[0])
        return 2
    except dataset.SchemaError as exc:
        log.error("%s", exc)
        return 1
    log.info("wrote %s (report: %s)", written.path, written.report_markdown)
    return 0


register_command("build-dataset", _configure_build, run_build)


def _configure_events(parser: argparse.ArgumentParser) -> None:
    parser.description = "List the events in the event catalogue (data/events.yaml)."


def run_events(args: argparse.Namespace) -> int:
    try:
        catalogue = load_catalogue()
    except (FileNotFoundError, CatalogueError) as exc:
        log.error("%s", exc.args[0])
        return 2
    for event in sorted(catalogue.values(), key=lambda e: (e.start, e.id)):
        span = str(event.start) if event.start == event.end else f"{event.start} .. {event.end}"
        sources = ", ".join(
            name + ("" if cov.ingestible is not False else " (not ingestible yet)")
            for name, cov in event.products.items()
            if cov.available
        )
        print(f"{event.id:16} {event.type:6} {span:24} {event.name}")
        print(f"{'':16} {'':6} pair: {event.pair or '-'}; data: {sources or 'not verified'}")
    return 0


register_command("events", _configure_events, run_events)
