"""REST API (S5) on two small demo datasets (a storm and its quiet pair) built in a temporary data dir."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ionolander.api.app import create_app
from ionolander.api.data import downsample_volume, lod_shape
from ionolander.processing.grid import GridSpec
from ionolander.processing.pipeline import make_demo
from ionolander.processing.store import open_product

COARSE = GridSpec(lat_step=5.0, lon_step=10.0, alt_step_km=20.0, time_step_minutes=60.0)
STORM, QUIET = "t-storm__demo__5x10", "t-quiet__demo__5x10"

EVENTS = """
version: 1
events:
  - id: t-quiet
    name: Test quiet day
    type: quiet
    start: 2024-05-09
    end: 2024-05-09
    pair: t-storm
    indices:
      days:
        2024-05-09: {kp_max: 2.0, f107: 220.0, dst_min: 5}
  - id: t-storm
    name: Test storm
    type: storm
    start: 2024-05-10
    end: 2024-05-10
    pair: t-quiet
    indices:
      days:
        2024-05-10: {kp_max: 8.7, f107: 220.0, dst_min: -400}
"""


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("api-data")
    (root / "events.yaml").write_text(EVENTS, encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("IONOLANDER_DATA_DIR", str(root))
        mp.delenv("IONOLANDER_EVENTS", raising=False)
        mp.setenv("IONOLANDER_FRONTEND_DIST", str(root / "no-client"))
        mp.delenv("IONOLANDER_READONLY", raising=False)
        for event_id in ("t-quiet", "t-storm"):
            make_demo(event_id, grid=COARSE)
        yield root


@pytest.fixture(scope="module")
def client(data_dir: Path) -> TestClient:
    return TestClient(create_app())


@pytest.fixture(scope="module")
def storm(data_dir: Path):  # type: ignore[no-untyped-def]
    return open_product(data_dir / "products" / f"{STORM}.zarr")


def test_health_and_system(client: TestClient) -> None:
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["datasets"] == 2 and health["hint"] is None
    assert client.get("/api/compute").json()["device"] in ("cpu", "cuda", "metal")
    assert set(client.get("/api/grid").json()["presets"]) == {"2.5x5", "1x1"}
    sources = {s["name"]: s for s in client.get("/api/sources").json()}
    assert sources["igs-gim"]["download"] and sources["igs-gim"]["merge"]["priority"] == 0
    root = client.get("/").json()
    assert root["docs"] == "/api/docs"
    assert client.get("/api/openapi.json").status_code == 200


def test_events_and_datasets(client: TestClient) -> None:
    events = {e["id"]: e for e in client.get("/api/events").json()}
    assert events["t-storm"]["datasets"] == [STORM] and events["t-storm"]["pair"] == "t-quiet"
    assert events["t-storm"]["indices"]["2024-05-10"]["kp_max"] == 8.7
    assert client.get("/api/events/t-quiet").json()["type"] == "quiet"
    assert client.get("/api/events/nope").status_code == 404
    assert [d["id"] for d in client.get("/api/datasets").json()] == [QUIET, STORM]
    assert [d["id"] for d in client.get("/api/datasets?event=t-storm").json()] == [STORM]
    assert client.get("/api/datasets?kind=observed").json() == []
    detail = client.get(f"/api/datasets/{STORM}").json()
    assert len(detail["times"]) == 24 and detail["times"][0] == "2024-05-10T00:00:00Z"
    assert detail["axes"]["lat"] == {"start": -90.0, "step": 5.0, "size": 37}
    assert detail["volume"]["bytes"] == COARSE.voxels_per_epoch
    assert detail["sources"] == ["synthetic-gim", "synthetic-dense"] and len(detail["inputs"]) == 2
    assert client.get("/api/datasets/nope").status_code == 404


def test_volume_binary(client: TestClient, storm) -> None:  # type: ignore[no-untyped-def]
    r = client.get(f"/api/datasets/{STORM}/volume?t=5", headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert r.headers["x-volume-shape"] == ",".join(map(str, COARSE.volume_shape))
    assert r.headers["x-time"] == "2024-05-10T05:00:00Z" and r.headers["x-log-range"] == "8,13"
    body = r.content  # the test client decodes gzip
    expected = storm["ne_q8"].isel(time=5).values
    np.testing.assert_array_equal(
        np.frombuffer(body, np.uint8).reshape(COARSE.volume_shape), expected
    )
    again = client.get(
        f"/api/datasets/{STORM}/volume?t=5", headers={"if-none-match": r.headers["etag"]}
    )
    assert again.status_code == 304
    lod = client.get(f"/api/datasets/{STORM}/volume?t=2024-05-10T05:10:00Z&lod=1")
    shape = tuple(int(x) for x in lod.headers["x-volume-shape"].split(","))
    assert shape == lod_shape(COARSE.volume_shape, 1) == downsample_volume(expected, 1).shape
    assert len(lod.content) == int(np.prod(shape)) and lod.headers["x-epoch"] == "5"
    assert client.get(f"/api/datasets/{STORM}/volume?t=99").status_code == 404
    assert client.get(f"/api/datasets/{STORM}/volume?t=yesterday").status_code == 400


def test_maps(client: TestClient, storm, data_dir: Path) -> None:  # type: ignore[no-untyped-def]
    m = client.get(f"/api/datasets/{STORM}/map?var=vtec_volume&t=3").json()
    assert m["shape"] == [37, 36] and len(m["values"]) == 37 * 36 and m["units"] == "TECU"
    np.testing.assert_allclose(
        np.array(m["values"], float), storm["vtec_volume"].isel(time=3).values.ravel(), atol=1e-3
    )
    raw = client.get(f"/api/datasets/{STORM}/map?var=fof2&t=3&format=f32")
    assert (
        len(raw.content) == 37 * 36 * 4 and json.loads(raw.headers["x-map-info"])["var"] == "fof2"
    )
    csv = client.get(f"/api/datasets/{STORM}/map?var=vtec&t=3&format=csv").text
    header = [line for line in csv.splitlines() if line.startswith("#")]
    assert any(line.startswith("# attribution: synthetic-gim") for line in header)
    assert any("model-based estimate" in line for line in header)
    rows = csv.splitlines()[len(header) :]
    assert rows[0] == "lat,lon,value" and len(rows) == 1 + 37 * 36

    quiet = open_product(data_dir / "products" / f"{QUIET}.zarr")
    delta = client.get(f"/api/datasets/{STORM}/map?var=vtec_volume&t=3&delta=pair").json()
    assert delta["reference_dataset"] == QUIET and delta["reference_time"] == "2024-05-09T03:00:00Z"
    expected = storm["vtec_volume"].isel(time=3).values - quiet["vtec_volume"].isel(time=3).values
    np.testing.assert_allclose(np.array(delta["values"], float), expected.ravel(), atol=2e-3)
    pct = client.get(f"/api/datasets/{STORM}/map?var=vtec_volume&t=3&delta={QUIET}&mode=pct").json()
    assert pct["units"] == "%"
    assert client.get(f"/api/datasets/{STORM}/map?var=nope").status_code == 404
    assert client.get(f"/api/datasets/{STORM}/map?format=xml").status_code == 400
    assert client.get(f"/api/datasets/{STORM}/map?var=flag&delta=pair").status_code == 400


def test_profile_series_and_timeline(client: TestClient) -> None:
    p = client.get(f"/api/datasets/{STORM}/profile?lat=39.9&lon=32.8&t=12").json()
    assert (p["lat"], p["lon"]) == (40.0, 30.0) and len(p["ne"]) == COARSE.nalt
    peak = p["alt"][int(np.argmax([v or 0 for v in p["ne"]]))]
    assert abs(peak - p["hmf2"]) <= 2 * COARSE.alt_step_km  # 8-bit levels can tie next to the peak
    assert set(p["products"]) == {"synthetic-gim", "synthetic-dense"}
    s = client.get(f"/api/datasets/{STORM}/series?lat=40&lon=30&var=vtec,hmf2&compare=pair").json()
    assert len(s["series"]["vtec"]) == 24 and set(s["series"]) == {"vtec", "hmf2"}
    assert s["reference"]["dataset"] == QUIET and len(s["reference"]["series"]["vtec"]) == 24
    assert client.get(f"/api/datasets/{STORM}/series?lat=0&lon=0&var=bogus").status_code == 404
    t = client.get(f"/api/datasets/{STORM}/timeline").json()
    assert len(t["vtec_mean"]) == 24 and max(t["kp"]) == pytest.approx(8.7)
    assert all(0 < m <= x for m, x in zip(t["vtec_mean"], t["vtec_max"], strict=True))


def test_slant_and_skymap(client: TestClient) -> None:
    s = client.get(
        f"/api/datasets/{STORM}/slant?lat=40&lon=30&az=0,90,180,270,0&el=90,45,30,20,10&t=12"
    ).json()
    zenith = s["stec"][0]
    p = client.get(f"/api/datasets/{STORM}/profile?lat=40&lon=30&t=12").json()
    assert zenith == pytest.approx(
        p["vtec_volume"], rel=0.03
    )  # a vertical ray sees the column's VTEC
    assert s["stec"][-1] > 1.5 * zenith  # low elevations cross more ionosphere
    ratio = np.array(s["stec"]) / np.array(s["stec_single_layer"])
    assert np.all(
        (ratio > 0.85) & (ratio < 1.15)
    )  # the 3D integral agrees with the Eq. 3 thin shell
    assert all(d > 0 for d in s["delay_l1_m"])
    sky = client.get(
        f"/api/datasets/{STORM}/skymap?lat=40&lon=30&t=12&az_step=30&el_step=20"
    ).json()
    assert len(sky["stec"]) == 12 and len(sky["stec"][0]) == len(sky["el"])
    assert client.get(f"/api/datasets/{STORM}/slant?lat=0&lon=0&az=0&el=0").status_code == 400
    assert client.get(f"/api/datasets/{STORM}/slant?lat=0&lon=0&az=0,1&el=5,6,7").status_code == 400


def test_indices_without_archive(client: TestClient) -> None:
    assert client.get("/api/indices?event=t-storm").status_code == 404
    assert client.get("/api/indices").status_code == 400


def test_demo_endpoint_respects_readonly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IONOLANDER_READONLY", "1")
    assert client.post("/api/demo?event=t-quiet").status_code == 403
    monkeypatch.delenv("IONOLANDER_READONLY")
    assert client.post("/api/demo?event=nope").status_code == 404
    built = client.post("/api/demo?event=t-quiet").json()["built"]
    assert built[0]["id"] == "t-quiet__demo__2.5x5"


def test_serves_the_built_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>IONOLANDER</title>", encoding="utf-8")
    monkeypatch.setenv("IONOLANDER_FRONTEND_DIST", str(dist))
    client = TestClient(create_app())
    assert "IONOLANDER" in client.get("/").text
    assert client.get("/api/health").json()["status"] == "ok"


def test_gzip_helper_is_deterministic() -> None:
    from ionolander.api.data import gzip_bytes

    assert gzip_bytes(b"abc" * 100) == gzip_bytes(b"abc" * 100)
    assert gzip.decompress(gzip_bytes(b"xyz")) == b"xyz"


# -- validation (ionolander validate) ------------------------------------------------------------------


def test_validate_passes_on_a_demo_dataset(storm) -> None:  # type: ignore[no-untyped-def]
    from ionolander.processing.validate import validate

    report = validate(storm, STORM, max_epochs=6)
    assert report.passed, [c for c in report.checks if not c.passed]
    assert {c.requirement for c in report.checks} == {"NFR-1", "NFR-3", "NFR-4"}
    assert report.consistency["rel_rms"] < 0.01  # 8-bit log quantization alone stays well under 5 %
    dense = next(r for r in report.products if r["source"] == "synthetic-dense")
    assert dense["bias_tecu"] == pytest.approx(1.0, abs=0.3)  # the bias the demo product carries
    assert dense["rmse_debiased_tecu"] < dense["rmse_tecu"]


def test_validate_flags_an_inconsistent_volume(storm) -> None:  # type: ignore[no-untyped-def]
    from ionolander.processing.validate import validate

    broken = storm.copy()
    q = broken["ne_q8"].values.astype(np.int16)
    broken["ne_q8"] = (broken["ne_q8"].dims, np.clip(q + 20, 0, 255).astype(np.uint8) * (q > 0))
    report = validate(broken, STORM, max_epochs=3, latency=False)
    nfr1 = next(c for c in report.checks if c.requirement == "NFR-1")
    assert not nfr1.passed and nfr1.value > 1.0  # 20 levels = x2.5 in Ne


def test_validate_cli(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from ionolander.cli import main

    assert main(["validate", "--dataset", STORM, "--epochs", "4", "--no-latency", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["passed"] and payload[0]["dataset_id"] == STORM
    assert main(["validate", "--dataset", "nope"]) == 2
