"""High-level GPU operations used by the processing pipeline and the API.

Every function here takes and returns host NumPy arrays and runs one kernel from
``compute/kernels/iono_kernels.h`` on the active device (:func:`~ionolander.compute.active_device`):
CUDA through CuPy, Metal through MLX, or the NumPy reference on the CPU.

If a GPU kernel fails while the device was chosen automatically (``IONOLANDER_DEVICE=auto``), the
operation logs a warning once and uses the CPU reference for that kernel; with ``cuda`` or ``metal``
forced, the error is raised.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from functools import cache
from typing import Any, Protocol

import numpy as np

from ionolander.compute.backend import (
    Device,
    active_device,
    cuda_available,
    device_explicitly_requested,
    metal_available,
    requested_device,
)
from ionolander.compute.kernels import reference
from ionolander.compute.kernels.specs import SPECS, KernelSpec

log = logging.getLogger("ionolander.compute")

Array = np.ndarray[Any, Any]

#: Default log10(Ne / m^-3) range of the web volumes (proposal, S4): 8-bit error about 2.3 %.
LOG_RANGE = (8.0, 13.0)
EARTH_RADIUS_KM = 6371.0
#: Centred-dipole north geomagnetic pole (IGRF-13, epoch 2020; latitude, longitude in degrees).
DIPOLE_POLE = (80.65, -72.68)
#: GPS L1 carrier frequency in Hz (Eq. 2: 1 TECU is about 0.162 m of range delay).
GPS_L1_HZ = 1575.42e6


class _Backend(Protocol):
    name: str

    def launch(
        self,
        spec: KernelSpec,
        inputs: list[Array],
        out_shapes: list[tuple[int, ...]],
        n_threads: int,
    ) -> list[Array]: ...

    def synchronize(self) -> None: ...

    def describe(self) -> dict[str, Any]: ...


@cache
def _gpu_backend(device: Device) -> _Backend:
    if device is Device.CUDA:
        from ionolander.compute.kernels.cuda import CudaBackend

        return CudaBackend()
    from ionolander.compute.kernels.metal import MetalBackend

    return MetalBackend()


_BROKEN: set[tuple[str, str]] = set()


def run_kernel(
    name: str,
    inputs: list[Any],
    out_shapes: list[tuple[int, ...]],
    n_threads: int,
    device: Device | None = None,
    *,
    strict: bool | None = None,
) -> list[Array]:
    """Run kernel ``name`` on ``device`` (default: the active device) and return host arrays.

    A GPU failure falls back to the CPU reference unless ``strict`` is true; by default it is strict
    when ``IONOLANDER_DEVICE`` names the device explicitly.
    """
    spec = SPECS[name]
    device = device or active_device()
    if strict is None:
        strict = device_explicitly_requested()
    if device is not Device.CPU and (strict or (device.value, name) not in _BROKEN):
        try:
            outputs = _gpu_backend(device).launch(spec, inputs, out_shapes, n_threads)
            return [out.reshape(shape) for out, shape in zip(outputs, out_shapes, strict=True)]
        except Exception as exc:
            if strict:
                raise
            _BROKEN.add((device.value, name))
            log.warning(
                "%s kernel %s failed (%s); using the CPU reference", device.value, name, exc
            )
    host_outputs = reference.KERNELS[name](*inputs)
    return [
        np.asarray(out).astype(dtype, copy=False).reshape(shape)
        for out, shape, (_, dtype) in zip(host_outputs, out_shapes, spec.outputs, strict=True)
    ]


def _dims(*values: int) -> Array:
    return np.asarray(values, dtype=np.int32)


def _params(*values: float) -> Array:
    return np.asarray(values, dtype=np.float32)


def _f32(x: Any) -> Array:
    return np.ascontiguousarray(np.asarray(x, dtype=np.float32))


# -- volumes -------------------------------------------------------------------------------------------


def chapman_volume(nmf2: Any, hmf2: Any, scale_h: Any, alt: Any) -> Array:
    """Ne = NmF2 * Chapman shape (Eq. 4) for every column; returns shape ``(len(alt), *nmf2.shape)``."""
    nm = _f32(nmf2)
    shape = nm.shape
    C, K = nm.size, len(alt)
    (ne,) = run_kernel(
        "chapman_volume",
        [nm, _f32(hmf2), _f32(scale_h), _f32(alt), _dims(C, K)],
        [(K * C,)],
        K * C,
    )
    return ne.reshape(K, *shape)


@dataclass(frozen=True)
class ProfileVolume:
    ne: Array  # (K, *map_shape) electron density [m^-3] (float32) or quantised levels (uint8/uint16)
    nmf2: (
        Array | None
    )  # (*map_shape) peak density of the scaled profile [m^-3]; None when quantised


def profile_volume(
    vtec: Any,
    hmf2: Any,
    scale_h: Any,
    alt: Any,
    *,
    bits: int | None = None,
    log_range: tuple[float, float] = LOG_RANGE,
) -> ProfileVolume:
    """Eq. 6: scale the Chapman background (hmF2, H) of every column to the observed VTEC [TECU].

    With ``bits`` = 8 or 16 the kernel quantises log10(Ne) into ``log_range`` while writing (0 = no
    data); otherwise it returns float32 densities and the NmF2 map.
    """
    v = _f32(vtec)
    shape = v.shape
    C, K = v.size, len(alt)
    inputs = [v, _f32(hmf2), _f32(scale_h), _f32(alt)]
    if bits is None:
        ne, nmf2 = run_kernel("profile_columns_f32", [*inputs, _dims(C, K)], [(K * C,), (C,)], C)
        return ProfileVolume(ne.reshape(K, *shape), nmf2.reshape(shape))
    if bits not in (8, 16):
        raise ValueError(f"bits must be 8 or 16, got {bits}")
    (q,) = run_kernel(
        f"profile_columns_q{bits}",
        [*inputs, _params(*log_range), _dims(C, K)],
        [(K * C,)],
        C,
    )
    return ProfileVolume(q.reshape(K, *shape), None)


def column_derived(ne: Any, alt: Any) -> dict[str, Array]:
    """VTEC [TECU], hmF2 [km], NmF2 [m^-3] and foF2 [MHz] of every column of an Ne volume (K, ...)."""
    vol = _f32(ne)
    K = vol.shape[0]
    shape = vol.shape[1:]
    C = int(np.prod(shape)) if shape else 1
    outs = run_kernel("column_derived", [vol, _f32(alt), _dims(C, K)], [(C,)] * 4, C)
    return {
        name: out.reshape(shape)
        for name, out in zip(("vtec", "hmf2", "nmf2", "fof2"), outs, strict=True)
    }


def quantize_log(x: Any, bits: int = 8, log_range: tuple[float, float] = LOG_RANGE) -> Array:
    arr = _f32(x)
    (q,) = run_kernel(
        f"quantize_log_q{bits}",
        [arr, _params(*log_range), _dims(arr.size)],
        [(arr.size,)],
        arr.size,
    )
    return q.reshape(arr.shape)


def dequantize_log(q: Any, bits: int = 8, log_range: tuple[float, float] = LOG_RANGE) -> Array:
    arr = np.ascontiguousarray(np.asarray(q, dtype=np.uint8 if bits == 8 else np.uint16))
    (x,) = run_kernel(
        f"dequantize_log_q{bits}",
        [arr, _params(*log_range), _dims(arr.size)],
        [(arr.size,)],
        arr.size,
    )
    return x.reshape(arr.shape)


def max_quantization_error(bits: int, log_range: tuple[float, float] = LOG_RANGE) -> float:
    """Largest relative error of the log quantisation: half a level in log10 space."""
    levels = 255 if bits == 8 else 65535
    half_step = 0.5 * (log_range[1] - log_range[0]) / (levels - 1)
    return float(10.0**half_step - 1.0)


# -- horizontal resampling -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Resampled:
    value: Array
    sigma: Array
    flag: Array  # IONO_FLAG_* bit values (processing.flags)


def _uniform_axis(axis: Any, name: str) -> tuple[float, float]:
    axis = np.asarray(axis, dtype=np.float64)
    if axis.size < 2:
        raise ValueError(f"{name} needs at least two points")
    steps = np.diff(axis)
    if not np.allclose(steps, steps[0], rtol=1e-6, atol=1e-6) or steps[0] <= 0:
        raise ValueError(f"{name} must be uniform and ascending")
    return float(axis[0]), float(steps[0])


def _target_axis(axis: Array) -> tuple[float, float]:
    """Origin and step of a target axis (a single point gets a nominal step of 1)."""
    if axis.size == 1:
        return float(axis[0]), 1.0
    return float(axis[0]), float(axis[1] - axis[0])


def normalize_source_grid(
    values: Any, sigma: Any | None, lat: Any, lon: Any
) -> tuple[Array, Array | None, Array, Array]:
    """Put a (lat, lon) map into kernel order: both axes ascending, no duplicated seam column.

    IONEX maps run north to south and repeat the 180 degree meridian at both ends (73 columns for a
    5 degree grid); the kernels want ascending axes and treat a 360 degree longitude axis as periodic.
    """
    v = np.asarray(values)
    s = None if sigma is None else np.asarray(sigma)
    lat_a = np.asarray(lat, dtype=np.float64)
    lon_a = np.asarray(lon, dtype=np.float64)
    if lat_a.size > 1 and lat_a[1] < lat_a[0]:
        lat_a, v = lat_a[::-1], v[::-1]
        s = None if s is None else s[::-1]
    if lon_a.size > 1 and lon_a[1] < lon_a[0]:
        lon_a, v = lon_a[::-1], v[:, ::-1]
        s = None if s is None else s[:, ::-1]
    if lon_a.size > 2 and abs(lon_a[-1] - lon_a[0] - 360.0) < 1e-6:
        lon_a, v = lon_a[:-1], v[:, :-1]
        s = None if s is None else s[:, :-1]
    return v, s, lat_a, lon_a


def resample(
    values: Any,
    sigma: Any | None,
    src_lat: Any,
    src_lon: Any,
    dst_lat: Any,
    dst_lon: Any,
    *,
    method: str = "bilinear",
    min_weight: float = 0.5,
    pole_fill: bool = False,
) -> Resampled:
    """Resample a (lat, lon) map onto another grid (issue #30) on the active device.

    Source axes must be uniform; they may be descending and may repeat the seam meridian (IONEX
    layout, see :func:`normalize_source_grid`). A source longitude axis covering 360 degrees is
    periodic. ``method`` is ``bilinear`` or ``area-mean`` (area-weighted mean of the source cells
    whose centres fall inside each target cell, for coarsening; the target axes must be uniform).
    ``min_weight`` is the minimum share of valid interpolation weight (bilinear) or valid cell area
    (area-mean) for a value to be produced; cells below it stay NaN. ``pole_fill`` fills polar caps
    beyond the outermost source ring towards the ring mean (flagged ``POLE_FILLED``).
    """
    if method not in ("bilinear", "area-mean"):
        raise ValueError(f"unknown resampling method {method!r}")
    v_raw, s_raw, src_lat_a, src_lon_a = normalize_source_grid(values, sigma, src_lat, src_lon)
    v = _f32(v_raw)
    s = _f32(np.full(v.shape, np.nan) if s_raw is None else s_raw)
    lat0, dlat = _uniform_axis(src_lat_a, "source latitude")
    lon0, dlon = _uniform_axis(src_lon_a, "source longitude")
    periodic = abs(dlon * src_lon_a.size - 360.0) < 1e-3
    dst_lat, dst_lon = _f32(dst_lat), _f32(dst_lon)
    if method == "area-mean":
        _uniform_axis(dst_lat, "target latitude")
        _uniform_axis(dst_lon, "target longitude")
    t_lat0, t_dlat = _target_axis(dst_lat)
    t_lon0, t_dlon = _target_axis(dst_lon)
    n_dst = dst_lat.size * dst_lon.size
    out_v, out_s, flag = run_kernel(
        "resample_bilinear" if method == "bilinear" else "resample_area_mean",
        [
            v,
            s,
            dst_lat,
            dst_lon,
            _params(lat0, dlat, lon0, dlon, min_weight, t_lat0, t_dlat, t_lon0, t_dlon),
            _dims(
                v.shape[0], v.shape[1], dst_lat.size, dst_lon.size, int(periodic), int(pole_fill)
            ),
        ],
        [(dst_lat.size, dst_lon.size)] * 3,
        n_dst,
    )
    return Resampled(out_v, out_s, flag)


# -- merging -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Merged:
    value: Array  # V_f
    sigma: Array  # sigma_f
    count: Array  # number of contributing products per cell
    mask: Array  # bit p set when product p contributed (first eight products)


def merge_ivw(values: Any, sigma: Any, sigma_r: Any, bias: Any | None = None) -> Merged:
    """Eq. 5: inverse-variance weighted merge of products stacked along axis 0."""
    v = _f32(values)
    P = v.shape[0]
    shape = v.shape[1:]
    N = int(np.prod(shape))
    outs = run_kernel(
        "merge_ivw",
        [
            v,
            _f32(sigma),
            _f32(np.broadcast_to(np.asarray(sigma_r, np.float32), (P,))),
            _f32(
                np.zeros(P) if bias is None else np.broadcast_to(np.asarray(bias, np.float32), (P,))
            ),
            _dims(P, N),
        ],
        [shape] * 4,
        N,
    )
    return Merged(*outs)


# -- time interpolation --------------------------------------------------------------------------------


def time_interp(
    a: Any,
    b: Any,
    lon: Any,
    w: float,
    *,
    dt_a_hours: float = 0.0,
    dt_b_hours: float = 0.0,
    rotate: bool = True,
) -> Array:
    """Interpolate between maps ``a`` (weight ``1 - w``) and ``b`` (weight ``w``) on a global grid.

    ``dt_a_hours`` / ``dt_b_hours`` are the target time minus each map's epoch. With ``rotate`` each
    map is shifted in longitude by 15 degrees per hour of that difference before mixing (IONEX
    recommendation), so the Sun-fixed TEC pattern moves instead of fading between epochs.
    """
    A, B = _f32(a), _f32(b)
    lon0, dlon = _uniform_axis(lon, "longitude")
    shift_a = 15.0 * dt_a_hours if rotate else 0.0
    shift_b = 15.0 * dt_b_hours if rotate else 0.0
    (out,) = run_kernel(
        "time_interp",
        [A, B, _params(w, shift_a, shift_b, lon0, dlon), _dims(A.shape[0], A.shape[1])],
        [A.shape],
        A.size,
    )
    return out


# -- slant TEC -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Slant:
    stec: Array  # TECU along each ray through the model shell
    ipp_lat: Array  # ionospheric pierce point at h_ipp (degrees)
    ipp_lon: Array
    delay_l1_m: Array  # first-order range delay at GPS L1 (Eq. 2)


def range_delay_m(stec_tecu: Any, frequency_hz: float = GPS_L1_HZ) -> Array:
    """Eq. 2: first-order ionospheric range delay 40.3 * STEC / f^2 in metres."""
    return 40.3 * np.asarray(stec_tecu, np.float64) * 1.0e16 / frequency_hz**2


def slant_tec(
    az_deg: Any,
    el_deg: Any,
    *,
    station_lat: float,
    station_lon: float,
    nmf2: Any,
    hmf2: Any,
    scale_h: Any,
    lat: Any,
    lon: Any,
    station_h_km: float = 0.0,
    h_bottom_km: float = 80.0,
    h_top_km: float = 1000.0,
    step_km: float = 5.0,
    h_ipp_km: float = 450.0,
) -> Slant:
    """Integrate Ne along rays (azimuth, elevation in degrees) from a ground station (Eqs. 1-2)."""
    az, el = np.atleast_1d(_f32(az_deg)), np.atleast_1d(_f32(el_deg))
    az, el = np.broadcast_arrays(az, el)
    nm = _f32(nmf2)
    lat0, dlat = _uniform_axis(lat, "latitude")
    lon0, dlon = _uniform_axis(lon, "longitude")
    R = az.size
    stec, ipp_lat, ipp_lon = run_kernel(
        "slant_tec",
        [
            np.ascontiguousarray(az.ravel()),
            np.ascontiguousarray(el.ravel()),
            nm,
            _f32(hmf2),
            _f32(scale_h),
            _params(
                station_lat,
                station_lon,
                station_h_km,
                h_bottom_km,
                h_top_km,
                step_km,
                h_ipp_km,
                EARTH_RADIUS_KM,
                lat0,
                dlat,
                lon0,
                dlon,
            ),
            _dims(R, nm.shape[0], nm.shape[1]),
        ],
        [(R,)] * 3,
        R,
    )
    return Slant(
        stec.reshape(az.shape),
        ipp_lat.reshape(az.shape),
        ipp_lon.reshape(az.shape),
        range_delay_m(stec).reshape(az.shape),
    )


def mapping_function(el_deg: Any, h_shell_km: float = 450.0) -> Array:
    """Eq. 3 single-layer mapping: STEC = VTEC / cos(chi'), sin(chi') = R/(R+h) cos(E)."""
    sin_chi = EARTH_RADIUS_KM / (EARTH_RADIUS_KM + h_shell_km) * np.cos(np.deg2rad(el_deg))
    return np.asarray(1.0 / np.sqrt(1.0 - sin_chi**2))


# -- empirical maps ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EmpiricalMaps:
    vtec: Array
    hmf2: Array
    scale_h: Array


def empirical_maps(
    lat: Any,
    lon: Any,
    *,
    ut_hours: float,
    day_of_year: float,
    f107: float,
    kp: float,
    storm_age_hours: float = 0.0,
    pole: tuple[float, float] = DIPOLE_POLE,
) -> EmpiricalMaps:
    """Empirical VTEC/hmF2/H maps (kernel 9): synthetic demo data and the Eq. 6 background."""
    lat_a, lon_a = _f32(lat), _f32(lon)
    shape = (lat_a.size, lon_a.size)
    vtec, hmf2, scale_h = run_kernel(
        "empirical_maps",
        [
            lat_a,
            lon_a,
            _params(ut_hours, day_of_year, f107, kp, storm_age_hours, pole[0], pole[1]),
            _dims(*shape),
        ],
        [shape] * 3,
        shape[0] * shape[1],
    )
    return EmpiricalMaps(vtec, hmf2, scale_h)


# -- device report and micro-benchmark -----------------------------------------------------------------


def describe_device() -> dict[str, Any]:
    """What runs the kernels right now (for ``ionolander device`` and ``GET /api/compute``)."""
    device = active_device()
    info: dict[str, Any] = {
        "device": device.value,
        "requested": requested_device(),
        "cuda_available": cuda_available(),
        "metal_available": metal_available(),
        "kernels": sorted(SPECS),
        "fallbacks": sorted(f"{d}:{k}" for d, k in _BROKEN),
    }
    if device is Device.CPU:
        info.update(backend="cpu", name="NumPy reference", compiler="none")
    else:
        try:
            info.update(_gpu_backend(device).describe())
        except Exception as exc:  # pragma: no cover - driver problems
            info.update(backend=device.value, name="unknown", error=str(exc))
    return info


def _time_volume_kernel(maps: EmpiricalMaps, alt: Array, device: Device, repeats: int) -> float:
    """Mean wall time in ms of one 8-bit Eq. 6 volume (host arrays in, host arrays out)."""
    inputs = [
        maps.vtec,
        maps.hmf2,
        maps.scale_h,
        alt,
        _params(*LOG_RANGE),
        _dims(maps.vtec.size, alt.size),
    ]
    shapes: list[tuple[int, ...]] = [(alt.size * maps.vtec.size,)]
    run_kernel("profile_columns_q8", inputs, shapes, maps.vtec.size, device=device)  # warm-up
    start = time.perf_counter()
    for _ in range(repeats):
        run_kernel("profile_columns_q8", inputs, shapes, maps.vtec.size, device=device)
    return 1000.0 * (time.perf_counter() - start) / repeats


def benchmark(
    grid_steps: tuple[tuple[float, float], ...] = ((2.5, 5.0), (1.0, 1.0)), repeats: int = 5
) -> list[dict[str, Any]]:
    """Time the Eq. 6 volume kernel (8-bit output) per epoch on the CPU and on the active device.

    Times include the copies between host and device, as in the pipeline.
    """
    results = []
    alt = np.arange(80.0, 1000.0 + 1e-6, 10.0, dtype=np.float32)
    device = active_device()
    for dlat, dlon in grid_steps:
        lat = np.linspace(-90.0, 90.0, round(180 / dlat) + 1, dtype=np.float32)
        lon = (-180.0 + dlon * np.arange(round(360 / dlon))).astype(np.float32)
        maps = empirical_maps(lat, lon, ut_hours=12.0, day_of_year=131.0, f107=180.0, kp=3.0)
        row: dict[str, Any] = {
            "grid": f"{dlat:g}x{dlon:g}",
            "voxels": int(alt.size * lat.size * lon.size),
            "cpu_ms": round(_time_volume_kernel(maps, alt, Device.CPU, repeats), 2),
        }
        if device is not Device.CPU:
            gpu_ms = _time_volume_kernel(maps, alt, device, repeats)
            row[f"{device.value}_ms"] = round(gpu_ms, 2)
            row["speedup"] = round(row["cpu_ms"] / max(gpu_ms, 1e-6), 1)
        results.append(row)
    return results
