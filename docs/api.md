# REST API contract

| | |
|---|---|
| Issue | #19 (API-to-client data contract), step S5 |
| Server | `ionolander serve` (FastAPI + uvicorn), default `http://127.0.0.1:8000` |
| Live schema | `http://127.0.0.1:8000/api/docs` (OpenAPI UI generated from the code), `/api/openapi.json` |
| Code | `backend/src/ionolander/api/app.py`, `api/data.py`; client: `frontend/src/api/client.ts` |

All routes are under `/api`. Times are ISO 8601 UTC (`2024-05-10T20:00:00Z`). An epoch `t` is either an index into the
dataset's time axis or an ISO time; an ISO time picks the nearest epoch within 3 hours. Errors are JSON
`{"detail": "..."}` with status 400 (bad parameter), 403 (read-only server) or 404 (unknown event, dataset or variable).

## Conventions

| Item | Contract |
|---|---|
| Grid | Regular latitude-longitude grid, latitudes south to north, longitudes from -180 eastward (periodic, no duplicate 180), altitudes in km from `alt_min` to `alt_max` (default 80-1000 km in 10 km steps). `GET /api/grid` lists the presets. |
| Array order | Maps are `(lat, lon)`, longitude fastest. Volumes are `(alt, lat, lon)`, longitude fastest. |
| Units | VTEC and slant TEC in TECU (10^16 el/m^2), Ne in m^-3, heights in km, foF2 in MHz, range delay in m (GPS L1). |
| Missing values | `null` in JSON, `NaN` in float32 binaries, empty in CSV, level `0` in quantized volumes. |
| Provenance | Every dataset lists its sources, reference product, biases, input files (with SHA-256, retrieval time, publication delay, quality flag) and the compute device. |
| Caching | Binary responses carry an `ETag` and `Cache-Control: public, max-age=86400`; send `If-None-Match` to get `304`. |
| Compression | Responses over 2 kB are gzip-compressed when the client sends `Accept-Encoding: gzip`. |

## Volume binary layout

`GET /api/datasets/{id}/volume?t={epoch}&lod={0..3}` returns `application/octet-stream`: `nalt * nlat * nlon` bytes,
one per voxel, order `alt, lat, lon` (longitude fastest).

| Header | Example | Meaning |
|---|---|---|
| `X-Volume-Shape` | `93,73,72` | `nalt,nlat,nlon` of this level of detail |
| `X-Volume-Order` | `alt,lat,lon` | Axis order, last is fastest |
| `X-Log-Range` | `8,13` | `log_min,log_max` of the quantization |
| `X-Axes` | `{"alt":[80,1000],"lat":[-90,90],"lon":[-180,180],"lon_periodic":true}` | Axis end points (longitude end is exclusive) |
| `X-Time`, `X-Epoch` | `2024-05-10T20:00:00Z`, `80` | The epoch actually served |

**Quantization.** Level `q = 0` means "no data". Levels `1..255` encode
`log10(Ne) = log_min + (q - 1) / 254 * (log_max - log_min)`; with the default range 8-13 one level is 0.0197 dex
(4.6 % in Ne, at most 2.3 % rounding error). Integrating the decoded volume reproduces the input VTEC to 0.2 % RMS
(`ionolander validate`, NFR-1).

**Levels of detail.** `lod = n` keeps every `2^n`-th voxel along each axis and always keeps both poles and the top
altitude (latitude and altitude end points); longitude is periodic, so its last point is not repeated. `lod=0` is full
resolution (0.47 MB per epoch on the 2.5x5 grid, about 0.2 MB gzipped).

## Map binary layout

`GET /api/datasets/{id}/map?var=...&t=...&format=f32` returns `nlat * nlon` little-endian float32 values (latitude
south to north, longitude fastest), with the JSON metadata of the map in the `X-Map-Info` header (`dataset`, `var`, `units`, `time`, `epoch`,
`shape`, `lat` and `lon` as `{start, step}`, `min`, `max`, and for differences `reference_dataset`,
`reference_time` and `mode`). `format=json` returns the same values in a `values` array;
`format=csv` returns `lat,lon,value` rows after comment lines with the sources, their attribution and licence, and the
note that 3D-derived quantities are a model-based estimate.

