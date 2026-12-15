# IONOLANDER back end

One Python package (`ionolander`) for the data adapters, the processing pipeline and the REST API.

Numerical processing (regridding, profile scaling, VTEC integration, quantization) runs on an NVIDIA GPU with CUDA through [CuPy](https://cupy.dev). On machines without one (for example a Mac) the same code runs on the CPU with NumPy, so everyone on the team can develop and run the tests.

## Requirements

| | CPU only (any OS) | CUDA (GPU) |
|---|---|---|
| Python | 3.12 or newer | 3.12 or newer |
| Hardware | – | NVIDIA GPU |
| Driver / toolkit | – | NVIDIA driver for CUDA 12.x (Linux or Windows; macOS has no CUDA support) |

## Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip

pip install -e "backend[dev]"      # CPU
pip install -e "backend[dev,gpu]"  # CPU + CUDA, on an NVIDIA machine

pre-commit install                 # run lint/format checks on every commit
```

Check the setup:

```bash
pytest backend
python -c "from ionolander.compute import active_device; print(active_device())"
```

The second command prints `cuda` when the GPU is used and `cpu` otherwise. Check the driver with `nvidia-smi`; if CuPy cannot find CUDA, see the [CuPy installation guide](https://docs.cupy.dev/en/stable/install.html).

## Common commands

Run from `backend/`:

| Command | What it does |
|---|---|
| `make install` / `make install-gpu` | Editable install with dev tools (and CuPy) |
| `make lint` | `ruff check` and `ruff format --check` |
| `make format` | Apply ruff fixes and formatting |
| `make test` | Tests on the CPU; GPU tests are skipped |
| `make test-gpu` | Only the tests marked `gpu`, forced onto CUDA |
| `make cov` | Tests with a coverage report |
| `make typecheck` | mypy (optional) |

## Writing GPU-aware code

Write processing code once against the NumPy API and take the array module from the back end:

```python
from ionolander.compute import get_array_module, to_device, to_host

xp = get_array_module()  # cupy on CUDA, numpy otherwise
ne = to_device(ne_host)  # host -> GPU (no copy on the CPU)
vtec = xp.trapezoid(ne, dx=dh, axis=-1)
vtec_host = to_host(vtec)  # GPU -> NumPy, e.g. before writing Zarr
```

Rules:

- Do not `import cupy` in processing modules; use `get_array_module()`.
- Keep data on the device between steps and call `to_host` only at I/O boundaries (files, API responses).
- Mark tests that need a GPU with `@pytest.mark.gpu` and skip them when `cuda_available()` is false.
- Check every GPU result against the CPU result (see `tests/test_smoke.py`).

Select the device with `IONOLANDER_DEVICE`:

| Value | Behaviour |
|---|---|
| `auto` (default) | CUDA if available, otherwise CPU |
| `cuda` | CUDA; fails if no GPU is usable |
| `cpu` | Always NumPy |

## Layout

```
backend/
├── pyproject.toml          package, dependencies, ruff/pytest/mypy settings
├── Makefile
├── src/ionolander/
│   └── compute/backend.py  CPU/CUDA selection
└── tests/
```
