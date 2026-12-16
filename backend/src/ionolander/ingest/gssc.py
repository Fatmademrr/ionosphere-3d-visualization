"""GIM downloader for the ESA GSSC mirror (anonymous FTP), for IGS and analysis-centre maps.

The European Space Agency's GNSS Science Support Centre mirrors the IGS ionosphere products::

    ftp://gssc.esa.int/gnss/products/ionex/<YYYY>/<DDD>/

Recent days use IGS long names (``COD0OPSFIN_20241310000_01D_01H_GIM.INX.gz``); days before the
long-name switch (27 November 2022) use legacy short names compressed with Unix compress
(``codg0760.15i.Z``). No account is needed, which makes the mirror the default route for the
analysis-centre GIMs and the fallback for the IGS combined GIM when no Earthdata (CDDIS)
credentials are configured.

The day directory is listed once per download, the best matching file is fetched with retries,
checked (gzip CRC or a full LZW decode) and stored in the raw archive with its URL and the file
time on the server (``MDTM``), from which the publication delay is recorded.
"""

from __future__ import annotations

import contextlib
import ftplib
import logging
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

from ionolander.ingest.adapter import publication_delay_hours
from ionolander.ingest.archive import ManifestEntry, RawArchive
from ionolander.ingest.compression import check_gzip_integrity, check_lzw_integrity
from ionolander.ingest.ionex import _LONG, _SHORT, GIM_CENTRES, sampling_minutes
from ionolander.ingest.registry import DownloadError, NotAvailableError, register_source

log = logging.getLogger("ionolander.ingest.gssc")

HOST = "gssc.esa.int"
ROOT = "/gnss/products/ionex"
DEFAULT_PRODUCT_ORDER = ("final", "rapid")
TRANSIENT = (OSError, EOFError, ftplib.error_temp)


class FtpLike(Protocol):
    def login(self) -> Any: ...
    def cwd(self, path: str) -> Any: ...
    def nlst(self) -> list[str]: ...
    def retrbinary(self, cmd: str, callback: Callable[[bytes], Any]) -> Any: ...
    def voidcmd(self, cmd: str) -> str: ...
    def quit(self) -> Any: ...


def day_directory(day: date) -> str:
    return f"{ROOT}/{day.year:04d}/{day.timetuple().tm_yday:03d}"


def select_file(names: list[str], centre: str, product: str, day: date) -> str | None:
    """Best file of ``centre`` and ``product`` among a directory listing.

    Long names win over legacy short names; among long names the finest time sampling wins
    (UPC publishes 15-minute and 1-hour rapid maps, for example).
    """
    info = GIM_CENTRES[centre]
    solution = "FIN" if product == "final" else "RAP"
    doy = day.timetuple().tm_yday
    long_names = []
    for name in names:
        m = _LONG.match(name)
        if (
            m
            and m["ac"].upper() == info.code
            and m["sol"].upper() == solution
            and int(m["y"]) == day.year
            and int(m["doy"]) == doy
        ):
            long_names.append(name)
    if long_names:
        return min(long_names, key=lambda n: (sampling_minutes(n) or 1e9, n))
    prefix = info.final_short if product == "final" else info.rapid_short
    if prefix is None:
        return None
    for name in sorted(names):
        m = _SHORT.match(name)
        if (
            m
            and m["prefix"].lower() == prefix
            and int(m["doy"]) == doy
            and int(m["yy"]) == day.year % 100
        ):
            return name
    return None


