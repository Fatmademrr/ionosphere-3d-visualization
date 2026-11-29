# Data ingestion (S3)

## Raw archive and CLI (issue D2)

Raw files are stored unmodified under `data/raw/` (git-ignored; override the parent with `IONOLANDER_DATA_DIR`):

```
data/raw/<source>/<product>/<year>/<doy>/<filename>
data/raw/manifest.jsonl
```

`manifest.jsonl` has one JSON line per file: source, product, covered date, filename, relative path, SHA-256,
size, retrieval time (UTC), source URL and free-form `extra` metadata. Files are made read-only.
Storing identical content again does nothing; different content under the same name raises
`ChecksumMismatch` (raw data is never overwritten).

```bash
python -m ionolander ingest --source igs-gim --event storm-2015-03     # whole event
python -m ionolander ingest --source igs-gim --date 2015-03-17 --product rapid
python -m ionolander verify-archive                                    # re-hash everything
```

Exit codes: 0 success, 1 some days failed or the archive is damaged, 2 bad arguments (unknown source or event).
Failures and missing files are logged per day; the remaining days are still processed.
Once `pyproject.toml` (A2) defines `[project.scripts] ionolander = "ionolander.cli:main"`, the same commands
work as `ionolander ingest ...`.

### Adding a source

A downloader implements `Downloader.download(day, archive, product=None)`, checks `archive.find(...)`
first (idempotence), and registers itself with `register_source("name", Factory)` in a module listed in
`registry.BUILTIN_SOURCE_MODULES`.

### Integration points with other issues

- **D1:** `ingest/adapter.py` is a placeholder for the adapter interface and provenance schema.
- **B4:** `events.py` is a placeholder catalogue; the CLI only needs `get_event(id).dates()`.

## IGS GIM from NASA CDDIS (issue D3)

Source name `igs-gim`. Files: `https://cddis.nasa.gov/archive/gnss/products/ionex/<YYYY>/<DDD>/IGS0OPS<FIN|RAP>_<YYYY><DDD>0000_01D_02H_GIM.INX.gz`
(final = `FIN`, rapid = `RAP`). Final solutions can take days to about two weeks to appear, so without `--product`
the downloader prefers `final` and falls back to `rapid`. Re-running never touches the network for files already
archived (so a rapid file is kept until you explicitly ask for `--product final`).

### Access recipe

1. Create a free account at <https://urs.earthdata.nasa.gov/>.
2. Open <https://cddis.nasa.gov/archive/> once in a browser, log in and authorize the application (first use only).
3. Provide credentials in **one** of these ways (never commit them):
   - environment variables `EARTHDATA_USERNAME` and `EARTHDATA_PASSWORD`, or
   - `~/.netrc` containing `machine urs.earthdata.nasa.gov login <user> password <pass>` with `chmod 600 ~/.netrc`
     (on Windows `_netrc`, or point the `NETRC` variable at the file).
4. Run `python -m ionolander ingest --source igs-gim --event storm-2015-03`.

Credentials are sent only to `urs.earthdata.nasa.gov`, are hidden from `repr()`, error messages and logs.

### Behaviour

- Retry with exponential back-off (2 s, 4 s, 8 s; 4 attempts) on connection errors, HTTP 429/5xx; `Retry-After` is honoured.
- At least 1 s between requests (our own politeness limit; CDDIS publishes no hard number we could verify).
- The gzip stream is checked completely before archiving; truncated downloads are rejected.
- Files stay compressed in the archive; parsers read them with `ionolander.ingest.compression.open_text`.
- Legacy `.Z` files are not supported; use the long-name `.gz` products.
- The manifest `extra` field records `solution`, `format`, `compression` and the HTTP `Last-Modified` time
  (useful for the publication-delay provenance field).

### Common errors

| Message | Cause and fix |
| --- | --- |
| `no Earthdata credentials` | Neither environment variables nor `.netrc` entry found; see step 3 |
| `received an HTML page instead of data` | Login failed or the application is not authorized; repeat step 2 |
| `HTTP 401/403` | Wrong password or application not authorized for the account |
| `not available` (HTTP 404) | Product not published yet for that day; try `--product rapid` later or a different date |
| `not a valid gzip file` | Interrupted download; re-run, nothing was archived |

### Verification status

Unit tests use a fake session and a local HTTP server. The real CDDIS download, the Earthdata redirect and the
`RAP` file name could not be tested from the development environment (no credentials or network access); run
the command once on a machine with an account and fix `PRODUCT_PREFIX` if the listing differs.

Dependency for A2: `requests`.
