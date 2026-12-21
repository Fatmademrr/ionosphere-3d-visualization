"""NumPy reference implementation of every GPU kernel (the CPU back end and the tests' ground truth).

Each function takes the same packed inputs as the kernel of the same name in ``iono_kernels.h`` (flat
arrays plus ``dims``/parameter arrays) and returns a tuple of flat outputs in spec order. The arithmetic
is done in float64 and cast to the kernel's output type, so GPU (float32) and CPU results agree to
float32 rounding. Rules that decide *whether* a value exists (NaN handling, coverage, pole treatment,
quantisation rounding) mirror the kernels exactly.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

Array = np.ndarray[Any, Any]

KM_TO_TECU = 1.0e-13
FLAG_NONE, FLAG_FULL, FLAG_PARTIAL, FLAG_POLE_FILLED = 0, 1, 2, 4
EPS = 1.0e-4


def _f(x: Any) -> Array:
    return np.asarray(x, dtype=np.float64).ravel()


def chapman_shape(h: Any, hm: Any, scale_h: Any) -> Array:
    """Eq. 4 shape (1 at the peak), with the same clamping of z as the kernels."""
    z = np.clip((np.asarray(h, np.float64) - hm) / scale_h, -40.0, 80.0)
    return np.asarray(np.exp(0.5 * (1.0 - z - np.exp(-z))))


# -- 1. Chapman volume -------------------------------------------------------------------------------


def chapman_volume(nmf2: Any, hmf2: Any, scale_h: Any, alt: Any, dims: Any) -> tuple[Array]:
    C, K = int(dims[0]), int(dims[1])
    nm, hm, H = _f(nmf2)[:C], _f(hmf2)[:C], _f(scale_h)[:C]
    bad = np.isnan(nm) | np.isnan(hm) | np.isnan(H) | ~(H > 0)
    H_safe = np.where(bad, 1.0, H)
    hm_safe = np.where(bad, 0.0, hm)
    ne = np.nan_to_num(nm)[None, :] * chapman_shape(
        _f(alt)[:K, None], hm_safe[None, :], H_safe[None, :]
    )
    ne[:, bad] = np.nan
    return (ne.astype(np.float32).ravel(),)


# -- 2. Eq. 6 profiles ---------------------------------------------------------------------------------


def column_nmf2(vtec: Array, hm: Array, H: Array, alt: Array) -> tuple[Array, Array]:
    """Peak density per column (Eq. 6) and the unit-peak shape (K, C) used for it."""
    bad = np.isnan(vtec) | np.isnan(hm) | np.isnan(H) | ~(H > 0) | (alt.size < 2)
    H_safe = np.where(bad, 1.0, H)
    hm_safe = np.where(bad, 0.0, hm)
    shape = chapman_shape(alt[:, None], hm_safe[None, :], H_safe[None, :])
    integral = np.trapezoid(shape, alt, axis=0) if alt.size > 1 else np.zeros(vtec.shape)
    with np.errstate(divide="ignore", invalid="ignore"):
        nm = np.maximum(np.nan_to_num(vtec), 0.0) / (integral * KM_TO_TECU)
    nm[bad | ~(integral > 0)] = np.nan
    return nm, shape


def profile_columns_f32(
    vtec: Any, hmf2: Any, scale_h: Any, alt: Any, dims: Any
) -> tuple[Array, Array]:
    C, K = int(dims[0]), int(dims[1])
    nm, shape = column_nmf2(_f(vtec)[:C], _f(hmf2)[:C], _f(scale_h)[:C], _f(alt)[:K])
    ne = nm[None, :] * shape
    return ne.astype(np.float32).ravel(), nm.astype(np.float32)


def _profile_q(
    vtec: Any, hmf2: Any, scale_h: Any, alt: Any, qp: Any, dims: Any, levels: int
) -> Array:
    (ne, _) = profile_columns_f32(vtec, hmf2, scale_h, alt, dims)
    # quantise the float32 values, exactly as the kernel does
    return quantize_values(ne.astype(np.float64), float(qp[0]), float(qp[1]), levels)


def profile_columns_q8(
    vtec: Any, hmf2: Any, scale_h: Any, alt: Any, qp: Any, dims: Any
) -> tuple[Array]:
    return (_profile_q(vtec, hmf2, scale_h, alt, qp, dims, 255).astype(np.uint8),)


def profile_columns_q16(
    vtec: Any, hmf2: Any, scale_h: Any, alt: Any, qp: Any, dims: Any
) -> tuple[Array]:
    return (_profile_q(vtec, hmf2, scale_h, alt, qp, dims, 65535).astype(np.uint16),)


# -- 3. Derived column quantities ----------------------------------------------------------------------


def column_derived(ne: Any, alt: Any, dims: Any) -> tuple[Array, Array, Array, Array]:
    C, K = int(dims[0]), int(dims[1])
    vol = np.asarray(ne, np.float64).ravel()[: K * C].reshape(K, C)
    h = _f(alt)[:K]
    bad = np.isnan(vol).any(axis=0) | (K < 1)
    filled = np.where(np.isnan(vol), 0.0, vol)
    vtec = np.trapezoid(filled, h, axis=0) * KM_TO_TECU if K > 1 else np.zeros(C)
    kbest = np.argmax(filled, axis=0)
    cols = np.arange(C)
    nm = filled[kbest, cols]
    hm = h[kbest].copy()
    inner = (kbest > 0) & (kbest < K - 1)
    if inner.any():
        kb = kbest[inner]
        c = cols[inner]
        y0, y1, y2 = filled[kb - 1, c], filled[kb, c], filled[kb + 1, c]
        d0, d2 = h[kb - 1] - h[kb], h[kb + 1] - h[kb]
        den = d0 * d2 * (d0 - d2)
        a = ((y0 - y1) * d2 - (y2 - y1) * d0) / den
        b = ((y2 - y1) * d0 * d0 - (y0 - y1) * d2 * d2) / den
        concave = a < 0
        with np.errstate(divide="ignore", invalid="ignore"):
            x = np.clip(np.where(concave, -b / (2.0 * a), 0.0), d0, d2)
        sub_hm = np.where(concave, h[kb] + x, hm[inner])
        sub_nm = np.where(concave, y1 + b * x + a * x * x, nm[inner])
        hm[inner] = sub_hm
        nm[inner] = sub_nm
    fof2 = 8.98e-6 * np.sqrt(np.maximum(nm, 0.0))
    out = []
    for arr in (vtec, hm, nm, fof2):
        arr = np.asarray(arr, np.float64).copy()
        arr[bad] = np.nan
        out.append(arr.astype(np.float32))
    return out[0], out[1], out[2], out[3]


# -- 4. Quantisation -----------------------------------------------------------------------------------


def quantize_values(x: Any, log_min: float, log_max: float, levels: int) -> Array:
    """0 = no data (NaN); 1..levels = log10(x) in [log_min, log_max], clamped; round half up."""
    x = np.asarray(x, np.float64)
    out = np.zeros(x.shape, np.uint32)
    valid = ~np.isnan(x)
    lg = np.log10(np.maximum(x[valid], 1.0e-30))
    t = np.clip((lg - log_min) / (log_max - log_min), 0.0, 1.0)
    out[valid] = 1 + np.floor(t * (levels - 1) + 0.5).astype(np.uint32)
    return out


def dequantize_values(q: Any, log_min: float, log_max: float, levels: int) -> Array:
    qf = np.asarray(q).astype(np.float64)
    x: Array = 10.0 ** (log_min + (qf - 1.0) / (levels - 1) * (log_max - log_min))
    x[qf == 0] = np.nan
    return x


def quantize_log_q8(x: Any, qp: Any, dims: Any) -> tuple[Array]:
    n = int(dims[0])
    return (quantize_values(_f(x)[:n], float(qp[0]), float(qp[1]), 255).astype(np.uint8),)


def quantize_log_q16(x: Any, qp: Any, dims: Any) -> tuple[Array]:
    n = int(dims[0])
    return (quantize_values(_f(x)[:n], float(qp[0]), float(qp[1]), 65535).astype(np.uint16),)


def dequantize_log_q8(q: Any, qp: Any, dims: Any) -> tuple[Array]:
    n = int(dims[0])
    return (
        dequantize_values(np.asarray(q).ravel()[:n], float(qp[0]), float(qp[1]), 255).astype(
            np.float32
        ),
    )


def dequantize_log_q16(q: Any, qp: Any, dims: Any) -> tuple[Array]:
    n = int(dims[0])
    return (
        dequantize_values(np.asarray(q).ravel()[:n], float(qp[0]), float(qp[1]), 65535).astype(
            np.float32
        ),
    )


# -- 5. Horizontal resampling --------------------------------------------------------------------------


def bilinear(
    grid: Array,
    lat0: float,
    dlat: float,
    lon0: float,
    dlon: float,
    periodic: bool,
    lat: Any,
    lon: Any,
) -> tuple[Array, Array]:
    """Vectorised twin of ``iono_bilinear``: (value, weight of the valid neighbours)."""
    nlat, nlon = grid.shape
    lat, lon = np.broadcast_arrays(np.asarray(lat, np.float64), np.asarray(lon, np.float64))
    fi = (lat - lat0) / dlat
    inside = (fi >= -EPS) & (fi <= nlat - 1 + EPS)
    fi = np.clip(fi, 0.0, nlat - 1)
    i0 = np.clip(np.floor(fi).astype(np.int64), None, nlat - 2).clip(0)
    i1 = i0 + 1 if nlat > 1 else i0
    ti = fi - i0 if nlat > 1 else np.zeros_like(fi)
    fj = (lon - lon0) / dlon
    if periodic:
        fj = fj - nlon * np.floor(fj / nlon)
        j0 = np.minimum(np.floor(fj).astype(np.int64), nlon - 1)
        j1 = (j0 + 1) % nlon
        tj = fj - j0
    else:
        inside &= (fj >= -EPS) & (fj <= nlon - 1 + EPS)
        fj = np.clip(fj, 0.0, nlon - 1)
        j0 = np.clip(np.floor(fj).astype(np.int64), None, nlon - 2).clip(0)
        j1 = j0 + 1 if nlon > 1 else j0
        tj = fj - j0 if nlon > 1 else np.zeros_like(fj)
    total = np.zeros(lat.shape)
    wsum = np.zeros(lat.shape)
    for w, v in (
        ((1 - ti) * (1 - tj), grid[i0, j0]),
        ((1 - ti) * tj, grid[i0, j1]),
        (ti * (1 - tj), grid[i1, j0]),
        (ti * tj, grid[i1, j1]),
    ):
        ok = ~np.isnan(v)
        total += np.where(ok, w * np.nan_to_num(v), 0.0)
        wsum += np.where(ok, w, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        value = np.where(wsum > 0, total / np.where(wsum > 0, wsum, 1.0), np.nan)
    return np.where(inside, value, np.nan), np.where(inside, wsum, 0.0)


def _row_mean(row: Array) -> float:
    valid = row[~np.isnan(row)]
    return float(valid.mean()) if valid.size else float("nan")


def _cap_fill(
    src_v: Array,
    src_s: Array,
    lat0: float,
    dlat: float,
    lon0: float,
    dlon: float,
    lat: float,
    lon: Array,
) -> tuple[Array, Array, Array] | None:
    """Twin of ``iono_cap_values`` for one target row (vector of longitudes); None = not in a cap."""
    sn_lat = src_v.shape[0]
    north = lat > 0
    row = sn_lat - 1 if north else 0
    ring_lat = lat0 + dlat * row
    if (north and not lat > ring_lat) or (not north and not lat < ring_lat):
        return None
    t = float(np.clip((abs(lat) - abs(ring_lat)) / (90.0 - abs(ring_lat)), 0.0, 1.0))
    mv = _row_mean(src_v[row])
    if np.isnan(mv):
        return None
    ms = _row_mean(src_s[row])
    rv, wv = bilinear(src_v[row : row + 1], 0.0, 1.0, lon0, dlon, True, 0.0, lon)
    ring_v = np.where(wv > 0, rv, mv)
    value = (1 - t) * ring_v + t * mv
    if np.isnan(ms):
        sigma = np.full(lon.shape, np.nan)
    else:
        rs, ws = bilinear(src_s[row : row + 1], 0.0, 1.0, lon0, dlon, True, 0.0, lon)
        sigma = (1 - t) * np.where(ws > 0, rs, ms) + t * ms
    return value, sigma, np.full(lon.shape, FLAG_POLE_FILLED)


def resample_bilinear(
    src_v: Any, src_s: Any, dst_lat: Any, dst_lon: Any, gp: Any, dims: Any
) -> tuple[Array, Array, Array]:
    sn_lat, sn_lon, dn_lat, dn_lon, periodic, pole_fill = (int(d) for d in np.asarray(dims)[:6])
    sv = _f(src_v)[: sn_lat * sn_lon].reshape(sn_lat, sn_lon)
    ss = _f(src_s)[: sn_lat * sn_lon].reshape(sn_lat, sn_lon)
    lats, lons = _f(dst_lat)[:dn_lat], _f(dst_lon)[:dn_lon]
    lat0, dlat, lon0, dlon, min_w = (float(g) for g in np.asarray(gp)[:5])
    lat_last = lat0 + dlat * (sn_lat - 1)
    out_v = np.full((dn_lat, dn_lon), np.nan)
    out_s = np.full((dn_lat, dn_lon), np.nan)
    flag = np.zeros((dn_lat, dn_lon), np.uint8)

    lat2, lon2 = np.meshgrid(lats, lons, indexing="ij")
    value, weight = bilinear(sv, lat0, dlat, lon0, dlon, bool(periodic), lat2, lon2)
    sval, sweight = bilinear(ss, lat0, dlat, lon0, dlon, bool(periodic), lat2, lon2)
    ok = (weight > 0) & (weight >= min_w - 1.0e-6)
    out_v[ok] = value[ok]
    out_s[ok] = np.where(sweight > 0, sval, np.nan)[ok]
    flag[ok] = np.where(weight > 0.999, FLAG_FULL, FLAG_PARTIAL)[ok]

    for i, lat in enumerate(lats):
        inside = lat0 - EPS <= lat <= lat_last + EPS
        if inside and abs(abs(lat) - 90.0) < EPS:
            row = sn_lat - 1 if lat > 0 else 0
            v = _row_mean(sv[row])
            out_v[i], out_s[i], flag[i] = (
                (v, _row_mean(ss[row]), FLAG_FULL) if not np.isnan(v) else (np.nan, np.nan, 0)
            )
        elif not inside and pole_fill and periodic:
            filled = _cap_fill(sv, ss, lat0, dlat, lon0, dlon, float(lat), lons)
            if filled is not None:
                out_v[i], out_s[i], flag[i] = filled
    return out_v.astype(np.float32).ravel(), out_s.astype(np.float32).ravel(), flag.ravel()


def _band_area(lat: Array, half: float) -> Array:
    hi = np.clip(lat + half, -90.0, 90.0)
    lo = np.clip(lat - half, -90.0, 90.0)
    return np.sin(np.deg2rad(hi)) - np.sin(np.deg2rad(lo))


def resample_area_mean(
    src_v: Any, src_s: Any, dst_lat: Any, dst_lon: Any, gp: Any, dims: Any
) -> tuple[Array, Array, Array]:
    sn_lat, sn_lon, dn_lat, dn_lon, periodic, pole_fill = (int(d) for d in np.asarray(dims)[:6])
    sv = _f(src_v)[: sn_lat * sn_lon].reshape(sn_lat, sn_lon)
    ss = _f(src_s)[: sn_lat * sn_lon].reshape(sn_lat, sn_lon)
    lats, lons = _f(dst_lat)[:dn_lat], _f(dst_lon)[:dn_lon]
    lat0, dlat, lon0, dlon, min_w, t_lat0, t_dlat, t_lon0, t_dlon = (
        float(g) for g in np.asarray(gp)[:9]
    )

    s_lat = lat0 + dlat * np.arange(sn_lat)
    s_lon = lon0 + dlon * np.arange(sn_lon)
    ti = np.floor((s_lat - t_lat0) / t_dlat + 0.5).astype(np.int64)
    tj = np.floor((s_lon - t_lon0) / t_dlon + 0.5).astype(np.int64)
    if periodic:
        tj = np.mod(tj, dn_lon)
    w_row = _band_area(s_lat, 0.5 * dlat)
    TI, TJ = np.meshgrid(ti, tj, indexing="ij")
    W = np.broadcast_to(w_row[:, None], sv.shape)
    keep = (TI >= 0) & (dn_lat > TI) & (TJ >= 0) & (dn_lon > TJ)
    # pole target rows collect the whole cap: give every assigned source cell the same column there
    pole_rows = np.abs(np.abs(lats) - 90.0) < 1.0e-4
    flat = np.where(keep, TI * dn_lon + TJ, 0)
    is_pole_target = keep & pole_rows[np.clip(TI, 0, dn_lat - 1)]
    flat = np.where(is_pole_target, TI * dn_lon, flat)
    size = dn_lat * dn_lon

    def acc(weights: Array) -> Array:
        return np.bincount(flat[keep], weights=weights[keep], minlength=size)

    valid = ~np.isnan(sv)
    svalid = valid & ~np.isnan(ss)
    sw_all = acc(W)
    sw = acc(np.where(valid, W, 0.0))
    swv = acc(np.where(valid, W * np.nan_to_num(sv), 0.0))
    sws = acc(np.where(svalid, W * np.nan_to_num(ss), 0.0))
    sws_w = acc(np.where(svalid, W, 0.0))
    for i in np.flatnonzero(pole_rows):  # broadcast the pole sums to every longitude of the row
        for arr in (sw_all, sw, swv, sws, sws_w):
            arr[i * dn_lon : (i + 1) * dn_lon] = arr[i * dn_lon]

    out_v = np.full(size, np.nan)
    out_s = np.full(size, np.nan)
    flag = np.zeros(size, np.uint8)
    ok = (sw_all > 0) & (sw > 0) & (sw >= min_w * sw_all - 1.0e-12)
    with np.errstate(invalid="ignore", divide="ignore"):
        out_v[ok] = swv[ok] / sw[ok]
        out_s[ok] = np.where(sws_w > 0, sws / np.where(sws_w > 0, sws_w, 1.0), np.nan)[ok]
    flag[ok] = np.where(sw >= 0.999 * sw_all, FLAG_FULL, FLAG_PARTIAL)[ok]

    if pole_fill and periodic:
        empty = (sw_all == 0).reshape(dn_lat, dn_lon)
        for row_i, lat in enumerate(lats):
            if not empty[row_i].any():
                continue
            filled = _cap_fill(sv, ss, lat0, dlat, lon0, dlon, float(lat), lons)
            if filled is None:
                continue
            row = slice(row_i * dn_lon, (row_i + 1) * dn_lon)
            cols = empty[row_i]
            out_v[row][cols] = filled[0][cols]
            out_s[row][cols] = filled[1][cols]
            flag[row][cols] = filled[2][cols]
    return out_v.astype(np.float32), out_s.astype(np.float32), flag


# -- 6. Merging (Eq. 5) --------------------------------------------------------------------------------


def merge_ivw(
    values: Any, sigma: Any, sigma_r: Any, bias: Any, dims: Any
) -> tuple[Array, Array, Array, Array]:
    P, N = int(dims[0]), int(dims[1])
    v = _f(values)[: P * N].reshape(P, N)
    s = _f(sigma)[: P * N].reshape(P, N)
    sr = _f(sigma_r)[:P]
    b = _f(bias)[:P]
    ok = ~np.isnan(v) & ~np.isnan(s)
    var = np.where(ok, s**2 + sr[:, None] ** 2, 1.0)
    var = np.where(var > 1.0e-6, var, 1.0e-6)
    w = np.where(ok, 1.0 / var, 0.0)
    sw = w.sum(axis=0)
    swv = (w * np.where(ok, v - b[:, None], 0.0)).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        vf = np.where(sw > 0, swv / np.where(sw > 0, sw, 1.0), np.nan)
        sf = np.where(sw > 0, np.sqrt(1.0 / np.where(sw > 0, sw, 1.0)), np.nan)
    count = ok.sum(axis=0).astype(np.uint8)
    bits = (1 << np.arange(min(P, 8)))[:, None]
    mask = (ok[: min(P, 8)] * bits).sum(axis=0).astype(np.uint8)
    return vf.astype(np.float32), sf.astype(np.float32), count, mask


# -- 7. Time interpolation -----------------------------------------------------------------------------


def _shift_rows(grid: Array, lon: Array, lon0: float, dlon: float) -> tuple[Array, Array]:
    """Periodic linear interpolation of every row at longitudes ``lon``: (value, valid weight)."""
    nlon = grid.shape[1]
    fj = (lon - lon0) / dlon
    fj = fj - nlon * np.floor(fj / nlon)
    j0 = np.minimum(np.floor(fj).astype(np.int64), nlon - 1)
    j1 = (j0 + 1) % nlon
    tj = fj - j0
    v0, v1 = grid[:, j0], grid[:, j1]
    ok0, ok1 = ~np.isnan(v0), ~np.isnan(v1)
    wsum = np.where(ok0, 1 - tj, 0.0) + np.where(ok1, tj, 0.0)
    total = np.where(ok0, (1 - tj) * np.nan_to_num(v0), 0.0) + np.where(
        ok1, tj * np.nan_to_num(v1), 0.0
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        value = np.where(wsum > 0, total / np.where(wsum > 0, wsum, 1.0), np.nan)
    return value, wsum


def time_interp(a: Any, b: Any, tp: Any, dims: Any) -> tuple[Array]:
    nlat, nlon = int(dims[0]), int(dims[1])
    w, shift_a, shift_b, lon0, dlon = (float(t) for t in np.asarray(tp)[:5])
    A = _f(a)[: nlat * nlon].reshape(nlat, nlon)
    B = _f(b)[: nlat * nlon].reshape(nlat, nlon)
    lon = lon0 + dlon * np.arange(nlon)
    va, wa = _shift_rows(A, lon + shift_a, lon0, dlon)
    vb, wb = _shift_rows(B, lon + shift_b, lon0, dlon)
    ok_a, ok_b = wa > 0.999, wb > 0.999
    if w <= 0:
        out = np.where(ok_a, va, np.nan)
    elif w >= 1:
        out = np.where(ok_b, vb, np.nan)
    else:
        out = np.where(ok_a & ok_b, (1 - w) * va + w * vb, np.nan)
    return (out.astype(np.float32).ravel(),)


# -- 8. Slant TEC --------------------------------------------------------------------------------------


def slant_tec(
    az: Any, el: Any, nmf2: Any, hmf2: Any, scale_h: Any, sp: Any, dims: Any
) -> tuple[Array, Array, Array]:
    R, nlat, nlon = int(dims[0]), int(dims[1]), int(dims[2])
    p = [float(x) for x in np.asarray(sp)[:12]]
    st_lat, st_lon, st_h, h_bot, h_top, step, h_ipp, RE, lat0, dlat, lon0, dlon = p
    maps = [_f(m)[: nlat * nlon].reshape(nlat, nlon) for m in (nmf2, hmf2, scale_h)]
    az_d, el_d = _f(az)[:R], _f(el)[:R]
    stec = np.full(R, np.nan)
    ipp_lat = np.full(R, np.nan)
    ipp_lon = np.full(R, np.nan)

    phi, lam = np.deg2rad(st_lat), np.deg2rad(st_lon)
    r0n = RE + st_h
    r0 = r0n * np.array([np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)])
    east = np.array([-np.sin(lam), np.cos(lam), 0.0])
    north = np.array([-np.sin(phi) * np.cos(lam), -np.sin(phi) * np.sin(lam), np.cos(phi)])
    up = np.array([np.cos(phi) * np.cos(lam), np.cos(phi) * np.sin(lam), np.sin(phi)])

    def to_latlon(points: Array) -> tuple[Array, Array, Array]:
        r = np.linalg.norm(points, axis=-1)
        lat = np.rad2deg(np.arcsin(np.clip(points[..., 2] / r, -1.0, 1.0)))
        lon = np.rad2deg(np.arctan2(points[..., 1], points[..., 0]))
        return lat, lon, r

    for k in range(R):
        if not el_d[k] > 0:
            continue
        A, E = np.deg2rad(az_d[k]), np.deg2rad(el_d[k])
        d = np.cos(E) * np.sin(A) * east + np.cos(E) * np.cos(A) * north + np.sin(E) * up
        bq = float(r0 @ d)

        def root(h: float, bq: float = bq) -> float:
            return float(-bq + np.sqrt(max(bq * bq - (r0n * r0n - (RE + h) ** 2), 0.0)))

        s_in, s_out, s_ipp = root(h_bot), root(h_top), root(h_ipp)
        plat, plon, _ = to_latlon(r0 + s_ipp * d)
        ipp_lat[k], ipp_lon[k] = plat, plon
        length = s_out - s_in
        if not length > 0:
            continue
        n_steps = max(1, int(np.ceil(length / step)))
        ds = length / n_steps
        s = s_in + (np.arange(n_steps) + 0.5) * ds
        lat, lon, r = to_latlon(r0[None, :] + s[:, None] * d[None, :])
        samples = [bilinear(m, lat0, dlat, lon0, dlon, True, lat, lon) for m in maps]
        if not all((w > 0.999).all() for _, w in samples):
            continue
        (nm, _), (hm, _), (hh, _) = samples
        stec[k] = float(np.sum(nm * chapman_shape(r - RE, hm, hh)) * ds * KM_TO_TECU)
    return stec.astype(np.float32), ipp_lat.astype(np.float32), ipp_lon.astype(np.float32)


# -- 9. Empirical maps ---------------------------------------------------------------------------------


def _gauss(x: Array, mu: float | Array, sigma: float) -> Array:
    return np.exp(-0.5 * ((x - mu) / sigma) ** 2)


def _smoothstep(e0: float, e1: float, x: Array) -> Array:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def empirical_maps(lat: Any, lon: Any, sp: Any, dims: Any) -> tuple[Array, Array, Array]:
    I, J = int(dims[0]), int(dims[1])
    ut, doy, f107, kp, age, plat, plon = (float(x) for x in np.asarray(sp)[:7])
    lat_d, lon_d = np.meshgrid(_f(lat)[:I], _f(lon)[:J], indexing="ij")
    phi, lam = np.deg2rad(lat_d), np.deg2rad(lon_d)
    pphi, plam = np.deg2rad(plat), np.deg2rad(plon)

    decl = np.deg2rad(23.44) * np.sin(2 * np.pi * (284.0 + doy) / 365.0)
    lt = np.mod(ut + lon_d / 15.0, 24.0)
    hour_angle = np.deg2rad((lt - 14.0) * 15.0)
    cos_chi = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(hour_angle)
    day = np.maximum(cos_chi, 0.0) ** 0.75

    sin_mlat = np.sin(phi) * np.sin(pphi) + np.cos(phi) * np.cos(pphi) * np.cos(lam - plam)
    mlat = np.rad2deg(np.arcsin(np.clip(sin_mlat, -1, 1)))
    amlat = np.abs(mlat)

    solar = float(np.clip(f107 / 150.0, 0.4, 2.5))
    activity = float(np.clip((kp - 4.0) / 5.0, 0.0, 1.0))

    eia_time = _gauss(lt, 16.0, 3.5)
    eia = 1.0 + eia_time * (1.1 * _gauss(amlat, 15.0, 5.5) - 0.45 * _gauss(mlat, 0.0, 4.0))
    decline = 0.3 + 0.7 * np.cos(phi) ** 2
    trough = 1.0 - 0.35 * (1.0 - day) * _gauss(amlat, 62.0 - 2.0 * kp, 4.0)
    v = solar * (3.0 + 4.0 * decline + 34.0 * day * eia * decline) * trough

    positive = activity * np.exp(-age / 10.0) * (0.3 + 0.7 * day) * _gauss(amlat, 30.0, 18.0)
    negative = activity * (1.0 - np.exp(-age / 8.0)) * _smoothstep(28.0, 55.0, amlat)
    v = v * (1.0 + 0.9 * positive - 0.55 * negative)
    v = v + (1.5 + 9.0 * activity) * solar * _gauss(amlat, 70.0 - 2.4 * kp, 3.5)

    pre = _gauss(lt, 19.5, 1.3) * _gauss(mlat, 0.0, 9.0)
    hm = (
        265.0
        + 45.0 * day
        + 90.0 * pre
        + 70.0 * activity * (0.4 + 0.6 * _smoothstep(15.0, 50.0, amlat))
    )
    H = 44.0 + 16.0 * day + 8.0 * (1.0 - np.cos(phi)) + 10.0 * activity
    return (
        v.astype(np.float32).ravel(),
        np.clip(hm, 200.0, 500.0).astype(np.float32).ravel(),
        np.clip(H, 30.0, 90.0).astype(np.float32).ravel(),
    )


KERNELS: dict[str, Callable[..., tuple[Array, ...]]] = {
    "chapman_volume": chapman_volume,
    "profile_columns_f32": profile_columns_f32,
    "profile_columns_q8": profile_columns_q8,
    "profile_columns_q16": profile_columns_q16,
    "column_derived": column_derived,
    "quantize_log_q8": quantize_log_q8,
    "quantize_log_q16": quantize_log_q16,
    "dequantize_log_q8": dequantize_log_q8,
    "dequantize_log_q16": dequantize_log_q16,
    "resample_bilinear": resample_bilinear,
    "resample_area_mean": resample_area_mean,
    "merge_ivw": merge_ivw,
    "time_interp": time_interp,
    "slant_tec": slant_tec,
    "empirical_maps": empirical_maps,
}