class GsscGimDownloader:
    """Downloads one analysis centre's GIM files from the ESA GSSC FTP mirror (idempotent)."""

    def __init__(
        self,
        centre: str = "igs",
        *,
        ftp_factory: Callable[[], FtpLike] | None = None,
        max_attempts: int = 4,
        backoff_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if centre not in GIM_CENTRES:
            raise ValueError(
                f"unknown analysis centre {centre!r}; use one of {sorted(GIM_CENTRES)}"
            )
        self.centre = centre
        self.source = f"{centre}-gim"
        self._ftp_factory = ftp_factory or (lambda: ftplib.FTP(HOST, timeout=60))
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._now = now

    def download(
        self, day: date, archive: RawArchive, *, product: str | None = None
    ) -> list[ManifestEntry]:
        candidates = (product,) if product else DEFAULT_PRODUCT_ORDER
        for candidate in candidates:
            if candidate not in DEFAULT_PRODUCT_ORDER:
                raise ValueError(f"unknown product {candidate!r}; use final or rapid")
        for candidate in candidates:  # offline first: a second run must not touch the network
            existing = [
                e
                for e in archive.entries()
                if (e.source, e.product, e.date) == (self.source, candidate, day.isoformat())
                and archive.find(self.source, candidate, day, e.filename)
            ]
            if existing:
                return existing

        names = self._retry(lambda ftp: ftp.nlst(), day, "list")
        for candidate in candidates:
            name = select_file(names, self.centre, candidate, day)
            if name:
                return [self._download_one(day, candidate, name, archive)]
        raise NotAvailableError(
            f"no {self.source} {'/'.join(candidates)} file for {day} on ftp://{HOST}{day_directory(day)}/"
        )

    # -- internals -----------------------------------------------------------------------------

    def _retry(self, action: Callable[[FtpLike], Any], day: date, what: str) -> Any:
        for attempt in range(1, self.max_attempts + 1):
            ftp: FtpLike | None = None
            try:
                ftp = self._ftp_factory()
                ftp.login()
                try:
                    ftp.cwd(day_directory(day))
                except ftplib.error_perm as exc:
                    raise NotAvailableError(
                        f"no directory {day_directory(day)} on {HOST}: {exc}"
                    ) from exc
                return action(ftp)
            except ftplib.error_perm as exc:
                raise DownloadError(f"FTP {what} refused: {exc}") from exc
            except TRANSIENT as exc:
                if attempt >= self.max_attempts:
                    raise DownloadError(
                        f"FTP {what} failed after {attempt} attempts: {exc}"
                    ) from exc
                delay = self.backoff_seconds * 2 ** (attempt - 1)
                log.warning(
                    "FTP %s failed (%s); retry %d/%d in %.0fs",
                    what,
                    exc,
                    attempt,
                    self.max_attempts,
                    delay,
                )
                self._sleep(delay)
            finally:
                if ftp is not None:
                    with contextlib.suppress(Exception):  # closing a broken connection
                        ftp.quit()
        raise DownloadError(f"FTP {what} failed")  # pragma: no cover

    def _download_one(
        self, day: date, product: str, name: str, archive: RawArchive
    ) -> ManifestEntry:
        tmp_dir = archive.root / ".downloads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / f"{name}.part"

        def fetch(ftp: FtpLike) -> datetime | None:
            with tmp.open("wb") as handle:
                ftp.retrbinary(f"RETR {name}", handle.write)
            try:
                stamp = ftp.voidcmd(f"MDTM {name}").split()[-1]
                return datetime.strptime(stamp[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
            except Exception:
                return None

        try:
            published = self._retry(fetch, day, f"download of {name}")
            try:
                (check_lzw_integrity if name.endswith(".Z") else check_gzip_integrity)(tmp)
            except ValueError as exc:
                raise DownloadError(str(exc)) from exc
            url = f"ftp://{HOST}{day_directory(day)}/{name}"
            entry, _ = archive.store(
                source=self.source,
                product=product,
                day=day,
                filename=name,
                data=tmp,
                url=url,
                retrieved_at=self._now(),
                extra={
                    "solution": product,
                    "format": "IONEX",
                    "compression": "compress" if name.endswith(".Z") else "gzip",
                    "mirror": "ESA GSSC",
                    "analysis_centre": GIM_CENTRES[self.centre].code,
                    # file time on the mirror: an upper bound of the publication time
                    "mirror_file_time": published.isoformat() if published else None,
                    "publication_delay_hours": publication_delay_hours(day, published)
                    if published
                    else None,
                },
                move=True,
            )
            log.info("stored %s", entry.path)
            return entry
        finally:
            Path(tmp).unlink(missing_ok=True)


def _downloader_factory(centre: str) -> Callable[[], GsscGimDownloader]:
    return lambda: GsscGimDownloader(centre)


for _key in GIM_CENTRES:
    if _key != "igs":  # igs-gim is registered by the CDDIS module, with this mirror as fallback
        register_source(f"{_key}-gim", _downloader_factory(_key))
