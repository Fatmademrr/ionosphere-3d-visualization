"""Kernel specifications: the one list the CUDA and Metal back ends generate their entry points from.

A spec names a kernel and lists its array arguments in order (inputs, then outputs) with their element
types. The body ``<name>_body(int gid, inputs..., outputs...)`` lives in ``iono_kernels.h``; each back
end only adds an entry point that computes the global thread index ``gid`` and calls the body:

- CUDA: ``extern "C" __global__ void iono_<name>(...)`` with ``gid = blockIdx.x * blockDim.x + threadIdx.x``
- Metal: an MLX ``metal_kernel`` source with ``gid = thread_position_in_grid.x``

Scalars are passed in small arrays (``dims`` int32, ``*p`` float32) so both entry styles stay identical.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from importlib import resources

F32 = "float32"
I32 = "int32"
U8 = "uint8"
U16 = "uint16"

Arg = tuple[str, str]  # (name, dtype)


@dataclass(frozen=True)
class KernelSpec:
    name: str
    inputs: tuple[Arg, ...]
    outputs: tuple[Arg, ...]

    @property
    def body(self) -> str:
        return f"{self.name}_body"

    @property
    def entry(self) -> str:
        return f"iono_{self.name}"

    @property
    def argument_names(self) -> list[str]:
        return [name for name, _ in self.inputs + self.outputs]


_RESAMPLE_IN: tuple[Arg, ...] = (
    ("src_v", F32),
    ("src_s", F32),
    ("dst_lat", F32),
    ("dst_lon", F32),
    ("gp", F32),
    ("dims", I32),
)
_RESAMPLE_OUT: tuple[Arg, ...] = (("out_v", F32), ("out_s", F32), ("out_flag", U8))
_PROFILE_IN: tuple[Arg, ...] = (("vtec", F32), ("hmf2", F32), ("scale_h", F32), ("alt", F32))

SPECS: dict[str, KernelSpec] = {
    spec.name: spec
    for spec in (
        KernelSpec(
            "chapman_volume",
            (("nmf2", F32), ("hmf2", F32), ("scale_h", F32), ("alt", F32), ("dims", I32)),
            (("ne", F32),),
        ),
        KernelSpec(
            "profile_columns_f32",
            (*_PROFILE_IN, ("dims", I32)),
            (("ne", F32), ("nmf2", F32)),
        ),
        KernelSpec("profile_columns_q8", (*_PROFILE_IN, ("qp", F32), ("dims", I32)), (("q", U8),)),
        KernelSpec(
            "profile_columns_q16", (*_PROFILE_IN, ("qp", F32), ("dims", I32)), (("q", U16),)
        ),
        KernelSpec(
            "column_derived",
            (("ne", F32), ("alt", F32), ("dims", I32)),
            (("vtec", F32), ("hmf2", F32), ("nmf2", F32), ("fof2", F32)),
        ),
        KernelSpec("quantize_log_q8", (("x", F32), ("qp", F32), ("dims", I32)), (("q", U8),)),
        KernelSpec("quantize_log_q16", (("x", F32), ("qp", F32), ("dims", I32)), (("q", U16),)),
        KernelSpec("dequantize_log_q8", (("q", U8), ("qp", F32), ("dims", I32)), (("x", F32),)),
        KernelSpec("dequantize_log_q16", (("q", U16), ("qp", F32), ("dims", I32)), (("x", F32),)),
        KernelSpec("resample_bilinear", _RESAMPLE_IN, _RESAMPLE_OUT),
        KernelSpec("resample_area_mean", _RESAMPLE_IN, _RESAMPLE_OUT),
        KernelSpec(
            "merge_ivw",
            (("values", F32), ("sigma", F32), ("sigma_r", F32), ("bias", F32), ("dims", I32)),
            (("vf", F32), ("sf", F32), ("count", U8), ("mask", U8)),
        ),
        KernelSpec(
            "time_interp", (("a", F32), ("b", F32), ("tp", F32), ("dims", I32)), (("out", F32),)
        ),
        KernelSpec(
            "slant_tec",
            (
                ("az", F32),
                ("el", F32),
                ("nmf2", F32),
                ("hmf2", F32),
                ("scale_h", F32),
                ("sp", F32),
                ("dims", I32),
            ),
            (("stec", F32), ("ipp_lat", F32), ("ipp_lon", F32)),
        ),
        KernelSpec(
            "empirical_maps",
            (("lat", F32), ("lon", F32), ("sp", F32), ("dims", I32)),
            (("vtec", F32), ("hmf2", F32), ("scale_h", F32)),
        ),
    )
}


@cache
def kernel_source() -> tuple[str, str]:
    """Return the text of ``iono_common.h`` and ``iono_kernels.h`` (shipped inside the package)."""
    package = resources.files("ionolander.compute.kernels")
    common = (package / "iono_common.h").read_text(encoding="utf-8")
    kernels = (package / "iono_kernels.h").read_text(encoding="utf-8")
    return common, kernels
