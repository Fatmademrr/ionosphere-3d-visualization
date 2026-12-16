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
python -m ionolander ingest --source igs-gim --event storm-2024-05     # whole event; list ids with: ionolander events
python -m ionolander ingest --source igs-gim --date 2015-03-17 --product rapid
python -m ionolander verify-archive                                    # re-hash everything
```

Exit codes: 0 success, 1 some days failed or the archive is damaged, 2 bad arguments (unknown source or event).
Failures and missing files are logged per day; the remaining days are still processed.
After `pip install -e "backend[dev]"` the same commands also work as `ionolander ingest ...` (console script
defined in `backend/pyproject.toml`).

### Adding a source

The full guide, with the adapter interface, is [adapters.md](adapters.md). In short: a downloader implements `Downloader.download(day, archive, product=None)`, checks `archive.find(...)`
first (idempotence), and registers itself with `register_source("name", Factory)` in a module listed in
`registry.BUILTIN_SOURCE_MODULES`.

### Integration points with other issues

- **D1 (#20):** `ingest/adapter.py` defines the adapter interface and provenance schema; see [adapters.md](adapters.md).
- **B4 (#10):** `events.py` loads `data/events.yaml`; the CLI only needs `get_event(id).dates()`.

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
4. Run `python -m ionolander ingest --source igs-gim --event storm-2024-05`.

Credentials are sent only to `urs.earthdata.nasa.gov`, are hidden from `repr()`, error messages and logs.

### Behaviour

- Retry with exponential back-off (2 s, 4 s, 8 s; 4 attempts) on connection errors, HTTP 429/5xx; `Retry-After` is honoured.
- At least 1 s between requests (our own politeness limit; CDDIS publishes no hard number we could verify).
- The gzip stream is checked completely before archiving; truncated downloads are rejected.
- Files stay compressed in the archive; parsers read them with `ionolander.ingest.compression.open_text`.
- This downloader builds only the long names (late 2022 on). Older days are fetched from the ESA GSSC mirror, which
  the `igs-gim` source uses as a fallback and which knows the legacy short names (`igsg0760.15i.Z`); `.Z` files are
  read by `compression.decompress_lzw`.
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

## MIT Haystack MAPGPS via Madrigal (issue D6)

Source name `madrigal-mapgps`, product `vtec-1deg`: global VTEC in 1 x 1 degree bins every 5 minutes with an error
estimate per bin (Madrigal instrument code 8000 on <http://cedar.openmadrigal.org>; the gridded files are the `gps*`
files, the much larger `los*` files are slant data and are not used). Bins without observations are never filled
by a model: they stay `NaN` in `vtec` and `vtec_sigma`.

### Access

1. `pip install madrigalWeb h5py` (backend dependencies for A2: `h5py`; optional extra `madrigalWeb`).
2. Madrigal logs every download with name, e-mail and affiliation. Provide them (not secret, but personal; never logged):
   `MADRIGAL_USER_FULLNAME`, `MADRIGAL_USER_EMAIL`, `MADRIGAL_USER_AFFILIATION`.
3. `python -m ionolander ingest --source madrigal-mapgps --event storm-2015-03`

For each day the downloader lists the experiments of instrument 8000, keeps the default `gps*` files, prefers a
`final` file over `preliminary`, downloads it as HDF5, checks it is real HDF5 and archives it. Transient errors are
retried 3 times (2 s, 4 s). Publications using the data must include Madrigal's acknowledgement text; ask the
Haystack GPS PI as the provider requests.

### Provenance

The manifest `extra` records the remote file name, `status` (final/preliminary), experiment id, `access_notes` and
`retrieval_lag_hours` (age of the day's data at download time). The provider states no publication delay, so the
dataset attribute `publication_delay_hours` is left unset; the real delay is to be measured in B3 and entered there.
The adapter copies source, product, retrieval time, status and access notes into the dataset attributes.

### If access is blocked (fallback)

`AccessBlockedError` is raised (per day; the CLI continues with the other days and exits with code 1) when
Madrigal cannot be reached after retries or the user identity is missing. Document the failure in the B3 inventory
and use the DLR IMPC maps (issue D7) as the second product; no other component depends on MAPGPS being present.

### Reading

```python
from ionolander.ingest.madrigal import MapGpsAdapter
ds = MapGpsAdapter().read(paths, archive=archive)   # dims (time, lat, lon); lat ascending, lon -180..180
```

### Verification status

The `madrigalWeb` calls (`getExperiments`, `getExperimentFiles`, `downloadFile`) were checked against the
madrigalWeb 3.3.8 source, but no real download was possible from the development environment. The tests use a
fake client and synthetic HDF5 files built from the **assumed** layout `Data/Array Layout/{timestamps,gdlat,glon}`
and `2D Parameters/{tec,dtec}` (axis order is detected from the array lengths). Before relying on it, download one
real file and run `MapGpsAdapter().read` on it; if the layout differs, only `_read_one` and the `LAYOUT` constant
need changing. Replace the synthetic fixture in `tests/test_madrigal.py` with a trimmed real file (< 1 MB) then.

## Unified dataset writer and validator (issue D9)

`ionolander.ingest.dataset` is the single gate between source adapters and processing (S4).

**Schema** (declared in `ingest/adapter.py`; summary in [architecture.md](architecture.md#3-unified-dataset-adapter-output)): dims `(time, lat, lon)`, variable `vtec` (TECU),
optional `vtec_sigma` (TECU, NaN where the source gives no error), `lat` in degrees north (-90..90, ascending),
`lon` in degrees east (-180..<180, ascending), `time` as datetime64 (UTC, ascending, unique), global attributes
`title, source, product, retrieved_at, source_files, source_sha256, quality_flag, Conventions` (CF-1.8) and optionally
`version`, `publication_delay_hours`, `access_notes`, `licence`, `attribution`. Missing cells are NaN, never a fill value or model value.

`validate(ds)` returns every problem at once; `validate_or_raise` raises `SchemaError`. Default plausible
ranges: vtec -5..500 TECU, sigma 0..500 TECU (`Ranges`; tune after real data is seen).

```bash
python -m ionolander build-dataset --source madrigal-mapgps --event storm-2015-03 [--format zarr]
```

Output: `data/processed/<event|adhoc>/<source>__<product>__<start>_<end>.nc` (or `.zarr`) with
`<name>.report.json` and `<name>.report.md` (epochs, cadence, gaps, missing share, empty epochs, VTEC min/mean/max,
sigma coverage, source files and versions, retrieval time). Invalid datasets are rejected before anything is written;
files are written atomically (temporary name then rename). NetCDF uses zlib level 4 and float32.

Adapters register with `register_adapter(source, factory)`: the IONEX adapters (`igs-gim`, `cod-gim`, `upc-gim`,
`jpl-gim`, `esa-gim`, `emr-gim`, `cas-gim`), MAPGPS (`madrigal-mapgps`) and IMPC (`dlr-impc`) do.

### Integration points

- **D1 (#20):** schema constants and the adapter interface are in `adapter.py`; see [adapters.md](adapters.md).
- **D4 (IONEX)** and **D7 (IMPC):** registered as above; their fixtures are in `backend/tests/fixtures/`.
- **S4 (processing):** `ionolander process` reads the adapters directly; `build-dataset` is for inspecting one source.
- **E1/E2:** read the written file with `read_unified(path)`.
- **Backend dependencies for A2:** `numpy`, `xarray`, `netCDF4`, `zarr`, `h5py`, `requests`; optional `madrigalWeb`.
