#!/usr/bin/env python3
"""Weighted decision matrix for the client-technology ADR (issue C6).

Usage: ``python score.py docs/decisions/client-technology-scores.json``. The JSON holds ``criteria`` (name -> weight)
and ``scores`` (option -> criterion -> 0..5 or null). Weights must sum to 1. A null score (measurement from C5 not
available yet) is reported and makes the option's total *provisional*: totals are computed over the known criteria only,
re-normalised, and flagged.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def compute(data: dict) -> list[dict]:
    weights = data["criteria"]
    if not math.isclose(sum(weights.values()), 1.0, abs_tol=1e-9):
        raise ValueError(f"weights must sum to 1, got {sum(weights.values()):.3f}")
    results = []
    for option, scores in data["scores"].items():
        unknown = [c for c in weights if scores.get(c) is None]
        for c, v in scores.items():
            if c not in weights:
                raise ValueError(f"{option}: unknown criterion {c!r}")
            if v is not None and not 0 <= v <= 5:
                raise ValueError(f"{option}/{c}: score {v} outside 0..5")
        known = {c: w for c, w in weights.items() if c not in unknown}
        if not known:
            raise ValueError(f"{option}: no scores at all")
        total = sum(weights[c] * scores[c] for c in known) / sum(known.values())
        results.append(
            {"option": option, "total": total, "provisional": bool(unknown), "missing": unknown}
        )
    return sorted(results, key=lambda r: r["total"], reverse=True)


def render(results: list[dict]) -> str:
    lines = ["| Rank | Option | Weighted score (0-5) | Status |", "| --- | --- | --- | --- |"]
    for i, r in enumerate(results, 1):
        status = (
            "provisional, missing: " + ", ".join(r["missing"]) if r["provisional"] else "complete"
        )
        lines.append(f"| {i} | {r['option']} | {r['total']:.2f} | {status} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scores", type=Path)
    args = parser.parse_args()
    print(render(compute(json.loads(args.scores.read_text(encoding="utf-8")))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
