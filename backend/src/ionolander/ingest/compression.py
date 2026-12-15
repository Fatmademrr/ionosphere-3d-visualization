"""Helpers for compressed source files (issue D3)."""

from __future__ import annotations

import gzip
import zlib
from pathlib import Path
from typing import IO


def check_gzip_integrity(path: Path) -> None:
    """Read the whole gzip stream so a truncated or corrupt download is detected (CRC check).

    Raises ``ValueError`` with a clear message instead of the various gzip/zlib/EOF errors.
    """
    try:
        with gzip.open(path, "rb") as handle:
            while handle.read(1 << 20):
                pass
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError(f"{path.name} is not a valid gzip file ({exc})") from exc


def open_text(path: Path, encoding: str = "ascii") -> IO[str]:
    """Open a (possibly gzip-compressed) text file for reading; used by parsers such as D4.

    Legacy ``.Z`` (Unix compress) files are not supported by the Python standard library.
    """
    suffix = path.suffix.lower()
    if suffix == ".z":
        raise NotImplementedError(
            f"{path.name}: legacy .Z (compress) archives are not supported; "
            "use the .gz product (long file names)"
        )
    if suffix == ".gz":
        return gzip.open(path, "rt", encoding=encoding)
    return path.open("rt", encoding=encoding)
