"""Select the device that runs the GPU kernels and the array library used by processing code.

IONOLANDER's numerical hot paths are custom GPU kernels written once in portable C
(``compute/kernels/*.h``) and compiled for two GPU families:

- **CUDA** (NVIDIA GPUs, Linux/Windows): compiled at run time with NVRTC through CuPy (``[gpu]`` extra);
- **Metal** (Apple-silicon Macs): compiled at run time through MLX (``[metal]`` extra);
- **CPU**: the NumPy reference implementation in ``compute/kernels/reference.py``, which is also the
  ground truth every GPU result is tested against.

Array-API code outside the kernels receives ``xp`` from :func:`get_array_module`: CuPy on CUDA, NumPy
otherwise (MLX is not a NumPy-compatible array module, so on a Mac only the kernels run on the GPU).

The device can be forced with the ``IONOLANDER_DEVICE`` environment variable:

- ``auto`` (default): CUDA if usable, else Metal if usable, else CPU
- ``cuda``: CUDA, raise :class:`RuntimeError` if it is not usable
- ``metal``: Metal, raise :class:`RuntimeError` if it is not usable
- ``cpu``: always NumPy
"""

from __future__ import annotations

import os
from enum import StrEnum
from functools import cache
from types import ModuleType
from typing import Any

import numpy as np

ENV_VAR = "IONOLANDER_DEVICE"


class Device(StrEnum):
    CPU = "cpu"
    CUDA = "cuda"
    METAL = "metal"


@cache
def cuda_available() -> bool:
    """Return True if CuPy is installed and at least one CUDA device is usable."""
    try:
        import cupy
    except ImportError:
        return False
    try:
        return int(cupy.cuda.runtime.getDeviceCount()) > 0
    except Exception:  # no driver, no device, or runtime library missing
        return False


@cache
def metal_available() -> bool:
    """Return True if MLX is installed and reports a usable Metal GPU (Apple silicon)."""
    try:
        import mlx.core as mx
    except ImportError:
        return False
    try:
        return bool(mx.metal.is_available())
    except Exception:  # pragma: no cover - MLX present but the Metal runtime is broken
        return False


def requested_device() -> str:
    """The raw ``IONOLANDER_DEVICE`` value, normalised (``auto`` when unset)."""
    return os.environ.get(ENV_VAR, "auto").strip().lower() or "auto"


def active_device() -> Device:
    """Return the device selected by ``IONOLANDER_DEVICE`` and the hardware."""
    requested = requested_device()
    if requested == Device.CPU:
        return Device.CPU
    if requested == Device.CUDA:
        if not cuda_available():
            raise RuntimeError(
                f"{ENV_VAR}=cuda but no CUDA device is usable; "
                "install the [gpu] extra on a machine with an NVIDIA GPU"
            )
        return Device.CUDA
    if requested == Device.METAL:
        if not metal_available():
            raise RuntimeError(
                f"{ENV_VAR}=metal but no Metal GPU is usable; "
                "install the [metal] extra on an Apple-silicon Mac"
            )
        return Device.METAL
    if requested == "auto":
        if cuda_available():
            return Device.CUDA
        if metal_available():
            return Device.METAL
        return Device.CPU
    raise ValueError(f"{ENV_VAR} must be 'auto', 'cpu', 'cuda' or 'metal', got {requested!r}")


def device_explicitly_requested() -> bool:
    """True when the user forced a GPU; kernel failures then raise instead of falling back to CPU."""
    return requested_device() in (Device.CUDA, Device.METAL)


def get_array_module() -> ModuleType:
    """Return ``cupy`` when running on CUDA, otherwise ``numpy``."""
    if active_device() is Device.CUDA:
        import cupy

        return cupy  # type: ignore[no-any-return]
    return np


def to_device(array: Any) -> Any:
    """Copy an array to the active array module's device (no copy if it is already there)."""
    return get_array_module().asarray(array)


def to_host(array: Any) -> np.ndarray[Any, Any]:
    """Return a NumPy array on the host, copying from the GPU if needed."""
    if hasattr(array, "get"):  # cupy.ndarray
        return np.asarray(array.get())
    return np.asarray(array)
