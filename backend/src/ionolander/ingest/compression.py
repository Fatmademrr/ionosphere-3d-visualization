"""Helpers for compressed source files: gzip (``.gz``) and Unix compress (``.Z``).

IONEX files published before the IGS long-name switch (GPS week 2238, 27 November 2022) exist
only as Unix ``compress`` archives such as ``igsg0760.15i.Z``. Python's standard library cannot
read them, so :func:`decompress_lzw` implements the format (LZW, 9 to 16 bit codes, block mode).
"""

from __future__ import annotations

import gzip
import io
import zlib
from pathlib import Path
from typing import IO

LZW_MAGIC = b"\x1f\x9d"
_CLEAR = 256


def decompress_lzw(data: bytes) -> bytes:
    """Decompress a Unix ``compress`` (.Z) stream.

    Follows ``ncompress``/``gzip``: codes are packed least significant bit first, start at 9 bits
    and grow to the limit in the header; in block mode code 256 clears the table. Codes are
    written in groups of eight, so after a width change or a clear the reader skips to the end of
    the current group (``n_bits`` bytes) before reading on.
    """
    if len(data) < 3 or data[:2] != LZW_MAGIC:
        raise ValueError("not a Unix compress (.Z) stream: bad magic number")
    flags = data[2]
    max_bits = flags & 0x1F
    block_mode = bool(flags & 0x80)
    if not 9 <= max_bits <= 16:
        raise ValueError(f"unsupported .Z code size {max_bits} bits")
    max_max_code = 1 << max_bits

    payload = data[3:] + b"\x00\x00\x00"  # padding so three bytes can always be read
    total_bits = (len(data) - 3) * 8
    table: list[bytes] = [bytes([i]) for i in range(256)] + [b""] * (max_max_code - 256)
    n_bits = 9
    max_code = (1 << n_bits) - 1
    mask = max_code
    free_ent = 257 if block_mode else 256
    pos = 0  # bit position of the next code
    group_start = 0  # bit position where codes of the current width began
    out = io.BytesIO()
    previous = b""

    def align(position: int) -> int:
        group = n_bits * 8
        return group_start + -(-(position - group_start) // group) * group

    while pos + n_bits <= total_bits:
        if free_ent > max_code:
            pos = group_start = align(pos)
            n_bits += 1
            max_code = max_max_code if n_bits == max_bits else (1 << n_bits) - 1
            mask = (1 << n_bits) - 1
            continue
        byte = pos >> 3
        code = (
            (payload[byte] | payload[byte + 1] << 8 | payload[byte + 2] << 16) >> (pos & 7)
        ) & mask
        pos += n_bits

        if not previous:
            if code >= 256:
                raise ValueError("corrupt .Z stream: first code is not a literal")
            previous = table[code]
            out.write(previous)
            continue
        if code == _CLEAR and block_mode:
            pos = group_start = align(pos)
            n_bits = 9
            max_code = (1 << n_bits) - 1
            mask = max_code
            free_ent = 256  # the next code adds a dummy entry at 256, like the compressor
            continue
        if code < free_ent:
            entry = table[code]
        elif code == free_ent:  # the KwKwK case: the code being defined right now
            entry = previous + previous[:1]
        else:
            raise ValueError(f"corrupt .Z stream: code {code} beyond table size {free_ent}")
        out.write(entry)
        if free_ent < max_max_code:
            table[free_ent] = previous + entry[:1]
            free_ent += 1
        previous = entry
    return out.getvalue()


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


def check_lzw_integrity(path: Path) -> None:
    """Decompress a ``.Z`` file completely; raises ``ValueError`` if it is not a valid stream."""
    data = path.read_bytes()
    if not decompress_lzw(data):
        raise ValueError(f"{path.name} decompresses to nothing")


def read_bytes(path: Path) -> bytes:
    """Contents of a raw file, decompressed according to its suffix (``.gz``, ``.Z`` or none)."""
    suffix = path.suffix
    if suffix.lower() == ".gz":
        with gzip.open(path, "rb") as handle:
            return handle.read()
    if suffix == ".Z":
        return decompress_lzw(path.read_bytes())
    return path.read_bytes()


def open_text(path: Path, encoding: str = "ascii") -> IO[str]:
    """Open a (possibly gzip- or compress-compressed) text file for reading."""
    suffix = path.suffix
    if suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding=encoding)
    if suffix == ".Z":
        return io.StringIO(decompress_lzw(path.read_bytes()).decode(encoding))
    return path.open("rt", encoding=encoding)
