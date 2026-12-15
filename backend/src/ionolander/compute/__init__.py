"""Array compute back end: CUDA (CuPy) on NVIDIA GPUs, NumPy on the CPU otherwise."""

from ionolander.compute.backend import (
    Device,
    active_device,
    cuda_available,
    get_array_module,
    to_device,
    to_host,
)

__all__ = [
    "Device",
    "active_device",
    "cuda_available",
    "get_array_module",
    "to_device",
    "to_host",
]
