# Architecture (issue #19)

IONOLANDER turns public ionosphere products (global VTEC maps, regional TEC maps, geomagnetic and
solar indices) into a time-ordered, three-dimensional electron-density estimate and serves it to a
browser client that draws it on a 3D globe. This document describes the components, the data
formats between them and where the GPU is used. The REST contract is in [api.md](api.md), the
adapter interface in [adapters.md](adapters.md), and the decisions behind the choices in
[decisions/](decisions/).

## 1. Components and data flow

```mermaid
flowchart LR
  subgraph Sources["Public sources"]
    CDDIS["NASA CDDIS<br/>IGS GIM (IONEX)"]
    GSSC["ESA GSSC<br/>IGS/COD/UPC/JPL/ESA GIM"]
    MAD["Madrigal<br/>MIT MAPGPS"]
    IMPC["DLR IMPC<br/>(manual import)"]
    IDX["GFZ Kp, F10.7<br/>Kyoto Dst"]
  end

  subgraph Ingest["ingest/ (CPU)"]
    DL["Downloaders<br/>registry.register_source"]
    RAW[("data/raw/<br/>read-only files<br/>manifest.jsonl")]
    AD["Source adapters<br/>registry.register_adapter"]
    UNI["Unified dataset<br/>(time, lat, lon) vtec, vtec_sigma"]
  end

  subgraph Proc["processing/ (pipeline.run)"]
    HAR["harmonize<br/>resample + time interp"]
    MER["merge<br/>bias, Eq. 5"]
    DRV["drivers<br/>Kp, F10.7, Dst, storm age"]
    VOL["volume<br/>background, Eq. 6, derived"]
    VAL["validate<br/>NFR-1/3/4"]
  end

  subgraph Compute["compute/ (GPU kernels)"]
    K["15 kernels in portable C<br/>CUDA (CuPy) | Metal (MLX) | NumPy reference"]
  end

  subgraph Store["data/products/ + catalogue"]
    Z[("Zarr v3 store<br/>per event, kind, grid")]
    CAT[("catalogue.sqlite<br/>datasets, inputs")]
  end

  subgraph Serve["api/ (FastAPI)"]
    API["/api routes<br/>volume, map, profile, series, slant, ..."]
    STATIC["static client<br/>frontend/dist at /"]
  end

  subgraph Client["frontend/ (browser)"]
    UI["React UI<br/>layers, timeline, charts"]
    R3["Three.js WebGL2<br/>ray-marched 3D texture"]
  end

  CDDIS & GSSC & MAD & IDX --> DL --> RAW
  IMPC -. import .-> RAW
  RAW --> AD --> UNI --> HAR --> MER --> VOL --> Z
  IDX --> DRV --> VOL
  HAR & MER & VOL -. kernels .-> K
  Z --> CAT
  Z --> VAL
  CAT --> API
  Z --> API
  API -. kernels: slant, profile .-> K
  API --> UI --> R3
  STATIC --> UI
```

| Component | Package / folder | Runs on | Entry point |
| --- | --- | --- | --- |
| Event catalogue | `data/events.yaml`, `ionolander/events.py` | CPU | `ionolander events` |
| Downloaders, raw archive | `ionolander/ingest/` | CPU, network | `ionolander ingest`, `verify-archive` |
| Source adapters, unified dataset | `ionolander/ingest/adapter.py`, `dataset.py` | CPU | `ionolander build-dataset` |
| Processing pipeline | `ionolander/processing/` | CPU + GPU kernels | `ionolander process`, `demo`, `synthetic` |
| Compute layer | `ionolander/compute/` | CUDA, Metal or CPU | `ionolander device [--bench]` |
| Product store and catalogue | `ionolander/processing/store.py` | disk | `ionolander datasets` |
| Validation | `ionolander/processing/validate.py` | CPU + GPU kernels | `ionolander validate` |
| REST API and static hosting | `ionolander/api/` | CPU + GPU kernels | `ionolander serve` |
| Client | `frontend/` | browser, WebGL2 | `npm run dev` / `npm run build` |
| Client benchmark harness | `tools/bench/` | browser | `?bench` in the client URL |

Every step is a command, so the pipeline can be run, inspected and re-run one stage at a time. The
whole system needs no network for the demo path (`ionolander demo --all`), which builds synthetic
products with the same layout as observed ones.

## 2. Data root

All data lives under one root, `$IONOLANDER_DATA_DIR` or `./data` (git-ignored apart from
`data/events.yaml`):

```
data/
  events.yaml                    event catalogue (tracked)
  raw/<source>/<product>/<year>/<doy>/<file>
  raw/manifest.jsonl             one JSON line per raw file: sha256, size, url, retrieved_at, extra
  processed/<event>/...          optional unified datasets written by build-dataset (.nc / .zarr)
  products/<dataset_id>.zarr     processed product stores
  catalogue.sqlite               index of the product stores
```