## Routes

### System

| Route | Returns |
|---|---|
| `GET /api/health` | `status`, `version`, compute `device`, number of datasets, data directory, `readonly`, a `hint` when there is no dataset yet |
| `GET /api/compute?bench=true` | Device description (CUDA/Metal availability, kernel list, fallbacks); with `bench`, CPU vs device timings of the volume kernel |
| `GET /api/grid` | Configured grid and presets with sizes per epoch and day |
| `GET /api/sources` | Every source adapter: title, products, cadence, typical delay, licence, attribution, whether it downloads, merge settings |

### Events and indices

| Route | Returns |
|---|---|
| `GET /api/events` | The event catalogue (`data/events.yaml`): id, name, type (storm/quiet), dates, pair, notes, daily indices, product availability |
| `GET /api/events/{event_id}` | One event |
| `GET /api/indices?event=...` or `?start=...&end=...` | Hourly Kp, ap, F10.7 and Dst from the raw archive; 404 with a hint until `ionolander indices --event <id>` has fetched them (this route never downloads) |

### Datasets

| Route | Returns |
|---|---|
| `GET /api/datasets?event=...&kind=observed\|demo` | Catalogue entries: id `<event>__<kind>__<grid>`, times, sources, device, summary (VTEC max and mean, observed and model-filled share, reference, biases, Kp max, Dst min, timings) |
| `GET /api/datasets/{id}` | The entry plus `times`, grid, variables, `pair`, and the input files with provenance |
| `GET /api/datasets/{id}/timeline` | Per epoch: area-weighted mean and maximum VTEC, observed share, Kp, F10.7, Dst, storm age, model-fill ratio |
| `GET /api/datasets/{id}/volume?t&lod` | Binary volume (above) |
| `GET /api/datasets/{id}/map?var&t&delta&mode&format` | One map. `var`: `vtec`, `vtec_volume`, `vtec_sigma`, `vtec_model`, `hmf2`, `scale_h`, `nmf2`, `fof2`, `flag`, `n_products`. `delta=pair` (or a dataset id) subtracts the paired quiet day at the same time of day; `mode=abs` (TECU) or `pct` |
| `GET /api/datasets/{id}/profile?lat&lon&t` | Ne(h) column at the nearest grid cell (decoded), VTEC (merged, volume, model), sigma, hmF2, scale height, NmF2, foF2, flag, number and names of contributing products |
| `GET /api/datasets/{id}/series?lat&lon&var&compare=pair` | Time series of the listed variables at a location, each product's VTEC, Kp and Dst, and (with `compare=pair`) the paired quiet day's series aligned by time of day |
| `GET /api/datasets/{id}/slant?lat&lon&az&el&t&height_m` | Slant TEC along one or more lines of sight (`az` and `el` take comma-separated lists) from a station, integrated through the volume on the compute device; the L1 range delay; the ionospheric pierce points; and the single-layer (thin-shell) estimate for comparison |
| `GET /api/datasets/{id}/skymap?lat&lon&t&el_min&az_step&el_step` | Slant TEC and range delay on an azimuth-elevation grid above a station |

### Actions

| Route | Effect |
|---|---|
| `POST /api/demo?event=...` | Builds the synthetic demo dataset of one event (or all) on the server. Refused with 403 when `IONOLANDER_READONLY=1`. |

## Server settings

| Variable | Default | Meaning |
|---|---|---|
| `IONOLANDER_DATA_DIR` | `./data` | Raw archive (`raw/`), product stores (`products/`), catalogue (`catalogue.sqlite`) |
| `IONOLANDER_EVENTS` | `data/events.yaml` | Event catalogue |
| `IONOLANDER_DEVICE` | `auto` | `auto`, `cuda`, `metal` or `cpu` |
| `IONOLANDER_CORS_ORIGINS` | Vite dev and preview origins on localhost | Comma-separated origins allowed to call the API from another origin |
| `IONOLANDER_FRONTEND_DIST` | `frontend/dist` | Built client served at `/` when the folder exists |
| `IONOLANDER_READONLY` | unset | `1` disables `POST /api/demo` (public deployments) |
