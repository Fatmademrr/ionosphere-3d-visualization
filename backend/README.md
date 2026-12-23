# IONOLANDER back end

One Python package (`ionolander`) for the data adapters, the processing pipeline, the GPU kernels
and the REST API. The design is described in [../docs/architecture.md](../docs/architecture.md).

The numerical hot paths (regridding, the Eq. 5 merge, the Eq. 6 Chapman volume, column integrals,
quantization, slant TEC) are 15 custom kernels written once in portable C
(`src/ionolander/compute/kernels/`). They run on:

- **NVIDIA GPUs** with CUDA, compiled at run time through [CuPy](https://cupy.dev) (`[gpu]` extra);
- **Apple-silicon GPUs** with Metal, compiled at run time through [MLX](https://github.com/ml-explore/mlx) (`[metal]` extra);
- **the CPU**, with the NumPy reference implementation, which is also the ground truth every GPU
  result is tested against.

So everyone on the team can run everything, with or without a GPU. Why this design:
[ADR-0003](../docs/decisions/ADR-0003-gpu-compute.md).

## Requirements

| | CPU only (any OS) | CUDA | Metal |
|---|---|---|---|
| Python | 3.12 or newer | 3.12 or newer | 3.12 or newer |
| Hardware | – | NVIDIA GPU | Apple M1 or newer |
| Driver / OS | – | NVIDIA driver for CUDA 12.x (Linux or Windows) | a macOS version supported by MLX (see its install guide) |

## Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip

pip install -e "backend[dev]"        # CPU
pip install -e "backend[dev,gpu]"    # + CUDA, on an NVIDIA machine
pip install -e "backend[dev,metal]"  # + Metal, on an Apple-silicon Mac
pip install -e "backend[madrigal]"   # optional: Madrigal client for MIT MAPGPS

pre-commit install                   # lint/format checks on every commit
```

Check the setup:

```bash
pytest backend
ionolander device                    # which device runs the kernels
ionolander device --bench            # GPU vs NumPy reference timing of the volume kernel
```

`ionolander device` prints `cuda`, `metal` or `cpu`. For CUDA, check the driver with `nvidia-smi`;
if CuPy cannot find CUDA, see the
[CuPy installation guide](https://docs.cupy.dev/en/stable/install.html).

## Commands

All commands accept `-v` for debug logging and `--help`.

| Command | What it does |
|---|---|
| `ionolander events` | List the catalogued events (`data/events.yaml`) |
| `ionolander ingest --source S --event E` | Download a source's files for an event into the raw archive |
| `ionolander import --source S --product P --date D FILES` | Add hand-downloaded files (e.g. DLR IMPC) to the archive |
| `ionolander verify-archive` | Re-hash every archived file |
| `ionolander indices --event E` | Kp, ap, F10.7 (GFZ) and Dst (Kyoto) for an event |
| `ionolander build-dataset --source S --event E` | One source as a unified dataset with a report (inspection) |
| `ionolander process --event E [--source S ...]` | Full pipeline from real products: harmonize, merge, volume, store |
| `ionolander demo --all` / `--event E` | The same pipeline from synthetic products, no downloads |
| `ionolander synthetic` | Analytic Chapman test volume with a known VTEC |
| `ionolander datasets [--remove ID]` | List (or remove) processed datasets |
| `ionolander validate --all` / `--dataset ID` | Model consistency (NFR-1) and API latency (NFR-3, NFR-4) checks |
| `ionolander device [--bench]` | Compute device report and kernel benchmark |
| `ionolander serve [--port 8000]` | REST API under `/api` (docs at `/api/docs`), plus the built client at `/` |

Settings are environment variables (`IONOLANDER_DATA_DIR`, `IONOLANDER_DEVICE`, `IONOLANDER_GRID`,
...); the full list is in [../docs/architecture.md](../docs/architecture.md#8-configuration).

## Development tasks

Run from `backend/`:

| Command | What it does |
|---|---|
| `make install` / `make install-gpu` / `make install-metal` | Editable install with dev tools (and CuPy or MLX) |
| `make lint` | `ruff check` and `ruff format --check` |
| `make format` | Apply ruff fixes and formatting |
| `make typecheck` | mypy (strict) |
| `make test` | Tests on the CPU; GPU and network tests are skipped |
| `make test-gpu` | Only the tests marked `gpu`, forced onto CUDA |
| `make test-metal` | Only the tests marked `metal`, forced onto Metal |
| `make cov` | Tests with a coverage report |

Network tests (real downloads) run with `IONOLANDER_NETWORK_TESTS=1 pytest -m network`.

## Writing GPU code

**New kernel.** Add the body `<name>_body(int gid, ...)` to `compute/kernels/iono_kernels.h`, its
argument list to `compute/kernels/specs.py`, the NumPy version to `compute/kernels/reference.py`
and a wrapper in `compute/ops.py` that calls `run_kernel`. The CUDA and Metal entry points are
generated from the spec. Add a test in `tests/test_kernels.py` that compares the device result
with the reference; it runs on every available device.

**Array code outside the kernels** takes the array module from the back end:

```python
from ionolander.compute import get_array_module, to_device, to_host

xp = get_array_module()  # cupy on CUDA, numpy otherwise (MLX is not a NumPy-compatible module)
ne = to_device(ne_host)
vtec = xp.trapezoid(ne, dx=dh, axis=-1)
vtec_host = to_host(vtec)  # before writing Zarr or answering a request
```

Rules:

- Do not `import cupy` or `mlx` in processing modules; use `compute.ops` or `get_array_module()`.
- Keep data on the device between steps and call `to_host` only at I/O boundaries.
- Mark tests that need a GPU with `@pytest.mark.gpu` (CUDA) or `@pytest.mark.metal`.
- Check every GPU result against the reference.

`IONOLANDER_DEVICE` selects the device:

| Value | Behaviour |
|---|---|
| `auto` (default) | CUDA if usable, else Metal if usable, else CPU |
| `cuda` | CUDA; fails if no NVIDIA GPU is usable |
| `metal` | Metal; fails if no Apple GPU is usable |
| `cpu` | Always the NumPy reference |

## Layout

```
backend/
├── pyproject.toml           package, extras (gpu, metal, madrigal, dev), ruff/pytest/mypy settings
├── Makefile
├── Dockerfile               CPU image for docker compose (Dockerfile.cuda for NVIDIA)
├── src/ionolander/
│   ├── cli.py               `ionolander` command and sub-command registry
│   ├── events.py            event catalogue
│   ├── ingest/              downloaders, raw archive, source adapters, unified dataset
│   ├── processing/          grid, harmonize, merge, volume, pipeline, store, validate
│   ├── compute/             device selection, kernel launcher (ops.py), kernels/
│   └── api/                 FastAPI app and data access
└── tests/                   unit and integration tests, fixtures/ (small sample files)
```
