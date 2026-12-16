# Validation and performance report (S10, S11)

Status: measured on 2026-12-15/16 on one development machine. Every number below can be reproduced
with the command next to it. Requirements are defined in
[requirements/requirements.md](requirements/requirements.md).

## 1. Setup

| Item | Value |
| --- | --- |
| Machine | Apple M2 (8-core CPU, 10-core GPU, 8 GB), macOS, browser window 1920x1080 at device pixel ratio 1 |
| Compute device | Metal through MLX 0.32 (`IONOLANDER_DEVICE=auto`); NumPy reference for comparison |
| CUDA | **not measured**: no NVIDIA GPU available (see [ADR-0003](decisions/ADR-0003-gpu-compute.md)) |
| Browser | Chromium 159 (Playwright) for the client benchmark |
| Grid | `2.5x5`, 93 altitude levels (80-1000 km), 15 min cadence |
| Datasets | 4 events (2 storms, 2 quiet days) x {`observed`, `demo`} = 8 stores |

Observed datasets come from real IONEX files (ESA GSSC mirror): IGS, CODE and UPC final GIMs for
2024-05, IGS final GIMs (legacy `.Z` files) for 2015-03. MAPGPS and IMPC are not included (see
[data-sources.md](data-sources.md)). Demo datasets use two synthetic products with a known truth:
a GIM-like product and a dense regional product with an injected **+1 TECU bias**.

## 2. Model consistency and latency (NFR-1, NFR-3, NFR-4)

```bash
ionolander validate --all --json --out validation.json      # exit code 1 if any check fails
```

- **NFR-1**: the volume integrated over altitude (on the GPU, from the stored 8-bit `ne_q8`)
  against the VTEC the volume was built from; relative RMS over all cells above 1 TECU, 24 epochs
  spread over the event. Limit 5 %.
- **NFR-3**: one volume epoch through the full API app (cold cache, worst of 8 epochs). Limit 2 s.
- **NFR-4**: one vertical profile through the API, 95th percentile of 20 queries. Limit 0.3 s.

Latency is measured in-process (middleware and gzip included, network not included).

| Dataset | NFR-1 rel. RMS | max rel. error | NFR-3 worst epoch | NFR-4 p95 | Result |
| --- | --- | --- | --- | --- | --- |
| storm-2024-05, observed | 0.21 % | 0.87 % | 0.056 s | 0.032 s | pass |
| quiet-2024-05, observed | 0.22 % | 0.88 % | 0.054 s | 0.018 s | pass |
| storm-2015-03, observed | 0.23 % | 0.87 % | 0.052 s | 0.031 s | pass |
| quiet-2015-03, observed | 0.22 % | 0.90 % | 0.083 s | 0.023 s | pass |
| storm-2024-05, demo | 0.21 % | 0.86 % | 0.047 s | 0.038 s | pass |
| quiet-2024-05, demo | 0.22 % | 0.91 % | 0.048 s | 0.019 s | pass |
| storm-2015-03, demo | 0.23 % | 0.90 % | 0.045 s | 0.031 s | pass |
| quiet-2015-03, demo | 0.22 % | 0.90 % | 0.050 s | 0.020 s | pass |

The remaining 0.2 % is the 8-bit log quantization (at most 2.3 % per voxel, averaging out over a
column) and the 10 km altitude step. The peak height recovered from the stored volume differs from
the model hmF2 by 4-7 km (median), less than one altitude step.

What NFR-1 does **not** show: the volume reproduces its input VTEC by construction (Eq. 6 scales
each Chapman profile to it). It checks the implementation and the storage, not whether the
vertical shape is right. The vertical distribution is a model-based estimate; validating it needs
independent profile data (ionosondes, radio occultation), which is out of the current scope.

## 3. Product agreement and bias recovery

`ionolander validate` also compares each input product with the reference product (IGS) on the
common grid.

**Demo datasets (known truth).** The injected +1 TECU bias of the dense product is recovered:

| Event | Estimated bias | RMSE before / after bias removal | Merged-1σ coverage |
| --- | --- | --- | --- |
| storm-2024-05 | +1.03 TECU | 1.86 / 1.51 TECU | 98.0 % |
| quiet-2024-05 | +1.00 TECU | 1.33 / 0.88 TECU | 99.5 % |
| storm-2015-03 | +1.00 TECU | 1.36 / 0.94 TECU | 97.4 % |
| quiet-2015-03 | +1.00 TECU | 1.25 / 0.76 TECU | 98.3 % |

