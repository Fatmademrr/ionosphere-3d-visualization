from datetime import date

import pytest

from ionolander import events
from ionolander.cli import main
from ionolander.ingest import registry
from ionolander.ingest.archive import RawArchive


class DummyDownloader:
    """Stands in for a real downloader; counts 'network' calls and follows the idempotence contract."""

    calls = 0

    def download(self, day, archive, *, product=None):
        product = product or "final"
        name = f"dummy{day:%Y%m%d}.dat"
        existing = archive.find("dummy", product, day, name)
        if existing:
            return [existing]
        if day == date(2015, 3, 18):
            raise registry.NotAvailableError("not published yet")
        DummyDownloader.calls += 1
        entry, _ = archive.store(
            source="dummy", product=product, day=day, filename=name, data=day.isoformat().encode()
        )
        return [entry]


@pytest.fixture(autouse=True)
def dummy_source(monkeypatch):
    DummyDownloader.calls = 0
    monkeypatch.setattr(registry, "_SOURCES", {"dummy": DummyDownloader})
    monkeypatch.setattr(registry, "BUILTIN_SOURCE_MODULES", ())
    two_days = events.Event("test-event", "Test", date(2015, 3, 16), date(2015, 3, 17))
    monkeypatch.setattr(events, "load_catalogue", lambda: {"test-event": two_days})


def run(tmp_path, *extra):
    return main(["ingest", "--source", "dummy", "--archive-root", str(tmp_path), *extra])


def test_ingest_event_downloads_each_day(tmp_path):
    assert run(tmp_path, "--event", "test-event") == 0
    assert DummyDownloader.calls == 2
    assert len(RawArchive(tmp_path).entries()) == 2


def test_running_twice_does_not_redownload_or_duplicate(tmp_path):
    run(tmp_path, "--event", "test-event")
    assert run(tmp_path, "--event", "test-event") == 0
    assert DummyDownloader.calls == 2
    archive = RawArchive(tmp_path)
    assert len(archive.entries()) == 2
    assert len(archive.manifest_path.read_text().splitlines()) == 2


def test_missing_day_is_reported_but_other_days_continue(tmp_path, caplog):
    code = run(tmp_path, "--date", "2015-03-17", "--date", "2015-03-18")
    assert code == 1
    assert len(RawArchive(tmp_path).entries()) == 1
    assert "not available" in caplog.text


def test_unknown_source_and_event_give_exit_code_2(tmp_path, caplog):
    assert (
        main(
            ["ingest", "--source", "nope", "--event", "test-event", "--archive-root", str(tmp_path)]
        )
        == 2
    )
    assert "unknown source" in caplog.text
    assert run(tmp_path, "--event", "missing") == 2


def test_verify_archive_detects_corruption(tmp_path):
    run(tmp_path, "--event", "test-event")
    assert main(["verify-archive", "--archive-root", str(tmp_path)]) == 0
    entry = RawArchive(tmp_path).entries()[0]
    path = tmp_path / entry.path
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    assert main(["verify-archive", "--archive-root", str(tmp_path)]) == 1
