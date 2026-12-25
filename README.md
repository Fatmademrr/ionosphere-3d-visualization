# IONOLANDER

[![Backend CI](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/backend.yml/badge.svg)](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/backend.yml)
[![Frontend CI](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/frontend.yml/badge.svg)](https://github.com/Fatmademrr/ionosphere-3d-visualization/actions/workflows/frontend.yml)

**Web-based global 3D/4D visualization of ionospheric data.**

IONOLANDER brings archived global total electron content (TEC) products together on a common latitude–longitude–altitude–time grid and shows them on an interactive 3D globe in the browser. No installation is needed to use it.

- **Data:** IGS global ionosphere maps, Madrigal/MIT MAPGPS and DLR IMPC TEC maps, and the space-weather indices Kp, Dst and F10.7.
- **3D field:** a Chapman profile, with its peak height and thickness from a simple empirical background model, is scaled to the observed vertical TEC. The result is consistent with the observations but is a **model-based estimate, not a tomographic reconstruction**, and the interface labels it as such.
- **GPU:** the processing kernels are written once in portable C and run on NVIDIA GPUs (CUDA through CuPy), on Apple-silicon GPUs (Metal through MLX) or on the CPU (NumPy reference).
- **Client:** GPU volume rendering, slices, a vertical profile and slant TEC at a selected location, difference maps against a quiet day, and time animation, in English and Turkish.

Hacettepe University, Computer Engineering, CMP491/492 graduation project (2026–2027). Supervisor: Harun Artuner. Team: Fatma Demir, Gülsu Güngör, Ayşe Budak.

> **Status:** Term 1. The full pipeline runs locally end to end (download → common grid → merge → 3D estimate → API → 3D client) for the four catalogued events; nothing is deployed. Measured results: [docs/validation.md](docs/validation.md). Not done yet: the CUDA path on a real NVIDIA GPU, MAPGPS and IMPC with real files, the CesiumJS and Unity comparison prototypes, the usability study.

## Scope

The plan is iterative. Scope is reviewed at the Term 1 review (R1) and the Term 2 planning (R2).

| Tier | Content | Status | Implemented (2026-12-16, local branch) |
|---|---|---|---|
| **Core** (Term 1, by 25 Dec 2026) | Ingestion of IGS GIM, at least one further product (MAPGPS or IMPC) and Kp/F10.7; common grid; VTEC-scaled 3D estimate per product; API prototype; 3D globe with volume rendering and time animation for selected archived events; source and date labels on every layer | Committed | All, with CODE and UPC GIMs as the further products; MAPGPS and IMPC readers exist but are untested on real files |
| **Planned** (Term 2) | Remaining core products; uncertainty-weighted merging with an uncertainty overlay; slices, vertical profile and VTEC time series at a location, VTEC map, Kp timeline; if performance allows, isosurfaces and slant TEC; validation, usability study, deployment | Confirmed in the term work plan (5 Mar 2027) | Merging with uncertainty, slices, profile, series, VTEC map, Kp timeline, slant TEC, validation; open: isosurfaces, usability study, deployment |
| **Future** | Near-real-time operation; HF radio layer; AI-assisted data discovery; more sources (IONOLAB-CIT/MAP, US-TEC, D-RAP); comparison mode, Turkish interface, export and shareable views | Not scheduled | Comparison against a quiet day, Turkish interface, PNG/CSV export, shareable links; the rest open |

## Repository layout

```
backend/     Python package `ionolander`: data adapters, processing, GPU kernels, REST API (FastAPI)
  src/ionolander/
    ingest/      downloaders and source adapters (IGS/CODE/UPC GIM, MAPGPS, IMPC, indices), raw archive
    processing/  common grid, harmonization, Eq. 5 merge, Eq. 6 volume, product store, validation
    compute/     device selection and the 15 kernels (CUDA, Metal, NumPy reference)
    api/         REST API and static hosting of the built client
  tests/
frontend/    Browser client (Vite + React + TypeScript, Three.js WebGL2)
data/        Local data, git-ignored except fixtures/ (small test samples) and events.yaml
docs/        Architecture, API, requirements, data sources, decisions (ADRs), validation, usability kit
tools/bench/ Client benchmark harness and scoring scripts
scripts/     dev.sh: set up and run the whole system locally
docker-compose.yml, docker-compose.gpu.yml, .env.example   container setup (see below)
.github/     CI workflows, pull request and issue templates
```

The back end and the front end are built and tested independently. They meet only at the REST API
([docs/api.md](docs/api.md)); the overall design is in [docs/architecture.md](docs/architecture.md).

## Quickstart

You need Python 3.12 or newer, Node 20 or newer (CI uses Node 22) and Git.

```bash
git clone git@github.com:Fatmademrr/ionosphere-3d-visualization.git
cd ionosphere-3d-visualization
```

**Back end:**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e "backend[dev]"      # add ,gpu (NVIDIA) or ,metal (Apple silicon) for the GPU kernels
pre-commit install                 # lint and format checks before every commit
pytest backend
```

Details, including GPU setup: [backend/README.md](backend/README.md).

**Front end:**

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

Details: [frontend/README.md](frontend/README.md).

**Running the full system locally** (one process serves the API and the built client). The
shortest way is `scripts/dev.sh`: it creates `.venv` with the right GPU extra, builds the client,
builds demo data if there is none and starts the server. Step by step:

```bash
cd frontend && npm install && npm run build && cd ..
ionolander demo --all              # synthetic demo datasets for every event, no downloads (seconds)
ionolander serve                   # http://127.0.0.1:8000  (API docs at /api/docs)
```

**Real data.** The IGS, CODE and UPC maps come from the ESA GSSC mirror without an account; CDDIS
needs a free NASA Earthdata login and MAPGPS a Madrigal identity (see
[docs/ingestion.md](docs/ingestion.md)):

```bash
ionolander events                                     # list the catalogued events
ionolander process --event storm-2024-05              # download, process, store (about a minute)
ionolander validate --all                             # model consistency and API latency checks
ionolander device --bench                             # which GPU is used, and how fast
```

**Static demo build (no server).** For presentations and reviews the client can run from plain
static files: the processed datasets are exported once, and the browser computes profiles, time series,
difference maps and slant TEC itself with the same formulas as the API. Any static host (or
`npx vite preview`) serves the result; nothing is downloaded at run time.

```bash
ionolander demo --all                                 # or process real events first
scripts/build-static.sh                               # export + build -> frontend/dist
```

The export keeps every 4th epoch (hourly) and the volume at level of detail 1 (about 15 MB for the
four demo events); see `tools/static/export_static.py` for the options.

**Docker Compose** (CPU image; NVIDIA override in `docker-compose.gpu.yml`; written but not yet
tested, Docker was not available on the development machine):

```bash
cp .env.example .env                                  # optional: ports, device, credentials
docker compose up --build                             # client at http://localhost:8080
docker compose exec api ionolander demo --all
```

Metal is not available inside containers; on a Mac, run the back end natively to use the GPU.

## Documentation

| Topic | Document |
|---|---|
| Using the client | [docs/user-guide.md](docs/user-guide.md) |
| Architecture, data formats, GPU kernels | [docs/architecture.md](docs/architecture.md) |
| REST API | [docs/api.md](docs/api.md) (interactive docs at `/api/docs` when the server runs) |
| Users and use cases | [docs/requirements/use-cases.md](docs/requirements/use-cases.md) |
| Requirements and their status | [docs/requirements/requirements.md](docs/requirements/requirements.md) |
| Archived events (quiet days and storms) | [docs/events.md](docs/events.md), catalogue in [data/events.yaml](data/events.yaml) |
| Data sources (latency, access, licence) | [docs/data-sources.md](docs/data-sources.md) |
| Data ingestion and the raw archive | [docs/ingestion.md](docs/ingestion.md) |
| Adding a data source | [docs/adapters.md](docs/adapters.md) |
| Validation and performance results | [docs/validation.md](docs/validation.md) |
| Usability study kit (SUS, browser checklist) | [docs/usability/sus.md](docs/usability/sus.md) |
| Design decisions | [docs/decisions.md](docs/decisions.md) (log), ADRs in [docs/decisions/](docs/decisions/) |
| Client benchmark | [docs/benchmarks/procedure.md](docs/benchmarks/procedure.md), [docs/decisions/client-technology.md](docs/decisions/client-technology.md) |
| Meeting notes | [docs/meetings/](docs/meetings/) |
| Status of every issue and proposal step | [docs/issue-status.md](docs/issue-status.md) |
| Continuous integration, GitHub settings | [docs/ci.md](docs/ci.md), [docs/github-setup.md](docs/github-setup.md) |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before your first change. In short:

- Work on a branch named `<type>/<issue-no>-short-name`, for example `feature/12-ionex-parser`.
- Write commit messages as `<type>(<scope>): <summary> (#<issue-no>)`.
- Open a pull request; another member reviews it and CI must pass before merging.
- Never commit data files or credentials.

## Licence

The code is currently under the [GNU AGPL v3](LICENSE). This is a **placeholder**: the final licence is decided in step S12 (deployment and documentation).

The data products remain under their providers' terms. Each dataset records its sources, and the client and CSV exports show the attribution of every source ([docs/data-sources.md](docs/data-sources.md)).
