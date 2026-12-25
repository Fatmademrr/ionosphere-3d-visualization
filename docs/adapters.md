# Source adapters (issue #20)

A source adapter is the only code that knows a data source's file format and access rules. It
fetches a source's files into the raw archive and reads them into the
[unified dataset](architecture.md#3-unified-dataset-adapter-output); everything after that
(harmonize, merge, volume, API) is the same for every source. This page describes the interface, the
adapters that exist and how to add one.

## 1. Interface

`ionolander.ingest.adapter.SourceAdapter` (abstract base class):

| Member | Kind | Meaning |
| --- | --- | --- |
| `name` | attribute | source id: archive folder, `--source` value, `source` attribute (e.g. `igs-gim`) |
| `title` | attribute | human-readable name, becomes the dataset `title` |
| `products` | attribute | the source's products (archive sub-folders), most preferred first |
| `cadence_minutes` | attribute | time between maps, if regular |
| `typical_delay_hours` | attribute | usual delay between the end of a day and publication; used when the manifest has no measured delay |
| `licence`, `attribution` | attributes | copied into every dataset and into exported files |
| `available_epochs(day, product)` | method | epochs a complete file for `day` contains (default: from `cadence_minutes`) |
| `downloader()` | method | the source's downloader, or `None` for sources that are imported by hand |
| `download(day, archive, product=)` | method | fetch one day into the archive through the downloader (idempotent) |
| `archived_paths(archive, days, product)` | method | archived files of those days, sorted |
| `read(paths, archive=)` | **abstract** | parse files into one unified dataset (sorted, duplicate epochs removed) |
| `ingest(days, archive, product=)` | method | `download` every day, then `read` |
| `provenance(paths, product=, ...)` | method | a `Provenance` record: file names and SHA-256 and retrieval times from the archive manifest, publication delay, licence, attribution |

A **downloader** (`ionolander.ingest.registry.Downloader`) has one method,
`download(day, archive, *, product=None) -> list[ManifestEntry]`. It must be idempotent: call
`archive.find(...)` first and return the existing entry without touching the network when the file
is already archived. It stores files with `archive.store(...)`, which checksums them, records them
in `manifest.jsonl` and makes them read-only.

Two registries connect the pieces:

- `registry.register_source(name, factory)`: the downloader used by `ionolander ingest --source`.
- `dataset.register_adapter(name, factory)`: the adapter used by `ionolander build-dataset` and the
  processing pipeline.

`registry.load_builtin_sources()` imports every module in `registry.BUILTIN_SOURCE_MODULES`, and the
module's top level calls the register functions. Code that looks adapters up must call it first
(the pipeline does).

## 2. What `read` must return

Use `unified_dataset(times, lat, lon, vtec, sigma, title=..., provenance=...)`; it builds the
layout, sorts the axes and sets the attributes. The rules:

- dims `(time, lat, lon)`; `lat` -90..90, `lon` -180..<180 (wrap with
  `processing.grid.wrap_lon` and drop a repeated +180 column), `time` UTC, unique;
- `vtec` in TECU, NaN where the source has no value: never a fill value (9999, -1) and never a
  model value;
- `vtec_sigma` in TECU, NaN where the source gives no error;
- `quality_flag` one of `final`, `rapid`, `preliminary`, `near-real-time`, `model-filled`,
  `synthetic`, `unknown`;
- `source` equals `adapter.name`, `product` is one of `adapter.products`, and `source_files` /
  `source_sha256` list exactly the files read.

`check_adapter_contract(adapter, paths, archive)` checks all of this and is called by the tests of
every adapter. `dataset.validate(ds)` additionally checks plausible value ranges.

## 3. Existing adapters

| Source id | Module | Data | Downloader | Notes |
| --- | --- | --- | --- | --- |
| `igs-gim` | `ionex.py` + `cddis.py` | IGS combined GIM (IONEX), 2 h, 2.5x5 | NASA CDDIS (Earthdata login), ESA GSSC mirror as fallback | final, falls back to rapid |
| `cod-gim`, `upc-gim`, `jpl-gim`, `esa-gim`, `emr-gim`, `cas-gim` | `ionex.py` + `gssc.py` | analysis-centre GIMs (IONEX) | ESA GSSC anonymous FTP | long names (2022 on) and legacy `.Z` names |
| `madrigal-mapgps` | `madrigal.py` | MIT MAPGPS, 5 min, 1x1 | Madrigal web API (needs `MADRIGAL_USER_*` identity) | layout checked against a synthetic fixture only |
| `dlr-impc` | `impc.py` | DLR IMPC global and regional maps | none (manual `ionolander import`) | format assumed from documentation; replace the fixture with a real file |
| (indices) | `indices.py` | Kp, ap, F10.7 (GFZ), Dst (Kyoto) | GFZ JSON API, Kyoto monthly files | drivers, not VTEC: read directly by the pipeline (`ionolander indices`), not a registered adapter; Dst may not be redistributed |
| `dummy` | `dummy.py` | generated text files | generated, no network | the template below; not registered |

Each processed product also needs merge settings in
`processing/config.PRODUCT_SETTINGS` (representativeness error, default sigma, reference priority);
unknown sources get neutral defaults.

## 4. Adding an adapter

The dummy adapter (`backend/src/ionolander/ingest/dummy.py`) is a complete, runnable example. Steps:

1. **Write the downloader** (skip for manual-import sources):
   ```python
   class MyDownloader:
       def download(self, day, archive, *, product=None):
           product = product or "final"
           name = f"my_{day:%Y%m%d}.dat"
           if existing := archive.find("my-source", product, day, name):
               return [existing]
           data = fetch(...)  # with retries, a generic User-Agent and a politeness delay
           entry, _ = archive.store(source="my-source", product=product, day=day,
                                    filename=name, data=data, url=url)
           return [entry]
   ```
2. **Write the adapter**: subclass `SourceAdapter`, set `name`, `title`, `products`,
   `cadence_minutes`, `licence`, `attribution`, return the downloader from `downloader()` and
   implement `read()` with `self.provenance(...)` and `unified_dataset(...)`.
3. **Register both** at the bottom of the module:
   ```python
   register_source("my-source", MyDownloader)
   register_adapter("my-source", MyAdapter)
   ```
   and add the module to `registry.BUILTIN_SOURCE_MODULES`.
4. **Add merge settings** to `PRODUCT_SETTINGS` and the source's licence to
   [data-sources.md](data-sources.md).
5. **Add tests** under `backend/tests/`: a small real file as a fixture (under 1 MB, only if the
   licence allows redistribution; otherwise a synthetic file with the same layout),
   `check_adapter_contract`, a parse test with known values, and the downloader against a fake
   session. A live download goes in `tests/test_network.py` (marked `network`, skipped unless
   `IONOLANDER_NETWORK_TESTS=1`).
6. **Mark the source in `data/events.yaml`** (`available`, `ingestible`) for the events it covers,
   then run:
   ```bash
   ionolander ingest --source my-source --event storm-2024-05
   ionolander build-dataset --source my-source --event storm-2024-05   # report in data/processed/
   ionolander process --event storm-2024-05 --source igs-gim --source my-source
   ionolander validate --dataset storm-2024-05__observed__2.5x5
   ```

## 5. Rules for every source

- Credentials only from environment variables or `~/.netrc`; never in code, logs, manifests or
  product attributes.
- Store raw files unmodified; never overwrite an archived file (the archive raises
  `ChecksumMismatch`).
- Respect the source's terms: record the licence and attribution, do not commit data whose
  redistribution is not allowed (Dst, and MAPGPS/IMPC until clarified; see
  [data-sources.md](data-sources.md)).
- Retry with back-off on 429/5xx and honour `Retry-After`; keep at least one second between
  requests.
