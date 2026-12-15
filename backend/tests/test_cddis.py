import gzip
import logging
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from ionolander.ingest import cddis
from ionolander.ingest.archive import RawArchive
from ionolander.ingest.cddis import (
    CddisGimDownloader,
    Credentials,
    EarthdataSession,
    MissingCredentialsError,
    build_url,
)
from ionolander.ingest.compression import open_text
from ionolander.ingest.registry import DownloadError, NotAvailableError, get_downloader

DAY = date(2015, 3, 17)
GOOD = gzip.compress(b"IONEX test content\n")
FINAL = "IGS0OPSFIN_20150760000_01D_02H_GIM.INX.gz"
SECRET = "s3cret-pass-word"


class FakeResponse:
    def __init__(self, status=200, body=GOOD, headers=None, chunks=None):
        self.status_code = status
        self.headers = headers or {"Content-Type": "application/octet-stream"}
        self._chunks = chunks if chunks is not None else [body]

    def iter_content(self, _size):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def get(self, url, **_kw):
        self.urls.append(url)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def downloader(session, sleeps=None, **kw):
    sleeps = sleeps if sleeps is not None else []
    kw.setdefault("min_interval_seconds", 0)
    return CddisGimDownloader(session, sleep=sleeps.append, **kw)


def test_build_url_matches_cddis_layout():
    url, name = build_url(DAY, "final")
    assert name == FINAL
    assert url == f"https://cddis.nasa.gov/archive/gnss/products/ionex/2015/076/{FINAL}"
    assert build_url(DAY, "rapid")[1].startswith("IGS0OPSRAP_2015076")
    with pytest.raises(ValueError):
        build_url(DAY, "ultra")


def test_download_stores_file_with_manifest_entry(tmp_path):
    archive = RawArchive(tmp_path)
    session = FakeSession(FakeResponse(headers={"Last-Modified": "Wed, 01 Apr 2015 10:00:00 GMT"}))
    (entry,) = downloader(session).download(DAY, archive, product="final")
    assert entry.path == f"igs-gim/final/2015/076/{FINAL}"
    assert entry.url.endswith(FINAL)
    assert entry.extra["solution"] == "final"
    assert entry.extra["http_last_modified"] == "Wed, 01 Apr 2015 10:00:00 GMT"
    assert (tmp_path / entry.path).read_bytes() == GOOD
    assert not list((tmp_path / ".downloads").iterdir())
    with open_text(tmp_path / entry.path) as handle:
        assert handle.read() == "IONEX test content\n"


def test_second_run_makes_no_network_request(tmp_path):
    archive = RawArchive(tmp_path)
    first = FakeSession(FakeResponse())
    downloader(first).download(DAY, archive)
    second = FakeSession()  # any call would raise IndexError
    (entry,) = downloader(second).download(DAY, archive)
    assert second.urls == []
    assert len(archive.entries()) == 1
    assert entry.filename == FINAL


def test_falls_back_to_rapid_when_final_is_not_published(tmp_path):
    session = FakeSession(FakeResponse(404), FakeResponse())
    (entry,) = downloader(session).download(DAY, RawArchive(tmp_path))
    assert entry.product == "rapid"
    assert "IGS0OPSFIN" in session.urls[0] and "IGS0OPSRAP" in session.urls[1]


def test_explicit_product_does_not_fall_back(tmp_path):
    session = FakeSession(FakeResponse(404))
    with pytest.raises(NotAvailableError):
        downloader(session).download(DAY, RawArchive(tmp_path), product="final")
    assert len(session.urls) == 1


def test_missing_everywhere_raises_not_available(tmp_path):
    session = FakeSession(FakeResponse(404), FakeResponse(404))
    with pytest.raises(NotAvailableError):
        downloader(session).download(DAY, RawArchive(tmp_path))


def test_retries_with_exponential_backoff(tmp_path):
    sleeps = []
    session = FakeSession(FakeResponse(503), requests.ConnectionError("boom"), FakeResponse())
    (entry,) = downloader(session, sleeps).download(DAY, RawArchive(tmp_path), product="final")
    assert entry.sha256
    assert sleeps == [2.0, 4.0]
    assert len(session.urls) == 3


def test_retry_after_header_is_honoured(tmp_path):
    sleeps = []
    session = FakeSession(FakeResponse(429, headers={"Retry-After": "7"}), FakeResponse())
    downloader(session, sleeps).download(DAY, RawArchive(tmp_path), product="final")
    assert sleeps == [7.0]


def test_gives_up_after_max_attempts(tmp_path):
    session = FakeSession(*[FakeResponse(500) for _ in range(3)])
    with pytest.raises(DownloadError, match="gave up after 3 attempts"):
        downloader(session, max_attempts=3).download(DAY, RawArchive(tmp_path), product="final")


