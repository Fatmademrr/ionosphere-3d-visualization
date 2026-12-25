# Functional and non-functional requirements

| | |
|---|---|
| Issue | #8 (step S1) |
| Status | Draft for supervisor review; implementation status as of 2026-12-16 (branch `feature/gpu-full-system`) |
| Source | [use-cases.md](use-cases.md) (UC-1 to UC-6, US-1 to US-21); proposal success criteria; issues #1-#30 |
| Measured by | `ionolander validate`, the client benchmark (`?bench`), the test suites, the usability study (S11) |

Every requirement has a unique number, traces to a use case or a proposal criterion, and states how it is tested.
Priorities use MoSCoW: **Must** = core tier (Term 1), **Should** = planned tier (Term 2), **Could** = future tier,
**Won't** = out of scope for this project. Several Could items were built early because they cost little once the
core existed; they stay Could, so they can be dropped without touching the core.

## 1. Functional requirements

| ID | Requirement | Use case / story | Priority | Term | Status | Verified by |
|---|---|---|---|---|---|---|
| FR-1 | The client runs in a current desktop browser without installation; one command serves API and client together. | UC-1 / US-1 | Must | T1 | Done | `ionolander serve` serves `frontend/dist`; README quickstart |
| FR-2 | The user selects an archived event and a dataset (observed or demo, grid) for it. | UC-1, UC-2 / US-4, US-8 | Must | T1 | Done | Dataset picker; `GET /api/datasets` |
| FR-3 | The system shows the 3D electron density of the selected epoch on a globe (volume rendering), with opacity, density range and vertical exaggeration controls. | UC-1 / US-2 | Must | T1 | Done | Visual check; client benchmark |
| FR-4 | The user picks the epoch with a time slider, steps, or plays the event as an animation at a chosen speed. | UC-1 / US-3 | Must | T1 | Done | Timeline component; `App.test.tsx` |
| FR-5 | The interface states that the 3D density is a model-based estimate scaled to the observed VTEC, not a tomographic reconstruction. | UC-1, UC-5 / US-5 | Must | T1 | Done | Note in the layer panel and under every profile; CSV header |
| FR-6 | Every layer shows its source products, reference product, biases, observed and model-filled shares and the processing device. | UC-5 / US-6 | Must | T1 | Done | Dataset panel; `GET /api/datasets/{id}` |
| FR-7 | A REST API lists events, datasets and epochs and returns volumes, VTEC maps and indices with grid, units and provenance. | UC-6 / US-7 | Must | T1 | Done | `tests/test_api.py`; [api.md](../api.md) |
| FR-8 | The user switches between a storm and its paired quiet day; the client offers the pair's difference map (TECU or %). | UC-2 / US-8, US-19 | Must (switch), Could (difference) | T1 | Done | `delta=pair` in `tests/test_api.py` |
| FR-9 | The timeline shows Kp by storm level and the area-mean VTEC, and selecting a point on it jumps to that epoch. | UC-2 / US-9 | Should | T2 | Done | Timeline component |
| FR-10 | Clicking a location shows the vertical Ne profile with hmF2 and NmF2, VTEC, its 1-sigma uncertainty and foF2. | UC-3 / US-10 | Should | T2 | Done | `GET /profile`; profile panel |
| FR-11 | The VTEC time series at the selected location is shown for the merged field, each product and the quiet-day reference. | UC-3 / US-11 | Should | T2 | Done | `GET /series?compare=pair` |
| FR-12 | The user cuts the volume at a chosen altitude (horizontal slice). A vertical (meridian) slice is not built yet. | UC-1 / US-12 | Should | T2 | Partly done | Slice layer |
| FR-13 | The user sees the uncertainty map (sigma), model-filled cells (hatched) and, at a selected location, the number of contributing products. | UC-3, UC-5 / US-13 | Should | T2 | Done | Map variable `vtec_sigma`, "Model-filled cells" layer, location readout (`n_products`) |
| FR-14 | Products are merged into one field by inverse-variance weighting after bias removal against a reference product (proposal Eq. 5). | UC-1, UC-5 / US-14 | Should | T2 | Done | `tests/test_processing.py::test_merge_*` |
| FR-15 | For a selected station, slant TEC and the L1 range delay are given along lines of sight and as a sky map. | UC-3 / US-15 | Should (if performance allows) | T2 | Done | `GET /slant`, `GET /skymap` |
| FR-16 | The current view is exported as a PNG image. Video export is not built. | UC-4 / US-16 | Could | - | Partly done | PNG button |
| FR-17 | The map on screen is downloaded as CSV with source, attribution and the model-estimate note. | UC-4 / US-17 | Could | - | Done | `format=csv` test in `tests/test_api.py` |
| FR-18 | A link reproduces the view (dataset, epoch, layers, ranges, station, camera, language). | UC-4 / US-18 | Could | - | Done | `src/state/viewState.test.ts` |
| FR-19 | Two datasets side by side in split view. (The difference map of FR-8 covers the main comparison need.) | UC-2 / US-19 | Could | - | Not started | - |
| FR-20 | Near-real-time maps and alerts for a region. | UC-3 / US-20 | Won't (this project) | - | Not started | - |
| FR-21 | The interface is available in Turkish and English. | UC-1 / US-21 | Could | - | Done | `src/i18n/strings.test.ts` |
| FR-22 | Raw files are archived with SHA-256 checksums and a manifest; repeated downloads are skipped; the archive can be verified. | UC-5, UC-6 | Must | T1 | Done | `ionolander verify-archive`; `tests/test_archive.py` (#21) |
| FR-23 | Adapters read IGS GIM (IONEX), MAPGPS, IMPC and the Kp, Dst and F10.7 indices into one dataset schema. | UC-6 | Must | T1 | Done (MAPGPS and IMPC not run against real files, see section 5) | `tests/test_adapter_contract.py` (#20, #22-#28) |
| FR-24 | All products are resampled to one configurable 4D grid (lat, lon, alt, time). | UC-1, UC-6 | Must | T1 | Done | `tests/test_grid.py`, `tests/test_processing.py` (#29, #30) |
| FR-25 | A synthetic Chapman volume with an analytic VTEC can be generated for tests and benchmarks. | - | Must | T1 | Done | `ionolander synthetic`; #12 |
| FR-26 | Numerical kernels run on an NVIDIA GPU (CUDA), an Apple GPU (Metal) or the CPU, chosen automatically or by `IONOLANDER_DEVICE`. | Proposal (GPU acceleration) | Must | T1 | Done (CUDA path compiled and syntax-checked, not run on NVIDIA hardware) | `tests/test_kernels.py` |

## 2. Non-functional requirements

| ID | Requirement | Measurement method | Priority | Current result (2026-12-16) | Status |
|---|---|---|---|---|---|
| NFR-1 | VTEC consistency: the relative RMS difference between the VTEC integrated from the delivered 3D volume and the VTEC it was built from is at most 5 %. | `ionolander validate --all` (decodes the 8-bit volume on the compute device and integrates every column) | Must | 0.21-0.23 % on all 8 datasets (4 real, 4 demo) | Met |
| NFR-2 | At least 30 FPS at 1920x1080 on a mid-range GPU with the full scene (volume, slice, overlays). | Client benchmark `?bench` ([procedure](../benchmarks/procedure.md)), median of runs | Must | 59.9 FPS mean, 43.9 min (Apple M2 integrated GPU, Chromium 159); discrete-GPU machine still to measure | Met on the integrated GPU |
| NFR-3 | Loading one epoch (volume) takes at most 2 s. | `ionolander validate` (cold request through the app, in-process) and browser resource timing | Must | 0.05-0.09 s in-process; whole page with data under 0.3 s on localhost | Met (remote network not measured) |
| NFR-4 | A profile query answers within 300 ms. | `ionolander validate` (95th percentile of 20 random queries) | Must | 0.02-0.08 s | Met |
| NFR-5 | Final products can be ingested within 24 h of their publication. | Compare `retrieved_at` with the provider's publication time in the raw manifest | Should | Ingestion is on demand (`ionolander ingest/process`); no scheduler yet | Not measured |
| NFR-6 | System Usability Scale score of at least 70. | SUS study with the kit in [../usability/sus.md](../usability/sus.md) (S11) | Must | Study not run yet | Open |
| NFR-7 | Works in current Chrome, Firefox and Edge on desktop. | Manual smoke test per browser with the checklist in [../usability/sus.md](../usability/sus.md) | Must | Chromium 159 checked; Firefox and Edge not yet | Partly checked |
| NFR-8 | GPU kernels give the same results as the NumPy reference within stated tolerances, and the CPU fallback works without a GPU. | `tests/test_kernels.py` (reference vs device), CI on Linux without GPU | Must | Metal: all kernel tests pass; CUDA: kernels compile under clang's CUDA front end, not run on hardware | Met on Metal and CPU |
| NFR-9 | Every dataset carries provenance: source, product, version, retrieval time, publication delay, quality flag and raw-file checksum. | Adapter contract tests; dataset schema validation | Must | All adapters pass the contract tests | Met |
| NFR-10 | No credentials or downloaded data files are committed or baked into images; restricted data (Dst) is not redistributed. | Review, `.gitignore`, test fixtures are synthetic where licences forbid copies | Must | Credentials only from environment or `~/.netrc`; Dst fixtures synthetic | Met |
| NFR-11 | Charts have a table view, colour scales stay readable with colour-vision deficiencies, and status colours always come with a text label. | Palette validator; component review | Should | Categorical palette validated on the dark surface; every chart has "Show table" | Met |
| NFR-12 | Time to first image is under 5 s on a cached volume. | Client benchmark | Should | 0.37 s (median of 3) | Met |
| NFR-13 | Continuous integration runs lint, type checks, tests and the client build on every pull request. | GitHub Actions ([../ci.md](../ci.md)) | Must | Workflows exist; required-check setting needs repository admin | Partly done |

## 3. Acceptance criteria for the core requirements

**FR-3 (3D density)**
- *Given* a processed storm dataset is selected, *when* the user turns on "3D electron density", *then* the globe shows
  the volume of the current epoch within 2 s and the layer panel shows the density range, opacity and exaggeration controls.
- *Given* the browser has no WebGL 2, *when* the client starts, *then* it opens the 2D map and says why.

**FR-4 (time)**
- *Given* a dataset with N epochs, *when* the user presses play, *then* the epoch advances one step at a time and the
  clock, Kp, timeline playhead and globe all show the same epoch; *when* data for the next epoch is still loading, the
  animation waits instead of skipping it.

**FR-5 (estimate label)**
- *Given* the 3D density or the slice is on, *when* the layer panel is open, *then* it states that the density is a
  model-based estimate scaled to VTEC; *given* a location is selected, *then* the profile panel repeats the statement.

**FR-6 (provenance)**
- *Given* any dataset, *when* the user opens the dataset panel, *then* it lists the sources, the reference product,
  each product's bias, the observed and model-filled shares, the compute device and the input files with checksums.

**FR-7 (API)**
- *Given* the API runs, *when* a client requests `GET /api/datasets/{id}/volume?t=k`, *then* it receives
  `nalt*nlat*nlon` bytes with `X-Volume-Shape`, `X-Log-Range`, `X-Axes` and `X-Time` headers, gzip-compressed when
  accepted, and `304 Not Modified` on a repeated request with the ETag.

**FR-22 (archive)**
- *Given* a file was downloaded once, *when* the same ingestion runs again, *then* no request is sent and the manifest
  is unchanged; *when* a stored file is altered, *then* `ionolander verify-archive` reports a checksum mismatch.

**NFR-1 (consistency)**
- *Given* a processed dataset, *when* `ionolander validate --dataset <id>` runs, *then* it reports the relative RMS of
  integrated vs input VTEC and exits with status 1 if it exceeds 5 %.

**NFR-3 / NFR-4 (latency)**
- *Given* a processed dataset on the server's disk, *when* `ionolander validate` requests eight cold epochs and twenty
  profiles, *then* the slowest epoch takes at most 2 s and the 95th-percentile profile at most 300 ms.

## 4. Traceability: requirements to issues and steps

| Requirement | Issues / steps | Main code |
|---|---|---|
| FR-1 | #1, #3, S12 | `frontend/`, `backend/src/ionolander/api/app.py` |
| FR-2, FR-8 | #10, S6, S9 | `data/events.yaml`, `api/app.py` (`_pair_product`), `frontend/src/components/Chrome.tsx` |
| FR-3, NFR-2, NFR-12 | #13-#17, S6, S9 | `frontend/src/renderer/three/` |
| FR-4, FR-9 | S9 | `frontend/src/components/Timeline.tsx` |
| FR-5, FR-6, NFR-9 | #19, #20, S8 | `ingest/adapter.py` (`Provenance`), `frontend/src/components/InfoRail.tsx` |
| FR-7, NFR-3, NFR-4 | #19, S5 | `backend/src/ionolander/api/` |
| FR-10, FR-11, FR-15 | S7, S8 | `api/data.py`, `compute/ops.py` (`slant_tec`) |
| FR-12, FR-13 | S8, S9 | `renderer/three/shaders.ts`, `processing/merge.py` |
| FR-14 | S4 | `processing/merge.py`, kernel `merge_ivw` |
| FR-16-FR-18, FR-21 | S9 (future tier) | `frontend/src/App.tsx`, `state/viewState.ts`, `i18n/` |
| FR-22 | #21 | `ingest/archive.py` |
| FR-23 | #20, #22-#28 | `ingest/` |
| FR-24 | #29, #30 | `processing/grid.py`, `processing/harmonize.py` |
| FR-25 | #12 | `processing/chapman.py` |
| FR-26, NFR-8 | #2, S6 | `compute/` |
| NFR-1 | S7, S10 | `processing/validate.py`, `processing/volume.py` |
| NFR-5 | #9, #18, #22 | `ingest/` (manifest `retrieved_at`) |
| NFR-6, NFR-7, NFR-11 | S11 | `docs/usability/sus.md` |
| NFR-10 | #1, #6, #9 | `.gitignore`, `docker-compose.yml`, `tests/fixtures/` |
| NFR-13 | #4, #5 | `.github/workflows/` |

## 5. Known gaps

- MAPGPS (Madrigal) and IMPC adapters are tested against synthetic files in the documented formats only: Madrigal needs
  a user identity in the environment, IMPC needs a registered account and has no historical archive path yet
  ([data-sources.md](../data-sources.md), items 2 and 3).
- The CUDA kernels have not run on NVIDIA hardware; they share their source with the Metal kernels, which are tested.
- NFR-5 needs a scheduled ingestion job (future) before it can be measured.
- NFR-6 and NFR-7 need the usability study and the Firefox/Edge checks.