**Observed 2024-05 datasets.** CODE and UPC against IGS final (all cells and epochs where both have
data):

| Event | Product | Bias | RMSE after bias removal | Relative | Inside merged 1σ |
| --- | --- | --- | --- | --- | --- |
| storm-2024-05 | CODE | −0.80 TECU | 3.51 TECU | 12.4 % | 22.9 % |
| storm-2024-05 | UPC | +0.24 TECU | 3.84 TECU | 13.6 % | 59.2 % |
| quiet-2024-05 | CODE | −1.08 TECU | 2.32 TECU | 7.5 % | 27.4 % |
| quiet-2024-05 | UPC | −0.05 TECU | 2.46 TECU | 7.9 % | 60.1 % |

Reading: the analysis centres agree to about 2.3-2.5 TECU on the quiet day and 3.5-3.8 TECU in the
storm, as expected when gradients are steep. CODE falls inside the merged 1σ band only about a
quarter of the time, so its representativeness error (`sigma_r` = 1.0 TECU in
`processing/config.PRODUCT_SETTINGS`) is probably too small for storm conditions; tuning `sigma_r`
against these numbers is an open task. For the 2015 events only IGS is available, so there is no
agreement check.

## 4. GPU kernels (NFR-8)

```bash
ionolander device --bench
```

Eq. 6 volume kernel (one epoch, all columns), Metal on the M2 against the NumPy reference:

| Grid | Voxels | NumPy reference | Metal | Speed-up |
| --- | --- | --- | --- | --- |
| 2.5x5 | 488,808 | 11.8-12.5 ms | 0.47-0.49 ms | about 25x |
| 1x1 | 6,059,880 | 148-154 ms | 2.2-3.3 ms | 47-67x |

Ranges are over two runs on 2026-12-16. Every kernel's output is compared with the reference in
`backend/tests/test_kernels.py` (Metal tests marked `metal`).

Pipeline run times for real data (`ionolander process`, Metal): storm-2015-03 (192 epochs) 5.5 s,
quiet-2015-03 (96 epochs) 4.0 s, including reading the IONEX files.

## 5. Client rendering (NFR-2, NFR-12)

Measured with the shared harness (`?bench` in the client URL, procedure in
[benchmarks/procedure.md](benchmarks/procedure.md)); 1920x1080, real storm volume with the slice and
all overlays on:

| Metric | Result | Limit |
| --- | --- | --- |
| Mean FPS (3 runs) | 60.0 / 59.8 / 59.9 (display cap) | 30 (NFR-2) |
| Minimum FPS | 43.9 / 41.2 / 47.8 | — |
| Median frame time | 12.7-14.2 ms | — |
| Time to first image | 1,179 / 372 / 314 ms | 5 s (NFR-12) |
| Build size | 991 kB, 279 kB gzip | — |

Before the volume was drawn at half resolution the same scene ran at 28.5 FPS; details in
[decisions/client-technology.md](decisions/client-technology.md). Raw results:
`docs/benchmarks/results/threejs-ionolander-m2-{1,2,3}.json`.

## 6. Tests

| Suite | Command | Result |
| --- | --- | --- |
| Backend unit and integration | `cd backend && make test` | see the final run in the README status section |
| Backend Metal kernels | `cd backend && make test-metal` | run on the M2 |
| Network smoke tests | `IONOLANDER_NETWORK_TESTS=1 pytest -m network` | 6 passed, 2 skipped (no CDDIS credentials, no Madrigal identity) |
| Frontend | `cd frontend && npm test` | see the README status section |
| Benchmark tools | `node --test tools/bench/tests/harness.test.mjs` and `pytest tools/bench/tests` | 3 and 8 passed |

## 7. Not validated yet

- CUDA on an NVIDIA GPU (only the CUDA sources' syntax is checked).
- The vertical structure against independent data (ionosondes, radio occultation, in-situ density).
- MAPGPS and IMPC readers against real files.
- Safari and mobile devices (not required).
- Usability (NFR-6: SUS study with the kit in [usability/sus.md](usability/sus.md)).
- NFR-7: Firefox and Edge smoke tests (checklist in the same kit).
- Latency over a real network and with several users.
