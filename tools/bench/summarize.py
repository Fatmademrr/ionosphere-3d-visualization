#!/usr/bin/env python3
"""Turn benchmark result files into the markdown comparison table (issue C5).

Usage: ``python summarize.py docs/benchmarks/results`` reads ``*.json`` files produced by ``harness.js``
(``schemaVersion`` key) and ``measure_build.py`` (``totalBytes`` key). With several runs of one prototype the
median of each metric is reported, which is what the procedure asks for.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path


def collect(folder: Path) -> dict[str, dict[str, list[float]]]:
    metrics: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        label = data.get("label")
        if not label:
            continue
        if "schemaVersion" in data:
            metrics[label]["fps"].append(data["fpsMean"])
            metrics[label]["fps_min"].append(data["fpsMin"])
            metrics[label]["ttfi_ms"].append(data["timeToFirstImageMs"])
        elif "totalBytes" in data:
            metrics[label]["build_mb"].append(data["totalBytes"] / 1e6)
            metrics[label]["download_mb"].append(data["totalGzipBytes"] / 1e6)
    return metrics


def table(metrics: dict[str, dict[str, list[float]]]) -> str:
    columns = [
        ("fps", "FPS (mean)", "{:.1f}"),
        ("fps_min", "FPS (min)", "{:.1f}"),
        ("ttfi_ms", "Time to first image (ms)", "{:.0f}"),
        ("build_mb", "Build (MB)", "{:.1f}"),
        ("download_mb", "Download gzip (MB)", "{:.1f}"),
    ]
    lines = [
        "| Prototype | Runs | " + " | ".join(c[1] for c in columns) + " |",
        "| --- | --- | " + " | ".join("---" for _ in columns) + " |",
    ]
    for label in sorted(metrics):
        runs = max((len(v) for k, v in metrics[label].items() if k == "fps"), default=0)
        cells = [
            fmt.format(statistics.median(metrics[label][key])) if metrics[label].get(key) else "n/a"
            for key, _, fmt in columns
        ]
        lines.append(f"| {label} | {runs} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(table(collect(args.folder)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
