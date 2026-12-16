# ADR-0003: GPU compute layer

- Status: **Proposed** (written with the implementation on 2026-12-16; to be reviewed by the team)
- Date: 2026-12-16
- Deciders: IONOLANDER team

## Context
The proposal asks for GPU-accelerated processing; the team planned CUDA. The hot paths are regular,
per-cell or per-column computations: resampling every product onto the common grid, the inverse-variance merge
(Eq. 5), the Chapman volume (Eq. 6, 93 altitudes per column), column integrals for validation, 8-bit log
quantization, and line-of-sight (slant TEC) integrals for API queries. On the 1x1 grid one volume epoch is about
6 million voxels, and a storm event has 192 epochs.

The team's development machines differ: CUDA needs an NVIDIA GPU, but at least one machine is an Apple-silicon Mac
(M2), where CUDA and CuPy cannot run. CI runners have no GPU at all. The results must be identical (to float32
tolerance) on every machine, or the validation numbers mean nothing.

## Decision
- Write each kernel **once in portable C** (`backend/src/ionolander/compute/kernels/iono_common.h`,
  `iono_kernels.h`) as a function of the global thread index, and generate the entry points from one spec list
  (`specs.py`).
- Compile it at run time for **CUDA through CuPy (NVRTC)** on NVIDIA GPUs and for **Metal through MLX** on
  Apple-silicon Macs.
- Keep a **NumPy reference implementation** of every kernel (`reference.py`). It is the CPU fallback and the
  ground truth: tests compare each GPU result with it.
- Select the device with `IONOLANDER_DEVICE=auto|cuda|metal|cpu` (`auto`: CUDA, else Metal, else CPU). An
  explicitly requested device that is not usable is an error, not a silent fallback.
- Record the device that produced each dataset in the product store and the catalogue.

## Alternatives considered
- **CUDA only (CuPy or Numba).** What the team first planned. Rejected because it cannot run on the M2 machine or
  in CI, so part of the team could not run the pipeline.
- **Array-library code only (CuPy as a NumPy drop-in, or JAX).** Less code, but the Chapman volume and slant
  integrals are loops per column or ray that map poorly onto array operations without large temporaries, and it
  still leaves Metal unsupported (JAX's Metal plugin is experimental).
- **OpenCL.** Runs on both vendors, but deprecated on macOS and with weaker Python tooling.
- **WebGPU / compute in the browser.** Moves work to the client; useful later for interactive slicing, but the
  pipeline must run once per event on the server side.

## Consequences
- Positive: the same kernel source runs on NVIDIA and Apple GPUs and on the CPU; the reference makes every kernel
  testable in CI without a GPU. Measured on the M2 (`ionolander device --bench`, Eq. 6 volume kernel): 0.47 ms on
  Metal vs 11.8 ms for the reference on the 2.5x5 grid (about 25x), 2.2 ms vs 148 ms on the 1x1 grid (about 47-67x
  across runs).
- Negative: the kernels are hand-written C with explicit indexing; three implementations of each must be kept in
  step (the spec list and the shared tests enforce this). On a Mac only the kernels run on the GPU; glue code stays
  in NumPy because MLX is not a NumPy-compatible array module.
- Open: **the CUDA path has not been run on an NVIDIA GPU yet.** The CUDA sources are syntax-checked with
  `clang -x cuda --cuda-device-only -fsyntax-only` and the CuPy launcher is covered by tests that are skipped
  without CuPy. Before relying on it, run `make test-gpu` (or `pytest -m gpu`) and `ionolander device --bench` on a
  machine with an NVIDIA GPU and record the numbers here.

## Reversal conditions and review
Revisit if the CUDA run shows differences from the reference beyond float32 tolerance, if a kernel becomes too
complex to keep in portable C, or if the team drops Mac development (then CUDA-only code with CuPy array
operations would be simpler). Review at the Term 1 review R1, after the CUDA run.
