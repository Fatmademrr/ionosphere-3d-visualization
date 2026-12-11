#!/usr/bin/env python3
"""Measure the build/download size of a prototype's production build (issue C5).

Usage: ``python measure_build.py <dist-dir> [--label cesium] [--out build-cesium.json]``.
Reports total bytes and the gzip-compressed bytes of every file (what a browser would download with
``Content-Encoding: gzip``), plus the largest files. Static assets that the prototype fetches at run time
(e.g. Cesium's Workers/Assets folders, Unity ``.data``/``.wasm``) must be inside ``<dist-dir>``.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path


def measure(dist: Path, top: int = 5) -> dict:
    files = sorted(p for p in dist.rglob("*") if p.is_file())
    if not files:
        raise FileNotFoundError(f"no files in {dist}")
    rows = []
    for path in files:
        data = path.read_bytes()
        rows.append(
            {
                "path": path.relative_to(dist).as_posix(),
                "bytes": len(data),
                "gzip": len(gzip.compress(data, 6, mtime=0)),
            }
        )
    return {
        "files": len(rows),
        "totalBytes": sum(r["bytes"] for r in rows),
        "totalGzipBytes": sum(r["gzip"] for r in rows),
        "largest": sorted(rows, key=lambda r: r["bytes"], reverse=True)[:top],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dist", type=Path)
    parser.add_argument("--label", default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = measure(args.dist)
    result["label"] = args.label or args.dist.resolve().name
    text = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
