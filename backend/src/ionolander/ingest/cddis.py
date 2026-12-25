"""IGS Global Ionosphere Map (GIM) downloader for NASA CDDIS (issue D3).

Files live at::

    https://cddis.nasa.gov/archive/gnss/products/ionex/<YYYY>/<DDD>/IGS0OPS<FIN|RAP>_<YYYY><DDD>0000_01D_02H_GIM.INX.gz

Access needs a free NASA Earthdata Login account. CDDIS redirects to ``urs.earthdata.nasa.gov``; credentials
come from ``EARTHDATA_USERNAME`` / ``EARTHDATA_PASSWORD`` or from a ``~/.netrc`` entry for that host
(``machine urs.earthdata.nasa.gov login <user> password <pass>``, ``chmod 600``). Credentials are sent only
to the Earthdata host, are never logged and never stored. See ``docs/ingestion.md`` for the access recipe.

Final solutions can take days to about two weeks to appear; rapid solutions come sooner. Without an
explicit product the downloader prefers ``final`` and falls back to ``rapid``.

The registered ``igs-gim`` downloader falls back to the anonymous ESA GSSC mirror
(:mod:`ionolander.ingest.gssc`) when no Earthdata credentials are configured or CDDIS has no
long-name file for the day (days before 27 November 2022 exist only under legacy ``.Z`` names).
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests
from requests.auth import _basic_auth_str
from requests.utils import get_netrc_auth

from ionolander.ingest.archive import ManifestEntry, RawArchive
from ionolander.ingest.compression import check_gzip_integrity
from ionolander.ingest.registry import (
    Downloader,
    DownloadError,
    NotAvailableError,
    register_source,
)

log = logging.getLogger("ionolander.ingest.cddis")

SOURCE = "igs-gim"
BASE_URL = "https://cddis.nasa.gov/archive/gnss/products/ionex"
URS_HOST = "urs.earthdata.nasa.gov"
# Long-name solution identifiers. FIN is confirmed in the CDDIS ionex listing; RAP follows the IGS naming
# convention. TODO(D3 review): confirm RAP once against https://cddis.nasa.gov/archive/gnss/products/ionex/
PRODUCT_PREFIX = {"final": "IGS0OPSFIN", "rapid": "IGS0OPSRAP"}
DEFAULT_PRODUCT_ORDER = ("final", "rapid")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class MissingCredentialsError(DownloadError):
    """No Earthdata credentials found in the environment or ~/.netrc."""


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str = field(repr=False)

    @classmethod
    def discover(cls) -> Credentials | None:
        """Environment variables first, then ``.netrc``. Returns None if neither is set."""
        user = os.environ.get("EARTHDATA_USERNAME")
        password = os.environ.get("EARTHDATA_PASSWORD")
        if user and password:
            return cls(user, password)
        found = get_netrc_auth(f"https://{URS_HOST}")
        return cls(*found) if found else None


class EarthdataSession(requests.Session):
    """Session that authenticates against Earthdata Login after the CDDIS redirect.

    ``requests`` drops the Authorization header on a redirect to another host, which is what we want
    for CDDIS; we then add basic auth again only when the redirect target is the Earthdata host.
    """

    def __init__(self, credentials: Credentials) -> None:
        super().__init__()
        self._credentials = credentials

    def rebuild_auth(self, prepared_request, response):  # type: ignore[no-untyped-def]
        super().rebuild_auth(prepared_request, response)
        if urlparse(prepared_request.url).hostname == URS_HOST:
            prepared_request.headers["Authorization"] = _basic_auth_str(
                self._credentials.username, self._credentials.password
            )


def build_url(day: date, product: str) -> tuple[str, str]:
    """Return ``(url, filename)`` for a product and day."""
    try:
        prefix = PRODUCT_PREFIX[product]
    except KeyError:
        raise ValueError(
            f"unknown product {product!r}; use one of {sorted(PRODUCT_PREFIX)}"
        ) from None
    doy = day.timetuple().tm_yday
    filename = f"{prefix}_{day.year:04d}{doy:03d}0000_01D_02H_GIM.INX.gz"
    return f"{BASE_URL}/{day.year:04d}/{doy:03d}/{filename}", filename


class CddisGimDownloader:
    """Downloads IGS GIM IONEX files into the raw archive (idempotent)."""

    def __init__(
        self,
        session: requests.Session | None = None,
        *,
        max_attempts: int = 4,
        backoff_seconds: float = 2.0,
        min_interval_seconds: float = 1.0,
        timeout: tuple[float, float] = (10.0, 120.0),
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        fallback: Downloader | None = None,
    ) -> None:
        self._session = session
        self.fallback = fallback
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.min_interval_seconds = min_interval_seconds
        self.timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    # -- public API ------------------------------------------------------------------------------

    def download(
        self, day: date, archive: RawArchive, *, product: str | None = None
    ) -> list[ManifestEntry]:
        try:
            return self._download_cddis(day, archive, product)
        except (MissingCredentialsError, NotAvailableError) as exc:
            if self.fallback is None:
                raise
            log.info("CDDIS: %s; trying the ESA GSSC mirror", exc)
            return self.fallback.download(day, archive, product=product)

    def _download_cddis(
        self, day: date, archive: RawArchive, product: str | None
    ) -> list[ManifestEntry]:
        candidates = (product,) if product else DEFAULT_PRODUCT_ORDER
        for candidate in candidates:  # offline check first: re-running must not touch the network
            _, filename = build_url(day, candidate)
            existing = archive.find(SOURCE, candidate, day, filename)
            if existing:
                log.debug("%s already archived", existing.path)
                return [existing]

        last_error: NotAvailableError | None = None
        for candidate in candidates:
            try:
                return [self._download_one(day, candidate, archive)]
            except NotAvailableError as exc:
                log.info("%s %s not available: %s", candidate, day, exc)
                last_error = exc
        assert last_error is not None
        raise last_error

    # -- internals -------------------------------------------------------------------------------

    def _get_session(self) -> requests.Session:
        if self._session is None:
            credentials = Credentials.discover()
            if credentials is None:
                raise MissingCredentialsError(
                    "no Earthdata credentials: set EARTHDATA_USERNAME and EARTHDATA_PASSWORD or add "
                    f"'machine {URS_HOST} login <user> password <pass>' to ~/.netrc (chmod 600)"
                )
            self._session = EarthdataSession(credentials)
        return self._session

    def _throttle(self) -> None:
        if self._last_request is not None:
            wait = self.min_interval_seconds - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    def _download_one(self, day: date, product: str, archive: RawArchive) -> ManifestEntry:
        url, filename = build_url(day, product)
        session = self._get_session()
        tmp_dir = archive.root / ".downloads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / f"{filename}.part"
        try:
            headers = self._fetch(session, url, tmp)
            try:
                check_gzip_integrity(tmp)
            except ValueError as exc:
                raise DownloadError(str(exc)) from exc
            entry, _ = archive.store(
                source=SOURCE,
                product=product,
                day=day,
                filename=filename,
                data=tmp,
                url=url,
                extra={
                    "solution": product,
                    "format": "IONEX",
                    "compression": "gzip",
                    "http_last_modified": headers.get("Last-Modified"),
                },
                move=True,
            )
            return entry
        finally:
            tmp.unlink(missing_ok=True)

    def _fetch(self, session: requests.Session, url: str, dest: Path) -> dict[str, str]:
        """GET with retry and exponential back-off; streams the body to ``dest``."""
        transient = (
            requests.ConnectionError,
            requests.Timeout,
            requests.exceptions.ChunkedEncodingError,
        )
        for attempt in range(1, self.max_attempts + 1):
            self._throttle()
            try:
                with session.get(url, stream=True, timeout=self.timeout) as response:
                    status = response.status_code
                    if status == 200:
                        self._reject_html(response)
                        with dest.open("wb") as handle:
                            for chunk in response.iter_content(1 << 20):
                                handle.write(chunk)
                        return dict(response.headers)
                    if status == 404:
                        raise NotAvailableError(f"HTTP 404 for {_loggable(url)}")
                    if status in (401, 403):
                        raise DownloadError(
                            f"HTTP {status}: check Earthdata credentials and that the CDDIS "
                            "application is authorized for your account"
                        )
                    if status not in RETRYABLE_STATUS:
                        raise DownloadError(f"unexpected HTTP {status} for {_loggable(url)}")
                    reason = f"HTTP {status}"
                    retry_after = _retry_after(response.headers.get("Retry-After"))
            except transient as exc:
                reason, retry_after = f"network error: {type(exc).__name__}", None
            self._retry_or_raise(attempt, reason, retry_after)
        raise DownloadError(f"gave up after {self.max_attempts} attempts")  # pragma: no cover

    @staticmethod
    def _reject_html(response: requests.Response) -> None:
        if "html" in response.headers.get("Content-Type", "").lower():
            raise DownloadError(
                "received an HTML page instead of data: Earthdata login failed or the application is "
                "not authorized (open https://cddis.nasa.gov/archive/ once in a browser while logged in)"
            )

    def _retry_or_raise(self, attempt: int, reason: str, retry_after: float | None = None) -> None:
        if attempt >= self.max_attempts:
            raise DownloadError(f"{reason}; gave up after {attempt} attempts")
        delay = (
            retry_after if retry_after is not None else self.backoff_seconds * 2 ** (attempt - 1)
        )
        log.warning(
            "%s (attempt %d/%d); retrying in %.1fs", reason, attempt, self.max_attempts, delay
        )
        self._sleep(delay)


def _retry_after(value: str | None) -> float | None:
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None


def _loggable(url: str) -> str:
    """URL without query string or user info (defensive: nothing secret should be in the URL)."""
    parts = urlparse(url)
    return f"{parts.scheme}://{parts.hostname}{parts.path}"


def _with_mirror() -> CddisGimDownloader:
    from ionolander.ingest.gssc import GsscGimDownloader

    return CddisGimDownloader(fallback=GsscGimDownloader("igs"))


register_source(SOURCE, _with_mirror)
