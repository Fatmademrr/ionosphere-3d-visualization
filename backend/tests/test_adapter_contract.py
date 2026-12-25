"""Adapter interface and provenance schema (issue #20): every adapter passes the same contract."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from ionolander.ingest.adapter import (
    OPTIONAL_ATTRS,
    QUALITY_FLAGS,
    REQUIRED_ATTRS,
    Provenance,
    SourceAdapter,
    check_adapter_contract,
    publication_delay_hours,
)
from ionolander.ingest.archive import RawArchive, sha256_of
from ionolander.ingest.dataset import SchemaError, validate
from ionolander.ingest.dummy import DummyAdapter
from ionolander.ingest.impc import ImpcAdapter
from ionolander.ingest.ionex import IonexAdapter
from tests.test_impc import write_impc_pair

FIXTURES = Path(__file__).parent / "fixtures"


def test_dummy_adapter_round_trip_through_the_archive(tmp_path: Path) -> None:
    archive = RawArchive(tmp_path / "raw")
    adapter = DummyAdapter()

    ds = adapter.ingest([date(2015, 3, 17), date(2015, 3, 18)], archive)
    again = adapter.ingest([date(2015, 3, 17), date(2015, 3, 18)], archive)

    assert ds.sizes == {"time": 8, "lat": 3, "lon": 4}
    assert len(archive.entries()) == 2  # idempotent: the second ingest stored nothing
    assert again.identical(ds)
    assert np.isnan(ds["vtec"].sel(lat=60, lon=90)).all()  # missing cells stay NaN


def test_dummy_adapter_passes_the_contract(tmp_path: Path) -> None:
    archive = RawArchive(tmp_path / "raw")
    entries = DummyAdapter().download(date(2024, 5, 10), archive)
    ds = check_adapter_contract(DummyAdapter(), [archive.root / e.path for e in entries], archive)
    assert ds.attrs["source_sha256"] == entries[0].sha256
    assert ds.attrs["retrieved_at"] == entries[0].retrieved_at
    assert ds.attrs["publication_delay_hours"] == 0.0


def test_ionex_and_impc_adapters_pass_the_contract(tmp_path: Path) -> None:
    ionex = sorted(FIXTURES.glob("*.INX*"))
    check_adapter_contract(IonexAdapter("igs"), ionex[:1])
    check_adapter_contract(ImpcAdapter(), write_impc_pair(tmp_path))


def test_every_dataset_carries_the_provenance_fields(tmp_path: Path) -> None:
    ds = check_adapter_contract(IonexAdapter("igs"), sorted(FIXTURES.glob("*.INX.gz")))
    for key in REQUIRED_ATTRS:
        assert ds.attrs.get(key), key
    assert ds.attrs["quality_flag"] in QUALITY_FLAGS
    assert {"version", "publication_delay_hours", "licence", "attribution"} <= set(ds.attrs)
    assert set(OPTIONAL_ATTRS) >= {"version", "publication_delay_hours"}


def test_contract_catches_a_wrong_checksum(tmp_path: Path) -> None:
    class Lying(DummyAdapter):
        def read(self, paths, *, archive=None):  # type: ignore[no-untyped-def]
            ds = super().read(paths, archive=archive)
            ds.attrs["source_sha256"] = "0" * 64
            return ds

    archive = RawArchive(tmp_path / "raw")
    entries = Lying().download(date(2024, 5, 10), archive)
    with pytest.raises(AssertionError, match="source_sha256"):
        check_adapter_contract(Lying(), [archive.root / e.path for e in entries])


def test_validator_rejects_bad_provenance(tmp_path: Path) -> None:
    archive = RawArchive(tmp_path / "raw")
    entries = DummyAdapter().download(date(2024, 5, 10), archive)
    ds = DummyAdapter().read([archive.root / e.path for e in entries])
    ds.attrs["quality_flag"] = "excellent"
    ds.attrs["source_sha256"] = "abc"
    problems = validate(ds)
    assert any("quality_flag" in p for p in problems)
    assert any("SHA-256" in p for p in problems)
    del ds.attrs["source_sha256"]
    with pytest.raises(SchemaError, match="source_sha256"):
        from ionolander.ingest.dataset import validate_or_raise

        validate_or_raise(ds)


def test_provenance_round_trip_and_checks() -> None:
    p = Provenance(
        source="igs-gim",
        product="final",
        retrieved_at="2026-12-15T00:00:00+00:00",
        source_files=("a.gz", "b.gz"),
        source_sha256=("1" * 64, "2" * 64),
        quality_flag="final",
        publication_delay_hours=410.5,
    )
    assert Provenance.from_attrs(p.to_attrs()) == p
    with pytest.raises(ValueError, match="quality_flag"):
        Provenance("s", "p", "t", ("a",), quality_flag="great")
    with pytest.raises(ValueError, match="one checksum per"):
        Provenance("s", "p", "t", ("a", "b"), source_sha256=("1" * 64,))


def test_publication_delay_is_counted_from_the_end_of_the_day() -> None:
    from datetime import UTC, datetime

    assert publication_delay_hours(date(2024, 5, 10), datetime(2024, 5, 11, 6, tzinfo=UTC)) == 6.0


def test_default_epochs_follow_the_cadence() -> None:
    epochs = DummyAdapter().available_epochs(date(2024, 5, 10))
    assert len(epochs) == 4 and epochs[1].hour == 6


def test_sources_without_downloader_explain_how_to_add_files(tmp_path: Path) -> None:
    from ionolander.ingest.registry import NotAvailableError

    with pytest.raises(NotAvailableError, match="ionolander import"):
        ImpcAdapter().download(date(2024, 5, 10), RawArchive(tmp_path))


def test_provenance_of_unarchived_files_is_computed(tmp_path: Path) -> None:
    path = tmp_path / "x.txt"
    path.write_text("abc")

    class Local(SourceAdapter):
        name = "local"

        def read(self, paths, *, archive=None):  # type: ignore[no-untyped-def]
            raise NotImplementedError

    p = Local().provenance([path], product="default")
    assert p.source_sha256 == (sha256_of(path),)
    assert p.retrieved_at.endswith("+00:00")