def test_requests_are_throttled(tmp_path):
    now = [100.0]
    sleeps = []
    session = FakeSession(FakeResponse(503), FakeResponse())
    dl = CddisGimDownloader(
        session,
        min_interval_seconds=1.0,
        backoff_seconds=0.0,
        sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)),
        clock=lambda: now[0],
    )
    dl.download(DAY, RawArchive(tmp_path), product="final")
    assert sleeps == [0.0, 1.0]  # back-off of 0, then the 1 s minimum interval between requests


def test_html_response_means_login_problem(tmp_path):
    session = FakeSession(FakeResponse(headers={"Content-Type": "text/html; charset=utf-8"}))
    with pytest.raises(DownloadError, match="HTML"):
        downloader(session).download(DAY, RawArchive(tmp_path), product="final")


@pytest.mark.parametrize("status", [401, 403])
def test_auth_errors_are_explained_without_leaking_secrets(tmp_path, status):
    session = FakeSession(FakeResponse(status))
    with pytest.raises(DownloadError, match="Earthdata") as err:
        downloader(session).download(DAY, RawArchive(tmp_path), product="final")
    assert SECRET not in str(err.value)


def test_corrupt_gzip_is_rejected_and_not_archived(tmp_path):
    archive = RawArchive(tmp_path)
    session = FakeSession(FakeResponse(body=GOOD[:-6]))  # truncated download
    with pytest.raises(DownloadError, match="gzip"):
        downloader(session).download(DAY, archive, product="final")
    assert archive.entries() == []
    assert not list((tmp_path / ".downloads").iterdir())


# -- credentials and authentication -----------------------------------------------------------


def test_credentials_from_environment_hide_password_in_repr(monkeypatch):
    monkeypatch.setenv("EARTHDATA_USERNAME", "alice")
    monkeypatch.setenv("EARTHDATA_PASSWORD", SECRET)
    creds = Credentials.discover()
    assert creds == Credentials("alice", SECRET)
    assert SECRET not in repr(creds)


def test_credentials_from_netrc(monkeypatch, tmp_path):
    netrc = tmp_path / "netrc"
    netrc.write_text(f"machine urs.earthdata.nasa.gov login bob password {SECRET}\n")
    netrc.chmod(0o600)
    monkeypatch.delenv("EARTHDATA_USERNAME", raising=False)
    monkeypatch.delenv("EARTHDATA_PASSWORD", raising=False)
    monkeypatch.setenv("NETRC", str(netrc))
    assert Credentials.discover() == Credentials("bob", SECRET)


def test_missing_credentials_give_actionable_error(monkeypatch, tmp_path):
    monkeypatch.delenv("EARTHDATA_USERNAME", raising=False)
    monkeypatch.delenv("EARTHDATA_PASSWORD", raising=False)
    monkeypatch.setenv("NETRC", str(tmp_path / "absent"))
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(MissingCredentialsError, match="EARTHDATA_USERNAME"):
        CddisGimDownloader().download(DAY, RawArchive(tmp_path / "raw"), product="final")


def _redirect(session, url):
    request = requests.Request("GET", url).prepare()
    response = requests.Response()
    response.request = requests.Request("GET", "https://cddis.nasa.gov/archive/start").prepare()
    session.rebuild_auth(request, response)
    return request.headers.get("Authorization")


def test_basic_auth_is_sent_only_to_the_earthdata_host():
    session = EarthdataSession(Credentials("alice", SECRET))
    assert _redirect(session, "https://urs.earthdata.nasa.gov/oauth/authorize").startswith("Basic ")
    assert _redirect(session, "https://cddis.nasa.gov/archive/x") is None
    assert _redirect(session, "https://evil.example/urs.earthdata.nasa.gov") is None


def test_nothing_secret_is_logged(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("EARTHDATA_USERNAME", "alice")
    monkeypatch.setenv("EARTHDATA_PASSWORD", SECRET)
    caplog.set_level(logging.DEBUG)
    session = FakeSession(FakeResponse(503), FakeResponse())
    downloader(session).download(DAY, RawArchive(tmp_path), product="final")
    assert SECRET not in caplog.text and "alice" not in caplog.text


# -- real HTTP round trip -----------------------------------------------------------------------


@pytest.fixture
def http_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.endswith(FINAL):
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(len(GOOD)))
                self.end_headers()
                self.wfile.write(GOOD)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_streams_a_file_over_real_http(tmp_path, monkeypatch, http_server):
    monkeypatch.setattr(cddis, "BASE_URL", http_server)
    archive = RawArchive(tmp_path)
    dl = CddisGimDownloader(requests.Session(), min_interval_seconds=0)
    (entry,) = dl.download(DAY, archive, product="final")
    assert (tmp_path / entry.path).read_bytes() == GOOD
    with pytest.raises(NotAvailableError):
        dl.download(date(2015, 3, 18), archive, product="final")


def test_source_is_registered_for_the_cli():
    assert isinstance(get_downloader("igs-gim"), CddisGimDownloader)
