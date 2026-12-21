"""``ionolander synthetic``: write the synthetic Chapman test volume (issue C1, #12)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from ionolander.cli import register_command
from ionolander.processing import synthetic
from ionolander.processing.grid import GridSpec

log = logging.getLogger("ionolander.processing")

GRIDS = {
    "2.5x5": GridSpec(lat_step=2.5, lon_step=5.0),
    "1x1": GridSpec(lat_step=1.0, lon_step=1.0),
}
FORMATS = ("raw", "netcdf", "zarr")


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Write the deterministic synthetic Chapman volume (8-bit .raw + .json, NetCDF and/or Zarr)."
    )
    shape = parser.add_mutually_exclusive_group()
    shape.add_argument(
        "--size", type=int, default=128, help="cube size N for an N x N x N volume (default 128)"
    )
    shape.add_argument(
        "--grid",
        choices=sorted(GRIDS),
        help="use a common-grid resolution (80-1000 km, 10 km step) instead of a cube",
    )
    parser.add_argument("--seed", type=int, default=synthetic.DEFAULT_SEED, help="random seed")
    parser.add_argument(
        "--format",
        choices=FORMATS,
        action="append",
        help="output format (repeatable; default: all three)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output path without extension (default: data/synthetic/volume-<size or grid>)",
    )


def _run(args: argparse.Namespace) -> int:
    grid = GRIDS[args.grid] if args.grid else None
    label = args.grid if args.grid else str(args.size)
    out: Path = args.out or Path("data") / "synthetic" / f"volume-{label}"
    ds = synthetic.synthetic_dataset(size=args.size, seed=args.seed, grid=grid)

    for fmt in args.format or FORMATS:
        if fmt == "raw":
            meta = synthetic.write_raw(ds, out)
            log.info(
                "wrote %s (%d bytes, sha256 %s...)",
                out.with_suffix(".raw"),
                meta["bytes"],
                meta["sha256"][:16],
            )
        elif fmt == "netcdf":
            log.info("wrote %s", synthetic.write_netcdf(ds, out.with_suffix(".nc")))
        else:
            log.info("wrote %s", synthetic.write_zarr(ds, out.with_suffix(".zarr")))
    return 0


register_command("synthetic", _configure, _run)
