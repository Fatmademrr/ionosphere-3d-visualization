import gzip
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_synthetic_volume as msv
import measure_build
import summarize


def test_volume_is_deterministic_and_has_chapman_peak():
    a, b = msv.synthetic_volume(32), msv.synthetic_volume(32)
    assert a.shape == (32, 32, 32) and a.dtype == np.uint8
    assert (a == b).all()
    profile = a[:, 16, 16]  # equator-ish column at lon ~0 (sub-solar)
    peak_alt = 80 + (1000 - 80) * int(np.argmax(profile)) / 31
    assert abs(peak_alt - 300) < 40
    assert a.max() > 200 and a.min() < 20


def test_night_side_is_weaker_than_day_side_at_the_peak():
    v = msv.synthetic_volume(64)
    peak = int(np.argmax(v[:, 32, 32]))
    assert v[peak, 32, 32] > v[peak, 32, 0]  # lon 0 (day) vs lon -180 (night)


def test_write_volume_records_checksum(tmp_path):
    meta = msv.write_volume(16, tmp_path / "vol")
    raw = (tmp_path / "vol.raw").read_bytes()
    assert len(raw) == 16**3 == meta["bytes"]
    assert hashlib.sha256(raw).hexdigest() == meta["sha256"]
    assert json.loads((tmp_path / "vol.json").read_text())["size"] == 16


def test_measure_build_counts_bytes_and_gzip(tmp_path):
    (tmp_path / "a.js").write_bytes(b"x" * 10_000)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(bytes(range(256)) * 4)
    result = measure_build.measure(tmp_path)
    assert result["files"] == 2 and result["totalBytes"] == 11_024
    assert result["totalGzipBytes"] < result["totalBytes"]
    assert result["largest"][0]["path"] == "a.js"
    assert len(gzip.compress(b"x" * 10_000, 6, mtime=0)) == result["largest"][0]["gzip"]


def test_summarize_uses_median_of_runs(tmp_path):
    for fps in (30.0, 60.0, 50.0):
        (tmp_path / f"run{fps}.json").write_text(
            json.dumps(
                {
                    "schemaVersion": 1,
                    "label": "three",
                    "fpsMean": fps,
                    "fpsMin": fps / 2,
                    "timeToFirstImageMs": 900.0,
                }
            )
        )
    (tmp_path / "build.json").write_text(
        json.dumps({"label": "three", "totalBytes": 2_000_000, "totalGzipBytes": 700_000})
    )
    text = summarize.table(summarize.collect(tmp_path))
    assert "| three | 3 | 50.0 | 25.0 | 900 | 2.0 | 0.7 |" in text