Raw files are stored unmodified and made read-only. Storing identical content twice is a no-op;
different content under an existing name raises `ChecksumMismatch`, so raw data is never
overwritten (see [ingestion.md](ingestion.md)).

## 3. Unified dataset (adapter output)

Every source adapter returns the same xarray layout, declared in `ingest/adapter.py` and checked
by `ingest/dataset.validate`. Processing only ever sees this layout.

| Item | Definition |
| --- | --- |
| Dimensions | `(time, lat, lon)` |
| `time` | datetime64, UTC, ascending, unique |
| `lat` | degrees north, -90..90, ascending |
| `lon` | degrees east, -180..<180, ascending |
| `vtec` | float, TECU; NaN where the source has no value (never a fill value or a model value) |
| `vtec_sigma` | float, TECU, optional; NaN where the source gives no uncertainty |
| Required attributes | `title`, `source`, `product`, `retrieved_at`, `source_files`, `source_sha256`, `quality_flag`, `Conventions` (CF-1.8) |
| Optional attributes | `version`, `publication_delay_hours`, `access_notes`, `licence`, `attribution` |
| `quality_flag` values | `final`, `rapid`, `preliminary`, `near-real-time`, `model-filled`, `synthetic`, `unknown` |

`unified_dataset()` builds a valid dataset from arrays and a `Provenance` record, and sorts the
axes. `check_adapter_contract()` runs the checks every adapter must pass (tests call it for each
registered adapter).

## 4. Processing pipeline

`processing/pipeline.run` processes one event on one grid:

| Stage | What happens | Device |
| --- | --- | --- |
| load | download if needed, read raw files through the adapters | CPU |
| harmonize | resample every native map onto the common grid (bilinear or area mean, chosen by resolution), interpolate in time to the grid cadence, set quality flags | GPU |
| merge | estimate each product's bias against the reference product (median difference over the overlap), then the inverse-variance weighted merge of Eq. 5 | GPU |
| drivers | Kp, F10.7, Dst and storm age for every epoch (synthetic fixtures where the source may not be redistributed) | CPU |
| volume | background model maps (VTEC, hmF2, H), fill cells without data from the background, Chapman profile scaled to the VTEC (Eq. 6), derived NmF2/foF2, 8-bit log quantization | GPU |
| write | Zarr store (atomic: written under `.tmp-<name>`, then renamed) and catalogue entry with inputs, timings and device | CPU |

