"""``ionolander synthetic``: the synthetic Chapman test volume (issue #12).

Ported from the ``ionolander-test`` branch; the other processing commands (``process``, ``demo``,
``datasets``, ``device``, ``validate``) are added here with their own issues.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ionolander.cli import register_command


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
