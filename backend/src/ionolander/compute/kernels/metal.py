"""Metal back end: compile the shared kernel source through MLX and launch it on an Apple GPU.

Each spec becomes one ``mlx.core.fast.metal_kernel`` whose header is the Metal prelude plus the shared
helpers and bodies; the kernel source only computes ``gid`` and calls the body. Kernels are built on
first use and cached for the process (MLX also caches the compiled Metal library).

MLX passes inputs with fewer than 8 elements in Metal's ``constant`` address space and larger ones in
``device`` memory. The shared bodies take ``device`` pointers, so every input is padded to at least
:data:`MIN_INPUT_ELEMENTS` elements; the kernels read sizes from ``dims`` and never touch the padding.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ionolander.compute.kernels.specs import F32, I32, SPECS, U8, U16, KernelSpec, kernel_source

MIN_INPUT_ELEMENTS = 16
THREADS_PER_GROUP = 256

METAL_PRELUDE = r"""
/* ---- Metal prelude (MLX metal_kernel) for iono_common.h and iono_kernels.h ---- */
#define IONO_FN inline
#define IONO_IN(T) const device T*
#define IONO_OUT(T) device T*
typedef uint8_t iono_u8;
typedef uint16_t iono_u16;
inline float iono_nan() { return as_type<float>(0x7fc00000u); }
inline bool iono_isnan(float x) { return (as_type<uint>(x) & 0x7fffffffu) > 0x7f800000u; }
inline float expf(float x) { return metal::exp(x); }
inline float logf(float x) { return metal::log(x); }
inline float log10f(float x) { return metal::log10(x); }
inline float exp10f(float x) { return metal::exp10(x); }
inline float sqrtf(float x) { return metal::sqrt(x); }
inline float powf(float x, float y) { return metal::pow(x, y); }
inline float floorf(float x) { return metal::floor(x); }
inline float ceilf(float x) { return metal::ceil(x); }
inline float fabsf(float x) { return metal::fabs(x); }
inline float fminf(float a, float b) { return metal::fmin(a, b); }
inline float fmaxf(float a, float b) { return metal::fmax(a, b); }
inline float sinf(float x) { return metal::sin(x); }
inline float cosf(float x) { return metal::cos(x); }
inline float asinf(float x) { return metal::asin(x); }
inline float acosf(float x) { return metal::acos(x); }
inline float atan2f(float y, float x) { return metal::atan2(y, x); }
inline float fmodf(float x, float y) { return metal::fmod(x, y); }
"""


def header_source() -> str:
    common, kernels = kernel_source()
    return "\n".join([METAL_PRELUDE, common, kernels])


def kernel_body_call(spec: KernelSpec) -> str:
    return (
        "const int gid = (int)thread_position_in_grid.x;\n"
        f"{spec.body}(gid, {', '.join(spec.argument_names)});\n"
    )


class MetalBackend:
    """Launches kernels on the default Metal device; inputs and outputs are host NumPy arrays."""

    name = "metal"

    def __init__(self) -> None:
        import mlx.core as mx

        self._mx = mx
        self._kernels: dict[str, Any] = {}
        self._dtypes = {F32: mx.float32, I32: mx.int32, U8: mx.uint8, U16: mx.uint16}

    def _kernel(self, spec: KernelSpec) -> Any:
        if spec.name not in self._kernels:
            self._kernels[spec.name] = self._mx.fast.metal_kernel(
                name=spec.entry,
                input_names=[name for name, _ in spec.inputs],
                output_names=[name for name, _ in spec.outputs],
                source=kernel_body_call(spec),
                header=header_source(),
                ensure_row_contiguous=True,
            )
        return self._kernels[spec.name]

    def launch(
        self,
        spec: KernelSpec,
        inputs: list[np.ndarray],
        out_shapes: list[tuple[int, ...]],
        n_threads: int,
    ) -> list[np.ndarray]:
        if n_threads <= 0:
            return [
                np.empty(shape, dtype=dtype)
                for shape, (_, dtype) in zip(out_shapes, spec.outputs, strict=True)
            ]
        mx = self._mx
        arrays = []
        for array, (_, dtype) in zip(inputs, spec.inputs, strict=True):
            flat = np.ascontiguousarray(np.asarray(array, dtype=dtype).ravel())
            if flat.size < MIN_INPUT_ELEMENTS:
                flat = np.concatenate([flat, np.zeros(MIN_INPUT_ELEMENTS - flat.size, dtype=dtype)])
            arrays.append(mx.array(flat))
        outputs = self._kernel(spec)(
            inputs=arrays,
            grid=(n_threads, 1, 1),
            threadgroup=(min(THREADS_PER_GROUP, n_threads), 1, 1),
            output_shapes=[tuple(int(s) for s in shape) for shape in out_shapes],
            output_dtypes=[self._dtypes[dtype] for _, dtype in spec.outputs],
        )
        return [np.array(out) for out in outputs]

    def synchronize(self) -> None:
        self._mx.synchronize()

    def describe(self) -> dict[str, Any]:
        info: dict[str, Any] = {}
        try:
            getter = getattr(self._mx, "device_info", None) or self._mx.metal.device_info
            info = dict(getter())
        except Exception:  # pragma: no cover - older MLX
            info = {}
        memory = info.get("memory_size")
        return {
            "backend": "metal",
            "name": str(info.get("device_name", "Apple GPU")),
            "architecture": str(info.get("architecture", "")),
            "memory_total_mb": round(int(memory) / 2**20) if memory else None,
            "mlx": getattr(self._mx, "__version__", "unknown"),
            "compiler": "Metal (MLX metal_kernel)",
        }


__all__ = ["SPECS", "MetalBackend", "header_source"]
