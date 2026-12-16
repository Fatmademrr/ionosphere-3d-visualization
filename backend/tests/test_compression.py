"""Unix compress (.Z) decoder and compressed-file helpers (issue #22)."""

from __future__ import annotations

import gzip
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from ionolander.ingest.compression import (
    check_lzw_integrity,
    decompress_lzw,
    open_text,
    read_bytes,
)

FIXTURES = Path(__file__).parent / "fixtures"
COMPRESS = shutil.which("compress")


def test_fixture_decodes_to_the_plain_file() -> None:
    plain = (FIXTURES / "tiny_synthetic.INX").read_bytes()
    assert decompress_lzw((FIXTURES / "tiny_synthetic.INX.Z").read_bytes()) == plain
    with open_text(FIXTURES / "tiny_synthetic.INX.Z") as handle:
        assert handle.read().encode() == plain


@pytest.mark.skipif(COMPRESS is None, reason="the compress program is not installed")
@pytest.mark.parametrize("kind", ["text", "repetitive", "random"])
def test_matches_the_compress_program(tmp_path: Path, kind: str) -> None:
    rng = random.Random(1)
    data = {
        "text": "".join(f"line {i} value {i * i % 977}\n" for i in range(20_000)).encode(),
        "repetitive": b"ab" * 400_000,
        # random bytes fill the table and make compress emit CLEAR codes
        "random": bytes(rng.getrandbits(8) for _ in range(400_000)),
    }[kind]
    src = tmp_path / "data.bin"
    src.write_bytes(data)
    compressed = subprocess.run(
        [COMPRESS, "-f", "-c", str(src)], capture_output=True, check=False
    ).stdout
    assert compressed[:2] == b"\x1f\x9d"
    assert decompress_lzw(compressed) == data


def test_rejects_other_formats_and_corrupt_streams(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="magic"):
        decompress_lzw(b"PK\x03\x04")
    with pytest.raises(ValueError, match="code size"):
        decompress_lzw(b"\x1f\x9d\x08abc")
    with pytest.raises(ValueError, match="corrupt"):
        decompress_lzw(b"\x1f\x9d\x90\xff\xff\xff\xff")
    bad = tmp_path / "x.Z"
    bad.write_bytes(b"\x1f\x9d\x90")
    with pytest.raises(ValueError):
        check_lzw_integrity(bad)


def test_read_bytes_by_suffix(tmp_path: Path) -> None:
    plain = tmp_path / "a.txt"
    plain.write_bytes(b"hello")
    gz = tmp_path / "a.txt.gz"
    gz.write_bytes(gzip.compress(b"hello"))
    assert read_bytes(plain) == read_bytes(gz) == b"hello"
    assert (
        read_bytes(FIXTURES / "tiny_synthetic.INX.Z")
        == (FIXTURES / "tiny_synthetic.INX").read_bytes()
    )
