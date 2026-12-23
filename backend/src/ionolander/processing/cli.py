"""``ionolander process``, ``demo``, ``datasets``, ``device``, ``synthetic`` and ``validate``."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from ionolander.cli import register_command
from ionolander.events import CatalogueError, load_catalogue

log = logging.getLogger("ionolander.processing")


def _grid_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--grid",
        default=None,
        help="grid preset or <lat>x<lon> step (default: $IONOLANDER_GRID or 2.5x5)",
    )


def _grid(args: argparse.Namespace):  # type: ignore[no-untyped-def]
    from ionolander.processing.grid import configured_grid, grid_from_name

    return grid_from_name(args.grid) if args.grid else configured_grid()


def _report(result) -> None:  # type: ignore[no-untyped-def]
    summary = result.entry.summary
    stages = ", ".join(f"{k} {v:.2f}s" for k, v in result.timings.stages.items())
    print(
        f"{result.dataset_id}: {result.entry.n_epochs} epochs, sources {', '.join(result.entry.sources)}"
    )
    print(f"  device {result.entry.device}; {stages}; total {result.timings.total:.2f}s")
    print(
        f"  VTEC max {summary['vtec_max']} TECU, observed {100 * summary['observed_fraction']:.1f} %,"
        f" model-filled {100 * summary['model_filled_fraction']:.1f} %, bias {summary['bias']}"
    )
    for source, reason in result.skipped.items():
        print(f"  skipped {source}: {reason}")
    print(f"  -> {result.path}")


# -- process ----------------------------------------------------------------------------------------------


def _configure_process(parser: argparse.ArgumentParser) -> None:
    parser.description = "Harmonise, merge and build the 3D volume of an event from real products."
    parser.add_argument("--event", required=True, help="event id from the catalogue")
    parser.add_argument(
        "--source",
        action="append",
        help="source (repeatable); default: every ingestible source of the event",
    )
    _grid_arg(parser)
    parser.add_argument("--offline", action="store_true", help="use archived files only")
    parser.add_argument(
        "--archive-root", type=Path, default=None, help="default: $IONOLANDER_DATA_DIR/raw"
    )


def run_process(args: argparse.Namespace) -> int:
    from ionolander.processing.pipeline import ProcessingError, process_event

    try:
        result = process_event(
            args.event,
            sources=args.source,
            grid=_grid(args),
            archive_root=args.archive_root,
            download=not args.offline,
        )
    except (KeyError, ValueError, FileNotFoundError, CatalogueError, ProcessingError) as exc:
        log.error("%s", exc.args[0] if exc.args else exc)
        return 2
    _report(result)
    return 0


register_command("process", _configure_process, run_process)


# -- demo -------------------------------------------------------------------------------------------------


def _configure_demo(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Build demo datasets from synthetic products (no downloads) so the API and the client have data. "
        "Uses archived hourly indices if present, else the catalogue's daily values."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--event", action="append", help="event id (repeatable)")
    group.add_argument("--all", action="store_true", help="every event in the catalogue")
    _grid_arg(parser)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--archive-root", type=Path, default=None)


def run_demo(args: argparse.Namespace) -> int:
    from ionolander.processing.pipeline import ProcessingError, make_demo

    try:
        events = sorted(load_catalogue()) if args.all else args.event
        for event_id in events:
            _report(
                make_demo(
                    event_id, grid=_grid(args), seed=args.seed, archive_root=args.archive_root
                )
            )
    except (KeyError, ValueError, FileNotFoundError, CatalogueError, ProcessingError) as exc:
        log.error("%s", exc.args[0] if exc.args else exc)
        return 2
    return 0


register_command("demo", _configure_demo, run_demo)


# -- datasets ---------------------------------------------------------------------------------------------


def _configure_datasets(parser: argparse.ArgumentParser) -> None:
    parser.description = "List the processed datasets in the catalogue."
    parser.add_argument("--event", help="only this event")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument(
        "--remove", metavar="ID", help="remove a dataset from the catalogue and the disk"
    )


def run_datasets(args: argparse.Namespace) -> int:
    import shutil

    from ionolander.processing.store import Catalogue, resolve_data_path

    catalogue = Catalogue()
    if args.remove:
        entry = catalogue.get(args.remove)
        if entry is None:
            log.error("unknown dataset %s", args.remove)
            return 2
        path = resolve_data_path(entry.path)
        if path.exists():
            shutil.rmtree(path)
        catalogue.remove(entry.id)
        log.info("removed %s (%s)", entry.id, path)
        return 0
    entries = catalogue.entries(args.event)
    if args.json:
        print(json.dumps([e.to_json() for e in entries], indent=2))
        return 0
    if not entries:
        print(
            "no processed datasets; run `ionolander demo --all` or `ionolander process --event <id>`"
        )
        return 0
    for e in entries:
        print(
            f"{e.id:40} {e.n_epochs:4d} epochs  {e.time_start} .. {e.time_end}  {', '.join(e.sources)}  [{e.device}]"
        )
    return 0


register_command("datasets", _configure_datasets, run_datasets)


# -- device ---------------------------------------------------------------------------------------------------


def _configure_device(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Show the compute device (IONOLANDER_DEVICE=auto|cuda|metal|cpu) and optionally time it."
    )
    parser.add_argument(
        "--bench", action="store_true", help="time the Eq. 6 volume kernel, CPU vs device"
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--json", action="store_true")


def run_device(args: argparse.Namespace) -> int:
    from ionolander.compute import ops
    from ionolander.processing.grid import PRESETS

    info = ops.describe_device()
    rows = ops.benchmark(repeats=args.repeats) if args.bench else []
    if args.json:
        print(
            json.dumps(
                {
                    "device": info,
                    "benchmark": rows,
                    "grids": {k: g.describe() for k, g in PRESETS.items()},
                },
                indent=2,
            )
        )
        return 0
    print(f"device: {info['device']} (requested {info['requested']}): {info.get('name', '')}")
    print(f"cuda available: {info['cuda_available']}; metal available: {info['metal_available']}")
    print(f"kernels: {len(info['kernels'])}; fallbacks: {', '.join(info['fallbacks']) or 'none'}")
    for row in rows:
        extra = "".join(f", {k} {v}" for k, v in row.items() if k not in ("grid", "voxels"))
        print(f"  {row['grid']:6} {row['voxels']:>9,d} voxels{extra}")
    return 0


register_command("device", _configure_device, run_device)


# -- synthetic (issue #12) ----------------------------------------------------------------------------------


def _configure_synthetic(parser: argparse.ArgumentParser) -> None:
    parser.description = "Synthetic Chapman test volume with a known analytic VTEC (issue #12)."
    parser.add_argument("--size", type=int, default=128, help="prototype cube edge (default 128)")
    parser.add_argument(
        "--grid", default=None, help="use a grid preset instead of the cube, e.g. 2.5x5"
    )
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/synthetic/chapman"),
        help="output path without suffix",
    )
    parser.add_argument(
        "--format", choices=("raw", "nc", "zarr"), action="append", help="default: raw and nc"
    )


def run_synthetic(args: argparse.Namespace) -> int:
    import numpy as np

    from ionolander.processing import chapman
    from ionolander.processing.grid import grid_from_name

    if args.grid:
        ds = chapman.generate_on_grid(grid_from_name(args.grid), seed=args.seed)
    else:
        ds = chapman.generate(*chapman.prototype_axes(args.size), seed=args.seed)
    exact, numeric = ds["vtec_analytic"].values, ds["vtec_numeric"].values
    rel = float(np.max(np.abs(numeric - exact) / exact))
    for fmt in args.format or ["raw", "nc"]:
        if fmt == "raw":
            meta = chapman.write_u8(ds, args.out)
            print(
                f"wrote {args.out.with_suffix('.raw')} ({'x'.join(map(str, meta['shape']))} uint8) and .json"
            )
        else:
            path = chapman.write_dataset(ds, args.out.with_suffix(f".{fmt}"))
            print(f"wrote {path}")
    print(
        f"VTEC {float(exact.min()):.1f}..{float(exact.max()):.1f} TECU; max |numeric - analytic| / analytic = {rel:.2e}"
    )
    return 0 if rel < 0.01 else 1


register_command("synthetic", _configure_synthetic, run_synthetic)


# -- validate -------------------------------------------------------------------------------------------------


def _configure_validate(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Check processed datasets against the measurable requirements: VTEC consistency of the "
        "volume (NFR-1), product agreement, and API latency for an epoch (NFR-3) and a profile (NFR-4)."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--dataset", action="append", metavar="ID", help="dataset id (repeatable)")
    target.add_argument("--all", action="store_true", help="every dataset in the catalogue")
    parser.add_argument(
        "--epochs", type=int, default=24, help="epochs checked per dataset, evenly spread (0 = all)"
    )
    parser.add_argument("--no-latency", action="store_true", help="skip the API timing checks")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    parser.add_argument("--out", type=Path, help="also write the JSON report to this file")


def run_validate(args: argparse.Namespace) -> int:
    from ionolander.processing.store import Catalogue, open_product, resolve_data_path
    from ionolander.processing.validate import validate

    catalogue = Catalogue()
    ids = [e.id for e in catalogue.entries()] if args.all else args.dataset
    if not ids:
        log.error("no datasets to validate; run `ionolander demo --all` first")
        return 2
    reports = []
    for dataset_id in ids:
        entry = catalogue.get(dataset_id)
        if entry is None:
            log.error("unknown dataset %s (see `ionolander datasets`)", dataset_id)
            return 2
        ds = open_product(resolve_data_path(entry.path))
        reports.append(
            validate(ds, dataset_id, max_epochs=args.epochs or None, latency=not args.no_latency)
        )
    payload = [r.to_json() for r in reports]
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for r in reports:
            print(f"{r.dataset_id}  [{r.device}, {r.epochs_checked} epochs]")
            for c in r.checks:
                mark = "PASS" if c.passed else "FAIL"
                value = (
                    f"{100 * c.value:.2f} %" if c.unit == "fraction" else f"{c.value:.3f} {c.unit}"
                )
                limit = (
                    f"{100 * c.limit:.0f} %" if c.unit == "fraction" else f"{c.limit:g} {c.unit}"
                )
                print(f"  {mark}  {c.requirement:5} {value:>12} (limit {limit})  {c.name}")
            for row in r.products:
                if row["reference"]:
                    print(
                        f"        {row['source']:14} reference; inside merged 1-sigma: {100 * row['within_merged_1sigma']:.0f} %"
                    )
                elif "rmse_tecu" in row:
                    print(
                        f"        {row['source']:14} bias {row['bias_tecu']:+.2f} TECU, RMSE {row['rmse_tecu']:.2f}"
                        f" -> {row['rmse_debiased_tecu']:.2f} TECU after bias"
                        f" ({100 * row['rel_rmse_debiased']:.1f} %), inside merged 1-sigma:"
                        f" {100 * row['within_merged_1sigma']:.0f} %"
                    )
    return 0 if all(r.passed for r in reports) else 1


register_command("validate", _configure_validate, run_validate)
