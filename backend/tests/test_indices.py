"""Space-weather index readers (issue #27) with synthetic files in the real formats.

No real Dst data are used: WDC Kyoto data may not be redistributed.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest

from ionolander.ingest.archive import RawArchive
from ionolander.ingest.indices import (
    IndexDownloader,
    IndexFormatError,
    indices_dataset,
    load_event_indices,
    load_indices,
    parse_gfz_json,
    parse_wdc_dst,
    write_indices_csv,
)


def gfz_json(field: str, start: str, values: list[float], step_hours: int) -> str:
    t0 = np.datetime64(start)
    times = [str(t0 + np.timedelta64(step_hours * k, "h")) + "Z" for k in range(len(values))]
    payload = {
        field: values,
        "datetime": times,
        "meta": {"license": "CC BY 4.0", "source": "GFZ Potsdam"},
    }
    if field in ("Kp", "ap"):
        payload["status"] = ["def"] * len(values)
    return json.dumps(payload)


def wdc_line(day: date, hourly: list[int], base: int = 0) -> str:
    """One synthetic WDC Dst record (120 columns)."""
    head = f"DST{day:%y%m}*{day:%d}PPX1{day.year // 100:02d}{base:4d}"
    mean = round(sum(v for v in hourly if v != 9999) / max(1, sum(v != 9999 for v in hourly)))
    return head + "".join(f"{v:4d}" for v in hourly) + f"{mean:4d}"


def test_wdc_dst_parser_handles_touching_negatives_base_and_missing() -> None:
    hourly = [-5] * 20 + [-131, -157, 9999, -339]
    text = (
        wdc_line(date(2024, 5, 10), hourly)
        + "\n"
        + wdc_line(date(2024, 5, 11), [-3] * 24, base=-1)
        + "\n[Created at ...]\n"
    )
    assert "-131-157" in text  # values touch: only column positions can split them

    s = parse_wdc_dst(text, "provisional")

    assert s.times.size == 48 and str(s.times[0]) == "2024-05-10T00:00:00"
    assert s.values[20] == -131 and s.values[23] == -339
    assert np.isnan(s.values[22])
    assert s.values[24] == -103  # base -1 (hundreds of nT) plus -3
    assert set(s.status) == {"provisional"}


def test_wdc_parser_rejects_other_text() -> None:
    with pytest.raises(IndexFormatError):
        parse_wdc_dst("<html>not found</html>")


def test_gfz_parser_and_missing_values() -> None:
    s = parse_gfz_json(gfz_json("Kp", "2024-05-10T00:00", [2.667, -1.0, 8.667], 3), "kp")
    assert s.cadence_hours == 3.0 and np.isnan(s.values[1]) and s.values[2] == 8.667
    f = parse_gfz_json(gfz_json("Fobs", "2024-05-10T00:00", [223.4], 24), "f107")
    assert f.cadence_hours == 24.0
    with pytest.raises(IndexFormatError):
        parse_gfz_json('{"foo": 1}', "kp")


def test_hourly_dataset_spreads_coarse_values_over_their_intervals() -> None:
    series = {
        "kp": parse_gfz_json(gfz_json("Kp", "2024-05-10T00:00", [1, 2, 3, 4, 5, 6, 7, 8], 3), "kp"),
        "f107": parse_gfz_json(gfz_json("Fobs", "2024-05-10T00:00", [223.4], 24), "f107"),
        "dst": parse_wdc_dst(wdc_line(date(2024, 5, 10), list(range(-1, -25, -1))), "provisional"),
    }
    ds = indices_dataset(series, date(2024, 5, 10), date(2024, 5, 11))
    assert ds.sizes["time"] == 48
    np.testing.assert_array_equal(ds.kp.values[:7], [1, 1, 1, 2, 2, 2, 3])
    assert ds.f107.values[23] == pytest.approx(223.4) and np.isnan(ds.f107.values[24])
    assert ds.dst.values[5] == -6 and np.isnan(ds.dst.values[30])
    assert np.isnan(ds.ap.values).all()  # not loaded -> all missing, still present
    assert ds.kp.attrs["native_cadence_hours"] == 3.0


class FakeResponse:
    def __init__(self, status: int, text: str, url: str) -> None:
        self.status_code, self.text, self.url = status, text, url
        self.content = text.encode()


class FakeSession:
    """GFZ answers with synthetic JSON; Kyoto has only a provisional file."""

    def __init__(self) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[str] = []

    def get(
        self, url: str, params: dict[str, str] | None = None, timeout: object = None
    ) -> FakeResponse:
        self.calls.append(url)
        if "kp.gfz.de" in url:
            assert params is not None
            field, start = params["index"], params["start"][:16]
            days = 31
            if field == "Fobs":
                return FakeResponse(
                    200, gfz_json(field, start, [200.0 + k for k in range(days)], 24), url
                )
            return FakeResponse(
                200, gfz_json(field, start, [float(k % 9) for k in range(8 * days)], 3), url
            )
        if "dst_provisional" in url:
            month = [wdc_line(date(2024, 5, d), [-10 * d] * 24) for d in range(1, 32)]
            return FakeResponse(200, "\n".join(month) + "\n", url)
        return FakeResponse(404, "not found", url)


def test_load_indices_downloads_archives_and_is_idempotent(tmp_path: Path) -> None:
    session = FakeSession()
    archive = RawArchive(tmp_path)
    downloader = IndexDownloader(session, now=lambda: datetime(2026, 12, 15, tzinfo=UTC))  # type: ignore[arg-type]

    ds = load_indices(date(2024, 5, 10), date(2024, 5, 11), archive, downloader=downloader)
    n_calls = len(session.calls)
    again = load_indices(date(2024, 5, 10), date(2024, 5, 11), archive, downloader=downloader)

    assert len(session.calls) == n_calls  # complete months are not fetched again
    assert ds.equals(again)
    assert ds.sizes["time"] == 48
    assert ds.dst.values[0] == -100 and ds.f107.values[30] == pytest.approx(210.0)
    assert ds.dst.attrs["status"] == "provisional"
    assert {e.source for e in archive.entries()} == {"gfz-kp", "kyoto-dst"}
    assert len(ds.attrs["source_sha256"].split(",")) == 4
    assert "CC BY 4.0" in ds.attrs["licence"] and "non-commercial" in ds.attrs["licence"]


def test_event_indices_in_one_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalogue = Path(__file__).resolve().parents[2] / "data" / "events.yaml"
    monkeypatch.setenv("IONOLANDER_EVENTS", str(catalogue))
    downloader = IndexDownloader(FakeSession(), now=lambda: datetime(2026, 12, 15, tzinfo=UTC))  # type: ignore[arg-type]

    ds = load_event_indices(
        "storm-2024-05", RawArchive(tmp_path), margin_days=0, downloader=downloader
    )

    assert ds.attrs["event_id"] == "storm-2024-05"
    assert str(ds.time.values[0])[:10] == "2024-05-10" and ds.sizes["time"] == 48
    csv = write_indices_csv(ds, tmp_path / "x.csv").read_text().splitlines()
    assert csv[0] == "time,kp,ap,f107,dst" and len(csv) == 49


def test_old_provisional_dst_is_upgraded_to_final(tmp_path: Path) -> None:
    archive = RawArchive(tmp_path)
    session = FakeSession()
    IndexDownloader(session, now=lambda: datetime(2024, 7, 1, tzinfo=UTC)).dst(
        date(2024, 5, 1), archive
    )  # type: ignore[arg-type]

    class FinalNow(FakeSession):
        def get(self, url, params=None, timeout=None):  # type: ignore[no-untyped-def]
            return super().get(url.replace("dst_final", "dst_provisional"), params, timeout)

    later = FinalNow()
    entry = IndexDownloader(later, now=lambda: datetime(2026, 12, 15, tzinfo=UTC)).dst(
        date(2024, 5, 1), archive
    )  # type: ignore[arg-type]
    assert entry.product == "final"
    assert all("dst_final" in u or "provisional" in u for u in later.calls)
