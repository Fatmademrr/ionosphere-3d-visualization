"""Event catalogue: loading, validation and the real data/events.yaml (issue #10)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ionolander import events
from ionolander.cli import main

REPO_CATALOGUE = Path(__file__).resolve().parents[2] / "data" / "events.yaml"

VALID = """
events:
  - id: quiet-a
    name: Quiet day
    type: quiet
    start: 2015-03-10
    end: 2015-03-10
    pair: storm-a
    products:
      igs-gim: {available: true, ingestible: true}
  - id: storm-a
    name: Storm
    type: storm
    start: 2015-03-17
    end: 2015-03-18
    pair: quiet-a
    notes: two days
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "events.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# --- loading and validation ---------------------------------------------------------------------


def test_load_valid_catalogue(tmp_path: Path) -> None:
    catalogue = events.load_catalogue(write(tmp_path, VALID))
    storm = catalogue["storm-a"]
    assert storm.type == "storm" and storm.pair == "quiet-a"
    assert storm.dates() == [date(2015, 3, 17), date(2015, 3, 18)]
    assert catalogue["quiet-a"].products["igs-gim"] == events.ProductCoverage(True, True, "")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("id: storm-a", "id: quiet-a", "duplicate event id"),
        ("type: storm", "type: flare", "type must be one of"),
        ("end: 2015-03-18", "end: 2015-03-16", "is before start"),
        ("start: 2015-03-17", "start: 2015-03-17T00:00:00Z", "got a timestamp"),
        ("start: 2015-03-17", "start: yesterday", "expected an ISO date"),
        ("    pair: storm-a\n", "    pair: nobody\n", "unknown event 'nobody'"),
        ("    type: storm", "    type: quiet", "are both quiet events"),
        (
            "{available: true, ingestible: true}",
            "{available: maybe}",
            "expected true, false or null",
        ),
        ("    name: Storm\n", "", "missing name"),
    ],
)
def test_invalid_catalogue_is_rejected(tmp_path: Path, old: str, new: str, message: str) -> None:
    assert old in VALID
    with pytest.raises(events.CatalogueError, match=message):
        events.load_catalogue(write(tmp_path, VALID.replace(old, new, 1)))


def test_pair_must_point_back(tmp_path: Path) -> None:
    text = VALID + (
        "  - id: storm-b\n    name: Other\n    type: storm\n"
        "    start: 2024-05-10\n    end: 2024-05-11\n    pair: quiet-a\n"
    )
    with pytest.raises(events.CatalogueError, match="must pair back"):
        events.load_catalogue(write(tmp_path, text))


def test_missing_file_has_a_helpful_message(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="IONOLANDER_EVENTS"):
        events.load_catalogue(tmp_path / "nope.yaml")


def test_catalogue_path_search_order(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(events.ENV_EVENTS, raising=False)
    monkeypatch.delenv(events.ENV_DATA_DIR, raising=False)
    monkeypatch.chdir(tmp_path)
    assert events.catalogue_path() == Path("data/events.yaml")
    data_dir = tmp_path / "elsewhere"
    data_dir.mkdir()
    monkeypatch.setenv(events.ENV_DATA_DIR, str(data_dir))
    # no catalogue in the data directory and none in ./data: report the data directory
    assert events.catalogue_path() == data_dir / "events.yaml"
    (tmp_path / "data").mkdir()
    write(tmp_path / "data", VALID)
    # a data directory without a catalogue falls back to ./data/events.yaml
    assert events.catalogue_path() == Path("data/events.yaml")
    write(data_dir, VALID)
    assert events.catalogue_path() == data_dir / "events.yaml"
    monkeypatch.setenv(events.ENV_EVENTS, str(tmp_path / "custom.yaml"))
    assert events.catalogue_path() == tmp_path / "custom.yaml"


# --- CLI ----------------------------------------------------------------------------------------


def test_events_command_lists_catalogue(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(events.ENV_EVENTS, str(write(tmp_path, VALID)))
    assert main(["events"]) == 0
    out = capsys.readouterr().out
    assert "quiet-a" in out and "2015-03-17 .. 2015-03-18" in out


def test_ingest_reports_a_missing_catalogue(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv(events.ENV_EVENTS, str(tmp_path / "nope.yaml"))
    code = main(
        ["ingest", "--source", "igs-gim", "--event", "storm-a", "--archive-root", str(tmp_path)]
    )
    assert code == 2
    assert "event catalogue not found" in caplog.text


# --- the real catalogue (data/events.yaml) ------------------------------------------------------


@pytest.fixture(scope="module")
def catalogue() -> dict[str, events.Event]:
    return events.load_catalogue(REPO_CATALOGUE)


def test_real_catalogue_has_quiet_days_and_two_storms(catalogue: dict[str, events.Event]) -> None:
    types = [event.type for event in catalogue.values()]
    assert types.count("quiet") >= 1
    assert types.count("storm") >= 2


def test_every_storm_has_a_quiet_reference(catalogue: dict[str, events.Event]) -> None:
    for event in catalogue.values():
        if event.type == "storm":
            assert event.pair is not None, event.id
            assert catalogue[event.pair].type == "quiet"


def test_every_event_has_igs_gim_and_one_more_product(catalogue: dict[str, events.Event]) -> None:
    for event in catalogue.values():
        available = {name for name, cov in event.products.items() if cov.available}
        assert "igs-gim" in available, event.id
        assert len(available) >= 2, event.id


def test_a_quiet_storm_pair_is_fully_ingestible_from_two_products(
    catalogue: dict[str, events.Event],
) -> None:
    """Acceptance criterion of #10: at least one pair is fully covered by two products."""

    def ingestible(event: events.Event) -> set[str]:
        return {n for n, cov in event.products.items() if cov.available and cov.ingestible}

    pairs = [
        (event, catalogue[event.pair])
        for event in catalogue.values()
        if event.type == "storm" and event.pair
    ]
    assert any(len(ingestible(storm) & ingestible(quiet)) >= 2 for storm, quiet in pairs)


def test_existing_event_ids_are_kept(catalogue: dict[str, events.Event]) -> None:
    # Referenced from the README, docs/ingestion.md and tests.
    assert {"storm-2015-03", "storm-2024-05"} <= set(catalogue)