**Common grid** (`processing/grid.py`, issue #29): latitude -90..90 including both poles,
longitude -180..<180 (periodic, no duplicated seam column), altitude 80-1000 km in 10 km steps
(93 levels), regular UTC time axis. Presets `2.5x5` (default) and `1x1`, or any
`<lat>x<lon>` through `IONOLANDER_GRID`.

**Merge (Eq. 5).** `V_f = Σ w_i (V_i − b_i) / Σ w_i`, `w_i = 1 / (σ_i² + σ_r,i²)`,
`σ_f = (Σ w_i)^(-1/2)`. `σ_i` is the product's own error map (or its `default_sigma`), `σ_r,i`
its representativeness error from `processing/config.PRODUCT_SETTINGS`, and the reference product
(lowest `priority`) keeps `b = 0`.

**Volume (Eq. 6).** For every column, `Ne(h) = NmF2 · chapman(h; hmF2, H)` with
`NmF2 = VTEC / ∫ chapman dh`, so the column integral of the volume reproduces the observed VTEC.
hmF2 and H come from a simple, documented empirical parameterisation (solar zenith angle,
centred-dipole magnetic latitude, F10.7, Kp); it is **not** IRI. The 3D density, hmF2, NmF2 and
foF2 are therefore a model-based estimate, and the client and the CSV export say so.

**Quality flags** (bit field, `processing/config.py`): 1 full, 2 partial, 4 pole-filled,
8 model-filled (no product had data), 16 time-interpolated.

## 5. Product store

One Zarr v3 store per `(event, kind, grid)`, id `<event>__<kind>__<grid>`, e.g.
`storm-2024-05__observed__2.5x5`. `kind` is `observed` for real products and `demo` for
synthetic ones. Arrays are chunked 1 along time so one epoch is one read.

| Variable | Dims | Meaning |
| --- | --- | --- |
| `vtec` | time, lat, lon | merged VTEC, NaN without data |
| `vtec_sigma` | time, lat, lon | σ_f of the merge |
| `vtec_volume` | time, lat, lon | VTEC the volume was built from (background where no data) |
| `vtec_model` | time, lat, lon | background model VTEC |
| `flag` | time, lat, lon | quality flag bits |
| `n_products`, `product_mask` | time, lat, lon | number of contributing products, bit per product |
| `hmf2`, `scale_h`, `nmf2`, `fof2` | time, lat, lon | profile parameters and derived quantities |
| `product_vtec`, `product_flag` | source, time, lat, lon | each harmonized input before bias removal, for difference maps |
| `ne_q8` | time, alt, lat, lon | electron density, uint8, log10 over [8, 13] m⁻³, 0 = no data |
| `fill_ratio` | time | share of cells filled from the background |
| `kp`, `f107`, `dst`, `storm_age` | time | drivers |

Global attributes record the provenance of the result: `title`, `Conventions`, `dataset_id`,
`event_id`, `event_type`, `pair`, `kind`, `product_version`, `grid` (JSON), `reference`, `bias`,
`sigma_r`, `bias_overlap`, `methods`, `drivers_origin`, `inputs` (every raw file with its
SHA-256), `device`, `created_at` and `history`.

**Catalogue** (`data/catalogue.sqlite`):

- `datasets(id, event_id, kind, grid, path, time_start, time_end, n_epochs, time_step_minutes, sources, created_at, device, summary)`
- `inputs(dataset_id, source, product, file, sha256, retrieved_at, quality_flag, publication_delay_hours)`

The reasons for Zarr and SQLite are in
[ADR-0002](decisions/ADR-0002-storage-and-catalogue.md).

## 6. Compute layer

The numerical hot paths are 15 custom kernels written once in portable C
(`compute/kernels/iono_common.h`, `iono_kernels.h`) and launched from one spec list
(`compute/kernels/specs.py`):

| Group | Kernels |
| --- | --- |
| Harmonize | `resample_bilinear`, `resample_area_mean`, `time_interp` |
| Merge | `merge_ivw` |
| Volume | `empirical_maps`, `chapman_volume`, `profile_columns_f32/q8/q16`, `column_derived` |
| Encoding | `quantize_log_q8/q16`, `dequantize_log_q8/q16` |
| Queries | `slant_tec` (line-of-sight integral through the volume) |

Each kernel has three implementations:

- **CUDA** for NVIDIA GPUs: compiled at run time with NVRTC through CuPy (`[gpu]` extra);
- **Metal** for Apple-silicon Macs: compiled at run time through MLX (`[metal]` extra);
- **NumPy reference** (`compute/kernels/reference.py`): the CPU fallback and the ground truth that
  every GPU result is tested against.

`IONOLANDER_DEVICE=auto|cuda|metal|cpu` selects the device (`auto`: CUDA, else Metal, else CPU).
`ionolander device` reports what was found and `ionolander device --bench` times the volume
kernel against the reference. The reasons are in [ADR-0003](decisions/ADR-0003-gpu-compute.md).

## 7. API and client

`ionolander serve` starts FastAPI under `/api` (docs at `/api/docs`) and, when
`frontend/dist` exists, serves the built client at `/`, so one process runs the whole system.
`api/data.py` opens each store once (keyed by id and creation time) and keeps a byte cache of
encoded volume epochs. Volumes are sent as raw uint8 with optional level-of-detail downsampling,
gzip and ETags. See [api.md](api.md).

The client (`frontend/`, Vite + React + TypeScript) keeps all view state in the URL hash, so a
view can be shared as a link. Rendering sits behind the `IonosphereRenderer` interface
(`frontend/src/renderer/GlobeRenderer.ts`); the current implementation is Three.js with WebGL2:

- background scene: stars, atmosphere glow, Earth, the VTEC field and the altitude slice;
- volume pass: ray marching through the `ne_q8` 3D texture with a physical step length,
  drawn at half resolution into a render target and composited;
- overlay scene: coastlines, borders, graticule and stations, drawn last so they stay sharp.

The choice of client technology is recorded in
[ADR-0001](decisions/ADR-0001-client-technology.md) with the benchmark in
[client-technology.md](decisions/client-technology.md).

## 8. Configuration

| Variable | Used by | Default |
| --- | --- | --- |
| `IONOLANDER_DATA_DIR` | everything | `./data` |
| `IONOLANDER_EVENTS` | event catalogue | `$IONOLANDER_DATA_DIR/events.yaml`, else `./data/events.yaml` |
| `IONOLANDER_GRID` | processing | `2.5x5` |
| `IONOLANDER_DEVICE` | compute | `auto` |
| `IONOLANDER_FRONTEND_DIST` | API static hosting | `frontend/dist` of the checkout |
| `IONOLANDER_CORS_ORIGINS` | API | the Vite dev and preview origins (ports 5173, 4173) |
| `IONOLANDER_READONLY=1` | API: disables `POST /api/demo` | off |
| `EARTHDATA_USERNAME`, `EARTHDATA_PASSWORD` (or `~/.netrc`) | CDDIS downloader | none |
| `MADRIGAL_USER_FULLNAME`, `MADRIGAL_USER_EMAIL`, `MADRIGAL_USER_AFFILIATION` | Madrigal downloader | none |
| `IONOLANDER_NETWORK_TESTS=1` | pytest | network tests skipped |
| `IONOLANDER_API` | Vite dev proxy | `http://127.0.0.1:8000` |

Credentials are read only from the environment or `~/.netrc` and never written to logs, manifests
or product stores.
