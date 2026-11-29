from datetime import UTC, date, datetime

import pytest

from ionolander.ingest.archive import ChecksumMismatch, RawArchive, sha256_of

DAY = date(2015, 3, 17)  # day of year 76


def store(archive, data=b"hello", filename="f.gz", **kw):
    return archive.store(
        source="igs-gim", product="final", day=DAY, filename=filename, data=data, **kw
    )


def test_layout_uses_source_product_year_doy(tmp_path):
    archive = RawArchive(tmp_path)
    entry, created = store(archive, url="https://example.test/f.gz")
    assert created
    assert entry.path == "igs-gim/final/2015/076/f.gz"
    assert (tmp_path / entry.path).read_bytes() == b"hello"
    assert entry.sha256 == sha256_of(tmp_path / entry.path)
    assert entry.size == 5
    assert entry.url == "https://example.test/f.gz"


def test_manifest_records_retrieval_metadata(tmp_path):
    archive = RawArchive(tmp_path)
    when = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    entry, _ = store(archive, retrieved_at=when, extra={"solution": "final"})
    reloaded = RawArchive(tmp_path).entries()
    assert reloaded == [entry]
    assert reloaded[0].retrieved_at == when.isoformat()
    assert reloaded[0].extra == {"solution": "final"}


def test_storing_identical_content_is_a_noop(tmp_path):
    archive = RawArchive(tmp_path)
    first, created_first = store(archive)
    second, created_second = store(archive)
    assert created_first and not created_second
    assert second == first
    assert len(archive.entries()) == 1
    assert len(archive.manifest_path.read_text().splitlines()) == 1


def test_different_content_never_overwrites(tmp_path):
    archive = RawArchive(tmp_path)
    store(archive, data=b"original")
    with pytest.raises(ChecksumMismatch):
        store(archive, data=b"changed")
    assert (tmp_path / "igs-gim/final/2015/076/f.gz").read_bytes() == b"original"
    assert not list((tmp_path / "igs-gim/final/2015/076").glob(".part-*"))


def test_stored_files_are_read_only(tmp_path):
    archive = RawArchive(tmp_path)
    entry, _ = store(archive)
    assert not (tmp_path / entry.path).stat().st_mode & 0o222


def test_find_returns_entry_only_when_checksum_matches(tmp_path):
    archive = RawArchive(tmp_path)
    entry, _ = store(archive)
    assert archive.find("igs-gim", "final", DAY, "f.gz") == entry
    assert archive.find("igs-gim", "final", DAY, "other.gz") is None
    path = tmp_path / entry.path
    path.chmod(0o644)
    path.write_bytes(b"corrupted")
    assert archive.find("igs-gim", "final", DAY, "f.gz") is None


def test_store_from_path_with_move(tmp_path):
    archive = RawArchive(tmp_path / "raw")
    download = tmp_path / "download.tmp"
    download.write_bytes(b"payload")
    entry, created = store(archive, data=download, move=True)
    assert created
    assert not download.exists()
    assert (tmp_path / "raw" / entry.path).read_bytes() == b"payload"


def test_recovers_file_present_without_manifest_entry(tmp_path):
    archive = RawArchive(tmp_path)
    entry, _ = store(archive)
    archive.manifest_path.unlink()
    fresh = RawArchive(tmp_path)
    recovered, created = store(fresh)
    assert created  # manifest entry recreated; file untouched
    assert recovered.sha256 == entry.sha256


def test_verify_reports_missing_and_corrupted_files(tmp_path):
    archive = RawArchive(tmp_path)
    a, _ = store(archive, filename="a.gz")
    b, _ = store(archive, filename="b.gz", data=b"bbb")
    assert archive.verify() == []
    (tmp_path / a.path).chmod(0o644)
    (tmp_path / a.path).write_bytes(b"x")
    (tmp_path / b.path).chmod(0o644)
    (tmp_path / b.path).unlink()
    problems = archive.verify()
    assert f"checksum mismatch: {a.path}" in problems
    assert f"missing: {b.path}" in problems


@pytest.mark.parametrize("bad", ["", "..", "a/b", "a\\b"])
def test_rejects_unsafe_path_components(tmp_path, bad):
    with pytest.raises(ValueError):
        RawArchive(tmp_path).path_for("igs-gim", "final", DAY, bad)
