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


def _configure_import(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Copy local raw files into the archive (sources without a downloader, e.g. dlr-impc, "
        "or files obtained by hand). The files are checksummed like downloads."
    )
    parser.add_argument("--source", required=True, help="source name, e.g. dlr-impc")
    parser.add_argument("--product", required=True, help="product, e.g. nrt-global")
    parser.add_argument(
        "--date", type=date.fromisoformat, required=True, help="day the files cover"
    )
    parser.add_argument("--url", help="where the files came from (recorded in the manifest)")
    parser.add_argument("--archive-root", type=Path, default=None)
    parser.add_argument("files", nargs="+", type=Path)


def run_import(args: argparse.Namespace) -> int:
    archive = RawArchive(args.archive_root or default_archive_root())
    failed = 0
    for path in args.files:
        if not path.is_file():
            log.error("%s: not a file", path)
            failed += 1
            continue
        entry, created = archive.store(
            source=args.source,
            product=args.product,
            day=args.date,
            filename=path.name,
            data=path,
            url=args.url,
            extra={"imported_from": str(path.resolve())},
        )
        log.info("%s: %s", entry.path, "stored" if created else "already archived")
    return 1 if failed else 0


register_command("import", _configure_import, run_import)


def _configure_indices(parser: argparse.ArgumentParser) -> None:
    parser.description = "Kp, ap, F10.7 (GFZ) and Dst (WDC Kyoto) for an event or a date range."
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event", help="event id from the catalogue")
    group.add_argument("--start", type=date.fromisoformat, help="first day (with --end)")
    parser.add_argument("--end", type=date.fromisoformat, help="last day (inclusive)")
    parser.add_argument("--margin-days", type=int, default=1, help="days added around an event")
    parser.add_argument("--csv", type=Path, help="write the hourly table to this CSV file")
    parser.add_argument("--offline", action="store_true", help="use archived files only")
    parser.add_argument("--archive-root", type=Path, default=None)


def run_indices(args: argparse.Namespace) -> int:
    from ionolander.ingest.indices import load_event_indices, load_indices, write_indices_csv

    archive = RawArchive(args.archive_root or default_archive_root())
    try:
        if args.event:
            ds = load_event_indices(
                args.event, archive, margin_days=args.margin_days, download=not args.offline
            )
        else:
            ds = load_indices(
                args.start, args.end or args.start, archive, download=not args.offline
            )
    except (KeyError, FileNotFoundError, CatalogueError) as exc:
        log.error("%s", exc.args[0])
        return 2
    print(f"{'time (UTC)':20} {'Kp':>5} {'ap':>5} {'F10.7':>6} {'Dst':>6}")
    for k in range(0, ds.sizes["time"], 3):
        t = str(ds["time"].values[k])[:16].replace("T", " ")
        row = [float(ds[v].values[k]) for v in ("kp", "ap", "f107", "dst")]
        cells = [
            "   -" if v != v else f"{v:5.2f}" if i == 0 else f"{v:5.0f}" for i, v in enumerate(row)
        ]
        dst_window = ds["dst"].values[k : k + 3]
        dst_min = float(dst_window.min()) if (dst_window == dst_window).any() else float("nan")
        cells[3] = "     -" if dst_min != dst_min else f"{dst_min:6.0f}"
        print(f"{t:20} {cells[0]:>5} {cells[1]:>5} {cells[2]:>6} {cells[3]:>6}")
    print(
        "Kp/ap/F10.7: GFZ Potsdam (CC BY 4.0). Dst: WDC Kyoto (non-commercial use); 3-hour rows, Dst = minimum of the 3 hours"
    )
    if args.csv:
        write_indices_csv(ds, args.csv)
        log.info("wrote %s", args.csv)
    return 0


register_command("indices", _configure_indices, run_indices)
