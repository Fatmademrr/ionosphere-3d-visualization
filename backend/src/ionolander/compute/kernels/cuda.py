"""CUDA back end: compile the shared kernel source with NVRTC (through CuPy) and launch it.

The whole kernel library is one CUDA module, compiled on first use and cached for the process. Every
spec in :data:`~ionolander.compute.kernels.specs.SPECS` becomes an ``extern "C" __global__`` entry point
that computes the global thread index and calls the shared body.

:func:`module_source` needs neither CuPy nor a GPU, so the tests can syntax-check the generated CUDA
source on any machine that has clang (see ``tests/test_kernels.py``).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ionolander.compute.kernels.specs import F32, I32, SPECS, U8, U16, KernelSpec, kernel_source

THREADS_PER_BLOCK = 256

CUDA_PRELUDE = r"""
/* ---- CUDA prelude (NVRTC) for iono_common.h and iono_kernels.h ---- */
#define IONO_FN __device__ __forceinline__
#define IONO_IN(T) const T* __restrict__
#define IONO_OUT(T) T* __restrict__
typedef unsigned char iono_u8;
typedef unsigned short iono_u16;
IONO_FN float iono_nan() { return __int_as_float(0x7fc00000); }
IONO_FN bool iono_isnan(float x) { return (__float_as_uint(x) & 0x7fffffffu) > 0x7f800000u; }
"""

CTYPES = {F32: "float", I32: "int", U8: "iono_u8", U16: "iono_u16"}


def entry_point(spec: KernelSpec) -> str:
    """The ``extern "C" __global__`` wrapper of one kernel body."""
    params = [f"const {CTYPES[dtype]}* __restrict__ {name}" for name, dtype in spec.inputs]
    params += [f"{CTYPES[dtype]}* __restrict__ {name}" for name, dtype in spec.outputs]
    args = ", ".join(spec.argument_names)
    return (
        f'extern "C" __global__ void {spec.entry}({", ".join(params)}) {{\n'
        "    const int gid = (int)(blockIdx.x * blockDim.x + threadIdx.x);\n"
        f"    {spec.body}(gid, {args});\n"
        "}\n"
    )


def module_source() -> str:
    """Complete CUDA C++ source of the kernel module: prelude, shared helpers, bodies, entry points."""
    common, kernels = kernel_source()
    entries = "\n".join(entry_point(spec) for spec in SPECS.values())
    return "\n".join([CUDA_PRELUDE, common, kernels, "/* ---- entry points ---- */", entries])


class CudaBackend:
    """Launches kernels on the current CUDA device; inputs and outputs are host NumPy arrays."""

    name = "cuda"

    def __init__(self) -> None:
        import cupy

        self._cp = cupy
        self._module: Any = None
        self._functions: dict[str, Any] = {}

    def _function(self, spec: KernelSpec) -> Any:
        if spec.name not in self._functions:
            if self._module is None:
                self._module = self._cp.RawModule(code=module_source(), options=("--std=c++14",))
            self._functions[spec.name] = self._module.get_function(spec.entry)
        return self._functions[spec.name]

    def launch(
        self,
        spec: KernelSpec,
        inputs: list[np.ndarray],
        out_shapes: list[tuple[int, ...]],
        n_threads: int,
    ) -> list[np.ndarray]:
        cp = self._cp
        device_inputs = [
            cp.asarray(np.ascontiguousarray(np.asarray(array, dtype=dtype).ravel()))
            for array, (_, dtype) in zip(inputs, spec.inputs, strict=True)
        ]
        outputs = [
            cp.empty(shape, dtype=dtype)
            for shape, (_, dtype) in zip(out_shapes, spec.outputs, strict=True)
        ]
        if n_threads > 0:
            blocks = (n_threads + THREADS_PER_BLOCK - 1) // THREADS_PER_BLOCK
            self._function(spec)((blocks,), (THREADS_PER_BLOCK,), (*device_inputs, *outputs))
        return [cp.asnumpy(out) for out in outputs]

    def synchronize(self) -> None:
        self._cp.cuda.Device().synchronize()

    def describe(self) -> dict[str, Any]:
        runtime = self._cp.cuda.runtime
        props = runtime.getDeviceProperties(self._cp.cuda.Device().id)
        name = props.get("name", b"")
        free, total = runtime.memGetInfo()
        return {
            "backend": "cuda",
            "name": name.decode() if isinstance(name, bytes) else str(name),
            "compute_capability": f"{props.get('major')}.{props.get('minor')}",
            "memory_total_mb": round(total / 2**20),
            "memory_free_mb": round(free / 2**20),
            "cuda_runtime": runtime.runtimeGetVersion(),
            "compiler": "NVRTC (CuPy RawModule)",
        }
