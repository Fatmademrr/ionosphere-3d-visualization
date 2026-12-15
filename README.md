# IONOLANDER

**Web-based global 3D/4D visualization of ionospheric data.**

IONOLANDER brings archived global total electron content (TEC) products together on a common latitude–longitude–altitude–time grid and shows them on an interactive 3D globe in the browser. No installation is needed to use it.

- **Data:** IGS global ionosphere maps, Madrigal/MIT MAPGPS and DLR IMPC TEC maps, and the space-weather indices Kp, Dst and F10.7.
- **3D field:** a background profile (IRI-Plas or a Chapman layer) is scaled to the observed vertical TEC. The result is consistent with the observations but is a **model-based estimate, not a tomographic reconstruction**, and the interface labels it as such.
- **Client:** GPU volume rendering, slices, a vertical profile at a selected location, and time animation.

Hacettepe University, Computer Engineering, CMP491/492 graduation project (2026–2027). Supervisor: Harun Artuner. Team: Fatma Demir, Gülsu Güngör, Ayşe Budak.

> **Status:** Term 1, early development. Nothing is deployed yet.

## Scope

The plan is iterative. Scope is reviewed at the Term 1 review (R1) and the Term 2 planning (R2).

| Tier | Content | Status |
|---|---|---|
| **Core** (Term 1, by 25 Dec 2026) | Ingestion of IGS GIM, at least one further product (MAPGPS or IMPC) and Kp/F10.7; common grid; VTEC-scaled 3D estimate per product; API prototype; 3D globe with volume rendering and time animation for selected archived events; source and date labels on every layer | Committed |
| **Planned** (Term 2) | Remaining core products; uncertainty-weighted merging with an uncertainty overlay; slices, vertical profile and VTEC time series at a location, VTEC map, Kp timeline; if performance allows, isosurfaces and slant TEC; validation, usability study, deployment | Confirmed in the term work plan (5 Mar 2027) |
| **Future** | Near-real-time operation; HF radio layer; AI-assisted data discovery; more sources (IONOLAB-CIT/MAP, US-TEC, D-RAP); comparison mode, Turkish interface, export and shareable views | Not scheduled |

## Repository layout

```
backend/     Python package `ionolander`: data adapters, processing, REST API (FastAPI)
  src/ionolander/
    ingest/      source adapters (CDDIS/IGS GIM, Madrigal/MAPGPS, ...), raw archive, CLI
    processing/  common grid and harmonization
    compute/     CPU/GPU array back end (NumPy, or CuPy on CUDA)
  tests/
frontend/    Browser client (Vite + React + TypeScript); globe and volume renderer
data/        Local data, git-ignored except fixtures/ (small test samples) and events.yaml
docs/        Requirements, data sources, design decisions (ADRs), CI and ingestion notes
tools/bench/ Benchmark scripts for the client-technology comparison
scripts/     Helper scripts
.github/     CI workflows for the back end and the front end
```

The back end and the front end are built and tested independently. They meet only at the REST API.

## Quickstart

You need Python 3.12 or newer, Node 20 or newer (CI uses Node 22) and Git.

```bash
git clone git@github.com:Fatmademrr/ionosphere-3d-visualization.git
cd ionosphere-3d-visualization
```

**Back end:**

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e "backend[dev]"      # add ,gpu on a machine with an NVIDIA GPU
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

**Data:** downloading archived products needs a free NASA Earthdata account. See [docs/ingestion.md](docs/ingestion.md), for example:

```bash
python -m ionolander events                                       # list the catalogued events
python -m ionolander ingest --source igs-gim --event storm-2024-05
```

**Running the full system** (API and client together, Docker Compose): to be added, see issue #6.

## Documentation

| Topic | Document |
|---|---|
| Users and use cases | [docs/requirements/use-cases.md](docs/requirements/use-cases.md) |
| Archived events (quiet days and storms) | [docs/events.md](docs/events.md), catalogue in [data/events.yaml](data/events.yaml) |
| Data sources (latency, access, licence) | [docs/data-sources.md](docs/data-sources.md) |
| Data ingestion and the raw archive | [docs/ingestion.md](docs/ingestion.md) |
| Client technology decision | [docs/decisions/ADR-0001-client-technology.md](docs/decisions/ADR-0001-client-technology.md) |
| Continuous integration | [docs/ci.md](docs/ci.md) |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before your first change. In short:

- Work on a branch named `<type>/<issue-no>-short-name`, for example `feature/12-ionex-parser`.
- Write commit messages as `<type>(<scope>): <summary> (#<issue-no>)`.
- Open a pull request; another member reviews it and CI must pass before merging.
- Never commit data files or credentials.

## Licence

The code is currently under the [GNU AGPL v3](LICENSE). This is a **placeholder**: the final licence is decided in step S12 (deployment and documentation).

The data products remain under their providers' terms. Each layer shows its source, and attribution notes will be added in S12.
