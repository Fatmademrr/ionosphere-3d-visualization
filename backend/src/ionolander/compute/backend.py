"""Select the array library used by processing code.

Processing code is written once against the NumPy API and receives the array
module ``xp`` from :func:`get_array_module`. On a machine with an NVIDIA GPU and
the ``[gpu]`` extra installed, ``xp`` is CuPy and the work runs as CUDA kernels;
otherwise ``xp`` is NumPy and the same code runs on the CPU.

The choice can be forced with the ``IONOLANDER_DEVICE`` environment variable:

- ``auto`` (default): CUDA if available, else CPU
- ``cuda``: CUDA, raise :class:`RuntimeError` if it is not available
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


def active_device() -> Device:
    """Return the device selected by ``IONOLANDER_DEVICE`` and the hardware."""
    requested = os.environ.get(ENV_VAR, "auto").strip().lower()
    if requested == Device.CPU:
        return Device.CPU
    if requested == Device.CUDA:
        if not cuda_available():
            raise RuntimeError(
                f"{ENV_VAR}=cuda but no CUDA device is usable; "
                "install the [gpu] extra on a machine with an NVIDIA GPU"
            )
        return Device.CUDA
    if requested == "auto":
        return Device.CUDA if cuda_available() else Device.CPU
    raise ValueError(f"{ENV_VAR} must be 'auto', 'cpu' or 'cuda', got {requested!r}")


def get_array_module() -> ModuleType:
    """Return ``cupy`` when running on CUDA, otherwise ``numpy``."""
    if active_device() is Device.CUDA:
        import cupy

        return cupy  # type: ignore[no-any-return]
    return np


def to_device(array: Any) -> Any:
    """Copy an array to the active device (no copy if it is already there)."""
    return get_array_module().asarray(array)


def to_host(array: Any) -> np.ndarray[Any, Any]:
    """Return a NumPy array on the host, copying from the GPU if needed."""
    if hasattr(array, "get"):  # cupy.ndarray
        return np.asarray(array.get())
    return np.asarray(array)
