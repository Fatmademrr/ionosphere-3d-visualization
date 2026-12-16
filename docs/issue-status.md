# Issue and step status (2026-12-16)

Snapshot of what the local branch `feature/gpu-full-system` contains for each open issue and for
the proposal's solution steps (Table 4). Nothing on this branch is committed yet; use this table to
split the work into one pull request per issue. "Done" means implemented and tested locally;
"partly" names what is missing.

## Issues

| # | Issue | Status | Where |
| --- | --- | --- | --- |
| 1 | Repository structure, README, contribution guide | done | `README.md`, `CONTRIBUTING.md` |
| 2 | Python backend project | done | `backend/pyproject.toml` (extras `gpu`, `metal`, `madrigal`, `dev`), `backend/Makefile` |
| 3 | Frontend project (Vite + React + TypeScript) | done | `frontend/` |
| 4 | GitHub Actions CI | done (runs on GitHub after the push) | `.github/workflows/`, `docs/ci.md` |
| 5 | PR workflow, templates, branch protection | partly: templates done; labels and milestones exist; branch protection is not available for a private repository on the free plan; project board not set up | `.github/`, `docs/github-setup.md` |
| 6 | Docker Compose environment | partly: files written, **not tested** (no Docker on the development machine) | `docker-compose*.yml`, `backend/Dockerfile*`, `frontend/Dockerfile`, `.env.example` |
| 7 | Personas and use cases | done (merged in #37) | `docs/requirements/use-cases.md` |
| 8 | Functional and non-functional requirements | done | `docs/requirements/requirements.md` |
| 9 | Data-source inventory | partly: GIM, Kp/F10.7 and Dst field-checked; CDDIS, MAPGPS and IMPC need accounts | `docs/data-sources.md` |
| 10 | Event catalogue | done (PR #40 open) | `data/events.yaml`, `docs/events.md` |
| 11 | Meeting notes and decision log | partly: log and template done; notes of past meetings must come from the team | `docs/decisions.md`, `docs/meetings/` |
| 12 | Synthetic Chapman test volume | done | `processing/chapman.py`, `ionolander synthetic` |
| 13 | Prototype A: CesiumJS | **not done** | — |
| 14 | Prototype B: Three.js | done, grown into the product client | `frontend/src/renderer/three/` |
| 15 | Prototype C: Unity WebGL | **not done** (needs the Unity editor) | — |
| 16 | Measure and compare prototypes | partly: Three.js measured; CesiumJS and Unity have no prototype | `docs/decisions/client-technology.md`, `docs/benchmarks/results/` |
| 17 | Decision matrix and provisional ADR | done (provisional until #13/#15 are measured) | `docs/decisions/ADR-0001-client-technology.md` |
| 18 | Data-access smoke tests | done (6 pass, 2 skip without accounts) | `backend/tests/test_network.py` |
| 19 | Architecture, data model, storage ADR | done | `docs/architecture.md`, `docs/api.md`, ADR-0002, ADR-0003 |
| 20 | Adapter interface and provenance schema | done | `ingest/adapter.py`, `ingest/dummy.py`, `docs/adapters.md`, `tests/test_adapter_contract.py` |
| 21 | Raw archive, checksums, ingestion CLI | done | `ingest/archive.py`, `ingest/cli.py` |
| 22 | CDDIS downloader (Earthdata) | done; real CDDIS download not run (no credentials); GSSC mirror as fallback | `ingest/cddis.py`, `ingest/gssc.py` |
| 23 | IONEX parser | done | `ingest/ionex.py`, `ingest/compression.py` (`.Z`) |
| 24 | Reference-file tests for IONEX | done | `tests/test_ionex.py`, `tests/fixtures/` |
| 25 | Madrigal / MAPGPS adapter | partly: implemented against a synthetic file; real download needs the Madrigal identity | `ingest/madrigal.py` |
| 26 | DLR IMPC adapter | partly: reader from the documented format; no real file (registration needed) | `ingest/impc.py` |
| 27 | Index adapters (Kp, Dst, F10.7) | done | `ingest/indices.py` |
| 28 | Unified dataset writer and validation | done | `ingest/dataset.py` |
| 29 | Common 4D grid | done | `processing/grid.py` |
| 30 | Horizontal resampling | done (GPU kernels) | `processing/harmonize.py`, kernels `resample_*` |

## Solution steps (proposal Table 4)

| Step | Output in the proposal | Status |
| --- | --- | --- |
| S4 Processing and harmonization | 4D grid per product, derived fields, web-ready chunks, quality report | done: `processing/`, `ionolander process`, quality flags, `build-dataset` reports |
| S5 Backend API prototype | API for volumes, maps and indices; containerized service | done: `api/`, `docs/api.md`; container untested |
| S6 3D visualization core | Globe with GPU volume renderer and time slider | done: `frontend/` |
| S7 Integration and initial evaluation | End-to-end prototype, consistency and performance checks | done: `ionolander validate`, `docs/validation.md` |
| S8 Pipeline and API refinement | Additional products, uncertainty-weighted merging, improved API | done for CODE/UPC GIMs and the Eq. 5 merge; MAPGPS/IMPC with real files open |
| S9 Interactive analysis features | Slices, profile and VTEC panels, VTEC map, uncertainty and source layers, Kp timeline | done |
| S10 Testing, validation, refinement | Test suite, validation statistics, performance measurements | partly: suites and statistics done; CUDA run and independent profile validation open |
| S11 Usability evaluation | SUS results | kit ready (`docs/usability/sus.md`); study not run |
| S12 Deployment and documentation | Deployed version, user and developer docs, licence and attribution | partly: local run (`scripts/dev.sh`), Docker files, docs and attribution done; no deployment, licence decision open |

## Outside this branch

These need a person, an account or a decision and were deliberately not done here:

- pushing the branch and opening pull requests; GitHub settings (#5);
- Earthdata and Madrigal accounts for the CDDIS and MAPGPS downloads (personal identity);
- the CUDA run on an NVIDIA GPU (ADR-0003);
- the CesiumJS and Unity prototypes (#13, #15);
- Firefox and Edge checks, and the SUS study (S11);
- supervisor confirmation of the *proposed* entries in the decision log.
