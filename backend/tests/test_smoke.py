"""Smoke tests: the package imports and the CPU/CUDA back end works."""

from __future__ import annotations

from importlib.metadata import entry_points

import numpy as np
import pytest

import ionolander
from ionolander.compute import (
    Device,
    active_device,
    cuda_available,
    get_array_module,
    to_device,
    to_host,
)


def test_package_imports() -> None:
    assert ionolander.__version__


def test_core_dependencies_import() -> None:
    import fastapi  # noqa: F401
    import httpx  # noqa: F401
    import netCDF4  # noqa: F401
    import scipy  # noqa: F401
    import uvicorn  # noqa: F401
    import xarray  # noqa: F401
    import zarr  # noqa: F401


def test_console_script_registered() -> None:
    (script,) = entry_points(group="console_scripts", name="ionolander")
    assert script.value == "ionolander.cli:main"


def test_cpu_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONOLANDER_DEVICE", "cpu")
    assert active_device() is Device.CPU
    assert get_array_module() is np


def test_invalid_device_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IONOLANDER_DEVICE", "tpu")
    with pytest.raises(ValueError, match="IONOLANDER_DEVICE"):
        active_device()


def test_forced_cuda_without_gpu_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    if cuda_available():
        pytest.skip("a CUDA device is present")
    monkeypatch.setenv("IONOLANDER_DEVICE", "cuda")
    with pytest.raises(RuntimeError, match="CUDA"):
        active_device()


def test_round_trip_on_active_device() -> None:
    host = np.linspace(0.0, 1.0, 16, dtype=np.float32)
    xp = get_array_module()
    result = to_host(xp.sqrt(to_device(host)))
    np.testing.assert_allclose(result, np.sqrt(host), rtol=1e-6)


@pytest.mark.gpu
def test_cuda_matches_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    if not cuda_available():
        pytest.skip("no CUDA device (install the [gpu] extra on an NVIDIA machine)")
    monkeypatch.setenv("IONOLANDER_DEVICE", "cuda")
    import cupy

    assert get_array_module() is cupy
    rng = np.random.default_rng(0)
    host = rng.random((32, 64, 93), dtype=np.float32)  # lat x lon x altitude
    gpu_sum = to_host(to_device(host).sum(axis=-1))
    np.testing.assert_allclose(gpu_sum, host.sum(axis=-1), rtol=1e-5)
