"""ESA GSSC FTP mirror for IGS and analysis-centre GIMs, and the CDDIS fallback (issue #22)."""

from __future__ import annotations

import ftplib
import gzip
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from ionolander.ingest.archive import RawArchive
from ionolander.ingest.cddis import CddisGimDownloader
from ionolander.ingest.gssc import GsscGimDownloader, select_file
from ionolander.ingest.registry import (
    DownloadError,
    NotAvailableError,
    get_downloader,
    load_builtin_sources,
)

FIXTURES = Path(__file__).parent / "fixtures"
DAY = date(2024, 5, 10)
LISTING_2024 = [
    "COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz",
    "IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz",
    "IGS0OPSRAP_20241310000_01D_02H_GIM.INX.gz",
    "UPC0OPSRAP_20241310000_01D_01H_GIM.INX.gz",
    "UPC0OPSRAP_20241310000_01D_15M_GIM.INX.gz",
    "igsg1310.24i.Z",
]


class FakeFtp:
    """Records calls; serves ``files`` from the day directory; fails ``fail_times`` times first."""

    def __init__(self, files: dict[str, bytes], state: dict[str, Any]) -> None:
        self.files, self.state = files, state

    def login(self) -> None:
        if self.state["fail_times"] > 0:
            self.state["fail_times"] -= 1
            raise OSError("connection reset")

    def cwd(self, path: str) -> None:
        self.state["cwd"].append(path)
        if not self.files:
            raise ftplib.error_perm("550 no such directory")

    def nlst(self) -> list[str]:
        self.state["calls"] += 1
        return sorted(self.files)

    def retrbinary(self, cmd: str, callback: Callable[[bytes], Any]) -> None:
        self.state["calls"] += 1
        callback(self.files[cmd.split(" ", 1)[1]])

    def voidcmd(self, cmd: str) -> str:
        return "213 20240528162600"

    def quit(self) -> None:
        pass


def fake(
    files: dict[str, bytes], fail_times: int = 0
) -> tuple[Callable[[], FakeFtp], dict[str, Any]]:
    state: dict[str, Any] = {"calls": 0, "cwd": [], "fail_times": fail_times}
    return (lambda: FakeFtp(files, state)), state


def gim_bytes() -> bytes:
    return gzip.compress((FIXTURES / "tiny_synthetic.INX").read_bytes())


def test_select_file_prefers_long_names_and_fine_sampling() -> None:
    assert (
        select_file(LISTING_2024, "igs", "final", DAY)
        == "IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz"
    )
    assert (
        select_file(LISTING_2024, "upc", "rapid", DAY)
        == "UPC0OPSRAP_20241310000_01D_15M_GIM.INX.gz"
    )
    assert select_file(LISTING_2024, "cod", "rapid", DAY) is None
    legacy = ["codg0760.15i.Z", "igsg0760.15i.Z", "igsg0770.15i.Z"]
    assert select_file(legacy, "igs", "final", date(2015, 3, 17)) == "igsg0760.15i.Z"
    assert select_file(legacy, "igs", "final", date(2016, 3, 16)) is None  # year must match too


def test_download_stores_the_file_with_provenance(tmp_path: Path) -> None:
    files = dict.fromkeys(LISTING_2024, b"")
    files["COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz"] = gim_bytes()
    factory, state = fake(files)
    archive = RawArchive(tmp_path)

    (entry,) = GsscGimDownloader("cod", ftp_factory=factory).download(DAY, archive)

    assert entry.source == "cod-gim" and entry.product == "final"
    assert entry.path == "cod-gim/final/2024/131/COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz"
    assert (
        entry.url
        == "ftp://gssc.esa.int/gnss/products/ionex/2024/131/COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz"
    )
    assert entry.extra["mirror"] == "ESA GSSC"
    assert entry.extra["publication_delay_hours"] == pytest.approx(17 * 24 + 16.43, abs=0.01)
    assert state["cwd"][0] == "/gnss/products/ionex/2024/131"


def test_second_run_does_not_connect(tmp_path: Path) -> None:
    files = {"COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz": gim_bytes()}
    factory, state = fake(files)
    archive = RawArchive(tmp_path)
    GsscGimDownloader("cod", ftp_factory=factory).download(DAY, archive)
    calls = state["calls"]
    GsscGimDownloader("cod", ftp_factory=factory).download(DAY, archive)
    assert state["calls"] == calls


def test_transient_errors_are_retried_and_corrupt_files_rejected(tmp_path: Path) -> None:
    files = {"COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz": gim_bytes()}
    factory, _ = fake(files, fail_times=2)
    sleeps: list[float] = []
    GsscGimDownloader("cod", ftp_factory=factory, sleep=sleeps.append).download(
        DAY, RawArchive(tmp_path / "a")
    )
    assert sleeps == [2.0, 4.0]

    factory, _ = fake({"COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz": b"not gzip"})
    with pytest.raises(DownloadError, match="gzip"):
        GsscGimDownloader("cod", ftp_factory=factory).download(DAY, RawArchive(tmp_path / "b"))
    assert not list((tmp_path / "b").rglob("*.gz"))  # nothing archived


def test_missing_product_or_day(tmp_path: Path) -> None:
    factory, _ = fake({"IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz": gim_bytes()})
    with pytest.raises(NotAvailableError, match="no esa-gim"):
        GsscGimDownloader("esa", ftp_factory=factory).download(DAY, RawArchive(tmp_path))
    factory, _ = fake({})
    with pytest.raises(NotAvailableError, match="no directory"):
        GsscGimDownloader("igs", ftp_factory=factory).download(DAY, RawArchive(tmp_path))


def test_legacy_compress_files_are_checked_and_stored(tmp_path: Path) -> None:
    files = {"igsg0760.15i.Z": (FIXTURES / "tiny_synthetic.INX.Z").read_bytes()}
    factory, _ = fake(files)
    (entry,) = GsscGimDownloader("igs", ftp_factory=factory).download(
        date(2015, 3, 17), RawArchive(tmp_path)
    )
    assert entry.extra["compression"] == "compress"


def test_cddis_falls_back_to_the_mirror_without_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("EARTHDATA_USERNAME", raising=False)
    monkeypatch.delenv("EARTHDATA_PASSWORD", raising=False)
    monkeypatch.setenv("NETRC", str(tmp_path / "no-netrc"))
    factory, _ = fake({"IGS0OPSFIN_20241310000_01D_02H_GIM.INX.gz": gim_bytes()})
    downloader = CddisGimDownloader(fallback=GsscGimDownloader("igs", ftp_factory=factory))

    (entry,) = downloader.download(DAY, RawArchive(tmp_path / "raw"))

    assert entry.source == "igs-gim" and entry.extra["mirror"] == "ESA GSSC"


def test_analysis_centres_are_registered() -> None:
    load_builtin_sources()
    for centre in ("cod", "jpl", "esa", "upc", "emr", "cas"):
        assert isinstance(get_downloader(f"{centre}-gim"), GsscGimDownloader)
    igs = get_downloader("igs-gim")
    assert isinstance(igs, CddisGimDownloader) and isinstance(igs.fallback, GsscGimDownloader)
