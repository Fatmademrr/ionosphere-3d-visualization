"""GPU compute layer: device selection and the kernels of the processing pipeline.

The kernels in ``compute/kernels`` run on NVIDIA GPUs through CUDA (CuPy), on Apple silicon GPUs
through Metal (MLX), or on the CPU through the NumPy reference. ``IONOLANDER_DEVICE`` selects the
device (``auto``, ``cuda``, ``metal`` or ``cpu``); :mod:`ionolander.compute.ops` holds the operations.
"""

from ionolander.compute.backend import (
    Device,
    active_device,
    cuda_available,
    get_array_module,
    metal_available,
    to_device,
    to_host,
)

__all__ = [
    "Device",
    "active_device",
    "cuda_available",
    "get_array_module",
    "metal_available",
    "to_device",
    "to_host",
]
