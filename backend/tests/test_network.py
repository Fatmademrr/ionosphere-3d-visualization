"""Data-access smoke tests against the real services (issue #18).

Skipped by default: they need the network, take tens of seconds and depend on services outside
our control. Run them with ``IONOLANDER_NETWORK_TESTS=1 pytest -m network`` before an ingestion
run or when a source changes its layout. Each test fetches one small sample into a temporary
raw archive, parses it with the production parser and checks a known property of the event, so
the recipes in ``docs/data-sources.md`` stay reproducible.

Sources that need an account are skipped unless the account is configured: CDDIS needs NASA
Earthdata credentials (``EARTHDATA_USERNAME``/``EARTHDATA_PASSWORD`` or ``~/.netrc``), Madrigal
needs the ``MADRIGAL_USER_*`` identity variables. DLR IMPC has no automated access (registered
manual download), so it has no test here.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from ionolander.ingest.archive import RawArchive
from ionolander.ingest.compression import open_text
from ionolander.ingest.ionex import parse_ionex

pytestmark = pytest.mark.network

STORM_DAY = date(2024, 5, 10)  # Kp 9-, Dst about -400 nT the next day
LEGACY_DAY = date(2015, 3, 17)  # St Patrick's Day storm, legacy .Z file names


def _ionex(entry_path: Path):
    with open_text(entry_path) as handle:
        return parse_ionex(handle.read(), entry_path.name)


def test_gssc_igs_final_ionex(tmp_path: Path) -> None:
    from ionolander.ingest.gssc import GsscGimDownloader

    archive = RawArchive(tmp_path)
    entries = GsscGimDownloader("igs").download(STORM_DAY, archive, product="final")
    assert len(entries) == 1
    maps = _ionex(archive.root / entries[0].path)
    assert maps.tec.shape[1:] == (71, 73)  # 87.5..-87.5 by 2.5, -180..180 by 5
    assert maps.tec.shape[0] >= 13
    assert np.nanmax(maps.tec) > 80  # storm-time daytime VTEC


def test_gssc_legacy_compressed_name(tmp_path: Path) -> None:
    from ionolander.ingest.gssc import GsscGimDownloader

    archive = RawArchive(tmp_path)
    entries = GsscGimDownloader("igs").download(LEGACY_DAY, archive, product="final")
    assert entries[0].filename.endswith(".Z")  # pre-2022 short names, Unix compress
    maps = _ionex(archive.root / entries[0].path)
    assert np.isfinite(maps.tec).mean() > 0.99


@pytest.mark.parametrize("centre", ["cod", "upc"])
def test_gssc_other_centres(tmp_path: Path, centre: str) -> None:
    from ionolander.ingest.gssc import GsscGimDownloader

    archive = RawArchive(tmp_path)
    entries = GsscGimDownloader(centre).download(STORM_DAY, archive)
    maps = _ionex(archive.root / entries[0].path)
    assert maps.tec.shape[0] >= 12


def test_cddis_igs_final_ionex(tmp_path: Path) -> None:
    from ionolander.ingest.cddis import CddisGimDownloader, Credentials

    if Credentials.discover() is None:
        pytest.skip("no NASA Earthdata credentials (EARTHDATA_USERNAME/PASSWORD or ~/.netrc)")
    archive = RawArchive(tmp_path)
    entries = CddisGimDownloader().download(STORM_DAY, archive, product="final")
    maps = _ionex(archive.root / entries[0].path)
    assert maps.tec.shape[1:] == (71, 73)


def test_gfz_kp_and_f107(tmp_path: Path) -> None:
    from ionolander.ingest.indices import IndexDownloader, parse_gfz_json

    archive = RawArchive(tmp_path)
    downloader = IndexDownloader()
    month = STORM_DAY.replace(day=1)
    kp = parse_gfz_json(
        (archive.root / downloader.gfz("kp", month, archive).path).read_text(), "kp"
    )
    f107 = parse_gfz_json(
        (archive.root / downloader.gfz("f107", month, archive).path).read_text(), "f107"
    )
    assert np.nanmax(kp.values) >= 8.6  # Kp 9- on 10/11 May 2024
    assert 150 < np.nanmax(f107.values) < 300


def test_kyoto_dst(tmp_path: Path) -> None:
    from ionolander.ingest.indices import IndexDownloader, parse_wdc_dst

    archive = RawArchive(tmp_path)
    entry = IndexDownloader().dst(STORM_DAY.replace(day=1), archive)
    series = parse_wdc_dst((archive.root / entry.path).read_text(), entry.product)
    assert np.nanmin(series.values) < -300


def test_madrigal_lists_mapgps_files() -> None:
    pytest.importorskip("madrigalWeb", reason="needs the [madrigal] extra")
    if not all(os.environ.get(f"MADRIGAL_USER_{k}") for k in ("FULLNAME", "EMAIL", "AFFILIATION")):
        pytest.skip(
            "Madrigal asks for a user identity: set MADRIGAL_USER_FULLNAME/EMAIL/AFFILIATION"
        )
    from ionolander.ingest.madrigal import MadrigalWebClient

    files = MadrigalWebClient().list_vtec_files(STORM_DAY)
    assert files, "no MAPGPS VTEC file listed for the storm day"
