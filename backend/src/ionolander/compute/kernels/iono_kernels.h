/*
 * iono_kernels.h - kernel bodies of the IONOLANDER GPU code (CUDA and Metal from one source).
 *
 * Each `<name>_body(int gid, inputs..., outputs...)` is the work of one GPU thread. The entry points
 * (`extern "C" __global__` for CUDA, the MLX source string for Metal) are generated from the specs in
 * compute/kernels/specs.py and only compute `gid` and call the body. Array arguments are flat, row-major
 * and float32 unless stated; scalar parameters arrive in small float/int arrays (`*p`, `dims`).
 *
 * Layout conventions: a horizontal map is (nlat, nlon) with longitude fastest; a volume is
 * (nalt, nlat, nlon), i.e. column c = i * nlon + j and voxel k * C + c (the WebGL texture order).
 *
 * The NumPy reference implementation of every body is in compute/kernels/reference.py.
 */

/* ---------------------------------------------------------------------------------------------- */
/* 1. Chapman volume (issue #12): Ne = NmF2 * shape(h; hmF2, H). One thread per voxel.              */
/*    dims = [C, K]                                                                                 */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void chapman_volume_body(int gid, IONO_IN(float) nmf2, IONO_IN(float) hmf2, IONO_IN(float) scale_h,
                                 IONO_IN(float) alt, IONO_IN(int) dims, IONO_OUT(float) ne) {
    const int C = dims[0];
    const int K = dims[1];
    if (gid >= C * K) return;
    const int k = gid / C;
    const int c = gid - k * C;
    const float nm = nmf2[c];
    const float hm = hmf2[c];
    const float H = scale_h[c];
    if (iono_isnan(nm) || iono_isnan(hm) || iono_isnan(H) || !(H > 0.0f)) {
        ne[gid] = iono_nan();
        return;
    }
    ne[gid] = nm * iono_chapman(alt[k], hm, H);
}

/* ---------------------------------------------------------------------------------------------- */
/* 2. VTEC-scaled profiles (Eq. 6), fused with the background shape and optional quantisation.     */
/*    One thread per column; it integrates the background once and writes the whole column.        */
/*    dims = [C, K]; qp = [log10 min, log10 max]                                                   */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void profile_columns_f32_body(int gid, IONO_IN(float) vtec, IONO_IN(float) hmf2, IONO_IN(float) scale_h,
                                      IONO_IN(float) alt, IONO_IN(int) dims, IONO_OUT(float) ne,
                                      IONO_OUT(float) nmf2) {
    const int C = dims[0];
    const int K = dims[1];
    if (gid >= C) return;
    const float hm = hmf2[gid];
    const float H = scale_h[gid];
    const float nm = iono_column_nmf2(vtec[gid], hm, H, alt, K);
    nmf2[gid] = nm;
    const bool bad = iono_isnan(nm);
    for (int k = 0; k < K; ++k) {
        ne[k * C + gid] = bad ? iono_nan() : nm * iono_chapman(alt[k], hm, H);
    }
}

template <typename QT>
IONO_FN void profile_columns_q_impl(int gid, IONO_IN(float) vtec, IONO_IN(float) hmf2, IONO_IN(float) scale_h,
                                    IONO_IN(float) alt, IONO_IN(float) qp, IONO_IN(int) dims, IONO_OUT(QT) q,
                                    unsigned int levels) {
    const int C = dims[0];
    const int K = dims[1];
    if (gid >= C) return;
    const float hm = hmf2[gid];
    const float H = scale_h[gid];
    const float nm = iono_column_nmf2(vtec[gid], hm, H, alt, K);
    const bool bad = iono_isnan(nm);
    for (int k = 0; k < K; ++k) {
        const float v = bad ? iono_nan() : nm * iono_chapman(alt[k], hm, H);
        q[k * C + gid] = (QT)iono_quantize(v, qp[0], qp[1], levels);
    }
}

IONO_FN void profile_columns_q8_body(int gid, IONO_IN(float) vtec, IONO_IN(float) hmf2, IONO_IN(float) scale_h,
                                     IONO_IN(float) alt, IONO_IN(float) qp, IONO_IN(int) dims,
                                     IONO_OUT(iono_u8) q) {
    profile_columns_q_impl<iono_u8>(gid, vtec, hmf2, scale_h, alt, qp, dims, q, 255u);
}

IONO_FN void profile_columns_q16_body(int gid, IONO_IN(float) vtec, IONO_IN(float) hmf2, IONO_IN(float) scale_h,
                                      IONO_IN(float) alt, IONO_IN(float) qp, IONO_IN(int) dims,
                                      IONO_OUT(iono_u16) q) {
    profile_columns_q_impl<iono_u16>(gid, vtec, hmf2, scale_h, alt, qp, dims, q, 65535u);
}

/* ---------------------------------------------------------------------------------------------- */
/* 3. Derived column quantities of any Ne volume: VTEC (trapezoid), hmF2/NmF2 (maximum refined by a */
/*    parabola through the three samples around it), foF2 = 8.98 sqrt(NmF2) (Eq. 2).                */
/*    One thread per column. dims = [C, K]                                                         */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void column_derived_body(int gid, IONO_IN(float) ne, IONO_IN(float) alt, IONO_IN(int) dims,
                                 IONO_OUT(float) vtec, IONO_OUT(float) hmf2, IONO_OUT(float) nmf2,
                                 IONO_OUT(float) fof2) {
    const int C = dims[0];
    const int K = dims[1];
    if (gid >= C) return;
    bool bad = K < 1;
    float integral = 0.0f;
    float best = 0.0f;
    int kbest = 0;
    if (!bad) {
        float prev = ne[gid];
        bad = iono_isnan(prev);
        best = prev;
        for (int k = 1; k < K && !bad; ++k) {
            const float cur = ne[k * C + gid];
            if (iono_isnan(cur)) {
                bad = true;
            } else {
                integral += 0.5f * (prev + cur) * (alt[k] - alt[k - 1]);
                if (cur > best) {
                    best = cur;
                    kbest = k;
                }
                prev = cur;
            }
        }
    }
    if (bad) {
        vtec[gid] = iono_nan();
        hmf2[gid] = iono_nan();
        nmf2[gid] = iono_nan();
        fof2[gid] = iono_nan();
        return;
    }
    float hm = alt[kbest];
    float nm = best;
    if (kbest > 0 && kbest < K - 1) {
        const float y0 = ne[(kbest - 1) * C + gid];
        const float y1 = best;
        const float y2 = ne[(kbest + 1) * C + gid];
        const float d0 = alt[kbest - 1] - alt[kbest];
        const float d2 = alt[kbest + 1] - alt[kbest];
        const float den = d0 * d2 * (d0 - d2);
        const float a = ((y0 - y1) * d2 - (y2 - y1) * d0) / den;
        const float b = ((y2 - y1) * d0 * d0 - (y0 - y1) * d2 * d2) / den;
        if (a < 0.0f) {
            const float x = iono_clamp(-b / (2.0f * a), d0, d2);
            hm = alt[kbest] + x;
            nm = y1 + b * x + a * x * x;
        }
    }
    vtec[gid] = integral * IONO_KM_TO_TECU;
    hmf2[gid] = hm;
    nmf2[gid] = nm;
    fof2[gid] = 8.98e-6f * sqrtf(fmaxf(nm, 0.0f)); /* MHz */
}

/* ---------------------------------------------------------------------------------------------- */
/* 4. Element-wise log10 quantisation for web delivery and its inverse. dims = [N]; qp as above.    */
/* ---------------------------------------------------------------------------------------------- */
template <typename QT>
IONO_FN void quantize_impl(int gid, IONO_IN(float) x, IONO_IN(float) qp, IONO_IN(int) dims, IONO_OUT(QT) q,
                           unsigned int levels) {
    if (gid >= dims[0]) return;
    q[gid] = (QT)iono_quantize(x[gid], qp[0], qp[1], levels);
}

template <typename QT>
IONO_FN void dequantize_impl(int gid, IONO_IN(QT) q, IONO_IN(float) qp, IONO_IN(int) dims, IONO_OUT(float) x,
                             unsigned int levels) {
    if (gid >= dims[0]) return;
    x[gid] = iono_dequantize((unsigned int)q[gid], qp[0], qp[1], levels);
}

IONO_FN void quantize_log_q8_body(int gid, IONO_IN(float) x, IONO_IN(float) qp, IONO_IN(int) dims,
                                  IONO_OUT(iono_u8) q) {
    quantize_impl<iono_u8>(gid, x, qp, dims, q, 255u);
}

IONO_FN void quantize_log_q16_body(int gid, IONO_IN(float) x, IONO_IN(float) qp, IONO_IN(int) dims,
                                   IONO_OUT(iono_u16) q) {
    quantize_impl<iono_u16>(gid, x, qp, dims, q, 65535u);
}

IONO_FN void dequantize_log_q8_body(int gid, IONO_IN(iono_u8) q, IONO_IN(float) qp, IONO_IN(int) dims,
                                    IONO_OUT(float) x) {
    dequantize_impl<iono_u8>(gid, q, qp, dims, x, 255u);
}

IONO_FN void dequantize_log_q16_body(int gid, IONO_IN(iono_u16) q, IONO_IN(float) qp, IONO_IN(int) dims,
                                     IONO_OUT(float) x) {
    dequantize_impl<iono_u16>(gid, q, qp, dims, x, 65535u);
}

/* ---------------------------------------------------------------------------------------------- */
/* 5. Horizontal resampling to the common grid (issue #30). One thread per target cell.            */
/*    dims = [src_nlat, src_nlon, dst_nlat, dst_nlon, periodic, pole_fill]                         */
/*    gp   = [src_lat0, src_dlat, src_lon0, src_dlon, min_weight,                                  */
/*            dst_lat0, dst_dlat, dst_lon0, dst_dlon]       (source axes ascending and uniform)     */
/*    Outputs: value, sigma (resampled the same way) and a quality flag (IONO_FLAG_*).             */
/* ---------------------------------------------------------------------------------------------- */

/* Polar cap beyond the outermost source ring (only with pole_fill on a periodic grid): blend the ring
   value at this longitude (t = 0) into the ring mean, which becomes the single pole value (t = 1). */
IONO_FN void iono_cap_values(IONO_IN(float) src_v, IONO_IN(float) src_s, int sn_lat, int sn_lon, float lat0,
                             float dlat, float lon0, float dlon, float lat, float lon, IONO_OUT(float) out_v,
                             IONO_OUT(float) out_s, IONO_OUT(iono_u8) out_flag, int gid) {
    const bool north = lat > 0.0f;
    const int row = north ? sn_lat - 1 : 0;
    const float ring_lat = lat0 + dlat * (float)row;
    if ((north && !(lat > ring_lat)) || (!north && !(lat < ring_lat))) return;
    const float t = iono_clamp((fabsf(lat) - fabsf(ring_lat)) / (90.0f - fabsf(ring_lat)), 0.0f, 1.0f);
    const float mv = iono_row_mean(src_v + row * sn_lon, sn_lon);
    if (iono_isnan(mv)) return;
    const float ms = iono_row_mean(src_s + row * sn_lon, sn_lon);
    const iono_sample rv = iono_bilinear(src_v + row * sn_lon, 1, sn_lon, 0.0f, 1.0f, lon0, dlon, 1, 0.0f, lon);
    const float ring_v = rv.weight > 0.0f ? rv.value : mv;
    out_v[gid] = (1.0f - t) * ring_v + t * mv;
    if (!iono_isnan(ms)) {
        const iono_sample rs = iono_bilinear(src_s + row * sn_lon, 1, sn_lon, 0.0f, 1.0f, lon0, dlon, 1, 0.0f, lon);
        const float ring_s = rs.weight > 0.0f ? rs.value : ms;
        out_s[gid] = (1.0f - t) * ring_s + t * ms;
    }
    out_flag[gid] = (iono_u8)IONO_FLAG_POLE_FILLED;
}

IONO_FN void resample_bilinear_body(int gid, IONO_IN(float) src_v, IONO_IN(float) src_s, IONO_IN(float) dst_lat,
                                    IONO_IN(float) dst_lon, IONO_IN(float) gp, IONO_IN(int) dims,
                                    IONO_OUT(float) out_v, IONO_OUT(float) out_s, IONO_OUT(iono_u8) out_flag) {
    const int sn_lat = dims[0];
    const int sn_lon = dims[1];
    const int dn_lat = dims[2];
    const int dn_lon = dims[3];
    const int periodic = dims[4];
    const int pole_fill = dims[5];
    if (gid >= dn_lat * dn_lon) return;
    const int i = gid / dn_lon;
    const int j = gid - i * dn_lon;
    const float lat = dst_lat[i];
    const float lon = dst_lon[j];
    const float lat0 = gp[0];
    const float dlat = gp[1];
    const float lon0 = gp[2];
    const float dlon = gp[3];
    const float min_w = gp[4];
    const float lat_last = lat0 + dlat * (float)(sn_lat - 1);
    const float eps = 1.0e-4f;

    out_v[gid] = iono_nan();
    out_s[gid] = iono_nan();
    out_flag[gid] = (iono_u8)IONO_FLAG_NONE;

    if (lat >= lat0 - eps && lat <= lat_last + eps) {
        if (fabsf(fabsf(lat) - 90.0f) < eps) {
            /* the pole is a single point: one value, the mean of the source pole row */
            const int row = lat > 0.0f ? sn_lat - 1 : 0;
            const float v = iono_row_mean(src_v + row * sn_lon, sn_lon);
            if (!iono_isnan(v)) {
                out_v[gid] = v;
                out_s[gid] = iono_row_mean(src_s + row * sn_lon, sn_lon);
                out_flag[gid] = (iono_u8)IONO_FLAG_FULL;
            }
            return;
        }
        const iono_sample a = iono_bilinear(src_v, sn_lat, sn_lon, lat0, dlat, lon0, dlon, periodic, lat, lon);
        if (a.weight > 0.0f && a.weight >= min_w - 1.0e-6f) {
            out_v[gid] = a.value;
            const iono_sample b = iono_bilinear(src_s, sn_lat, sn_lon, lat0, dlat, lon0, dlon, periodic, lat, lon);
            out_s[gid] = b.weight > 0.0f ? b.value : iono_nan();
            out_flag[gid] = (iono_u8)(a.weight > 0.999f ? IONO_FLAG_FULL : IONO_FLAG_PARTIAL);
        }
    } else if (pole_fill != 0 && periodic != 0) {
        iono_cap_values(src_v, src_s, sn_lat, sn_lon, lat0, dlat, lon0, dlon, lat, lon, out_v, out_s, out_flag,
                        gid);
    }
}

/* Area-weighted mean of the source cells whose centres fall into the target cell (for coarsening a
   finer product, e.g. MAPGPS 1x1 deg to 2.5x5 deg). Same arguments as resample_bilinear_body; min_weight
   is the minimum valid fraction of the cell area. The pole cells collect the whole polar cap. */
IONO_FN void resample_area_mean_body(int gid, IONO_IN(float) src_v, IONO_IN(float) src_s, IONO_IN(float) dst_lat,
                                     IONO_IN(float) dst_lon, IONO_IN(float) gp, IONO_IN(int) dims,
                                     IONO_OUT(float) out_v, IONO_OUT(float) out_s, IONO_OUT(iono_u8) out_flag) {
    const int sn_lat = dims[0];
    const int sn_lon = dims[1];
    const int dn_lat = dims[2];
    const int dn_lon = dims[3];
    const int periodic = dims[4];
    const int pole_fill = dims[5];
    if (gid >= dn_lat * dn_lon) return;
    const int i = gid / dn_lon;
    const int j = gid - i * dn_lon;
    const float lat0 = gp[0];
    const float dlat = gp[1];
    const float lon0 = gp[2];
    const float dlon = gp[3];
    const float min_w = gp[4];
    const float t_lat0 = gp[5];
    const float t_dlat = gp[6];
    const float t_lon0 = gp[7];
    const float t_dlon = gp[8];
    const float lat_t = dst_lat[i];
    const float lon_t = dst_lon[j];
    const bool pole = fabsf(fabsf(lat_t) - 90.0f) < 1.0e-4f;

    out_v[gid] = iono_nan();
    out_s[gid] = iono_nan();
    out_flag[gid] = (iono_u8)IONO_FLAG_NONE;

    const int r_lo = iono_imax(0, (int)floorf((lat_t - 0.5f * t_dlat - lat0) / dlat) - 1);
    const int r_hi = iono_imin(sn_lat - 1, (int)ceilf((lat_t + 0.5f * t_dlat - lat0) / dlat) + 1);
    int half_cols = (int)ceilf(0.5f * t_dlon / dlon) + 1;
    if (2 * half_cols + 1 > sn_lon) half_cols = (sn_lon - 1) / 2;
    const int c_center = (int)floorf((lon_t - lon0) / dlon + 0.5f);

    float sw_all = 0.0f;
    float sw = 0.0f;
    float swv = 0.0f;
    float sws = 0.0f;
    float sws_w = 0.0f;
    for (int r = r_lo; r <= r_hi; ++r) {
        const float lat_s = lat0 + dlat * (float)r;
        if ((int)floorf((lat_s - t_lat0) / t_dlat + 0.5f) != i) continue;
        const float w = iono_band_area(lat_s, 0.5f * dlat);
        const int n_cols = pole ? sn_lon : 2 * half_cols + 1;
        for (int n = 0; n < n_cols; ++n) {
            int c = pole ? n : c_center - half_cols + n;
            if (!pole) {
                if (periodic != 0) {
                    c = iono_floor_mod(c, sn_lon);
                } else if (c < 0 || c >= sn_lon) {
                    continue;
                }
                const float lon_s = lon0 + dlon * (float)c;
                int jj = (int)floorf((lon_s - t_lon0) / t_dlon + 0.5f);
                if (periodic != 0) jj = iono_floor_mod(jj, dn_lon);
                if (jj != j) continue;
            }
            const float v = src_v[r * sn_lon + c];
            const float s = src_s[r * sn_lon + c];
            sw_all += w;
            if (!iono_isnan(v)) {
                sw += w;
                swv += w * v;
                if (!iono_isnan(s)) {
                    sws += w * s;
                    sws_w += w;
                }
            }
        }
    }
    if (sw_all > 0.0f) {
        if (sw > 0.0f && sw >= min_w * sw_all - 1.0e-12f) {
            out_v[gid] = swv / sw;
            out_s[gid] = sws_w > 0.0f ? sws / sws_w : iono_nan();
            out_flag[gid] = (iono_u8)(sw >= 0.999f * sw_all ? IONO_FLAG_FULL : IONO_FLAG_PARTIAL);
        }
    } else if (pole_fill != 0 && periodic != 0) {
        iono_cap_values(src_v, src_s, sn_lat, sn_lon, lat0, dlat, lon0, dlon, lat_t, lon_t, out_v, out_s, out_flag,
                        gid);
    }
}

/* ---------------------------------------------------------------------------------------------- */
/* 6. Inverse-variance merging (Eq. 5). One thread per cell; products stacked as (P, N).          */
/*    w_i = 1 / (sigma_i^2 + sigma_r,i^2), zero where the product has no value; bias_i is removed   */
/*    first. dims = [P, N]. Outputs V_f, sigma_f, the number of products and a bit mask of them.   */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void merge_ivw_body(int gid, IONO_IN(float) values, IONO_IN(float) sigma, IONO_IN(float) sigma_r,
                            IONO_IN(float) bias, IONO_IN(int) dims, IONO_OUT(float) vf, IONO_OUT(float) sf,
                            IONO_OUT(iono_u8) count, IONO_OUT(iono_u8) mask) {
    const int P = dims[0];
    const int N = dims[1];
    if (gid >= N) return;
    float sw = 0.0f;
    float swv = 0.0f;
    unsigned int c = 0u;
    unsigned int m = 0u;
    for (int p = 0; p < P; ++p) {
        const float v = values[p * N + gid];
        const float s = sigma[p * N + gid];
        if (iono_isnan(v) || iono_isnan(s)) continue;
        float var = s * s + sigma_r[p] * sigma_r[p];
        if (!(var > 1.0e-6f)) var = 1.0e-6f;
        const float w = 1.0f / var;
        sw += w;
        swv += w * (v - bias[p]);
        c += 1u;
        if (p < 8) m |= (1u << p);
    }
    if (c == 0u) {
        vf[gid] = iono_nan();
        sf[gid] = iono_nan();
    } else {
        vf[gid] = swv / sw;
        sf[gid] = sqrtf(1.0f / sw);
    }
    count[gid] = (iono_u8)c;
    mask[gid] = (iono_u8)m;
}

/* ---------------------------------------------------------------------------------------------- */
/* 7. Time interpolation between two maps on the same global grid (S4). rotate != 0 applies the     */
/*    IONEX rotation correction (Schaer et al. 1998): each map is shifted in longitude by the       */
/*    Earth's rotation since its epoch, so the Sun-fixed TEC pattern is interpolated, not smeared.  */
/*    tp = [w, shift_a_deg, shift_b_deg, lon0, dlon]; dims = [nlat, nlon]                           */
/*    out = (1 - w) * A(lat, lon + shift_a) + w * B(lat, lon + shift_b)                             */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void time_interp_body(int gid, IONO_IN(float) a, IONO_IN(float) b, IONO_IN(float) tp, IONO_IN(int) dims,
                              IONO_OUT(float) out) {
    const int nlat = dims[0];
    const int nlon = dims[1];
    if (gid >= nlat * nlon) return;
    const int i = gid / nlon;
    const int j = gid - i * nlon;
    const float w = tp[0];
    const float lon0 = tp[3];
    const float dlon = tp[4];
    const float lon = lon0 + dlon * (float)j;
    const iono_sample sa = iono_bilinear(a + i * nlon, 1, nlon, 0.0f, 1.0f, lon0, dlon, 1, 0.0f, lon + tp[1]);
    const iono_sample sb = iono_bilinear(b + i * nlon, 1, nlon, 0.0f, 1.0f, lon0, dlon, 1, 0.0f, lon + tp[2]);
    const bool va = sa.weight > 0.999f;
    const bool vb = sb.weight > 0.999f;
    if (w <= 0.0f) {
        out[gid] = va ? sa.value : iono_nan();
    } else if (w >= 1.0f) {
        out[gid] = vb ? sb.value : iono_nan();
    } else {
        out[gid] = (va && vb) ? (1.0f - w) * sa.value + w * sb.value : iono_nan();
    }
}

/* ---------------------------------------------------------------------------------------------- */
/* 8. Slant TEC along lines of sight from a ground station (Eqs. 1-3). One thread per ray.          */
/*    The 3D field Ne = NmF2(lat, lon) * shape(h; hmF2, H) is sampled with bilinear parameter maps   */
/*    and integrated with the midpoint rule between the bottom and top of the model shell.          */
/*    sp = [st_lat, st_lon, st_h_km, h_bottom, h_top, step_km, h_ipp, earth_radius_km,              */
/*          grid_lat0, grid_dlat, grid_lon0, grid_dlon]; dims = [R, nlat, nlon]                      */
/*    Outputs: STEC [TECU] (NaN below the horizon or outside data), pierce point at h_ipp (deg).     */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void slant_tec_body(int gid, IONO_IN(float) az, IONO_IN(float) el, IONO_IN(float) nmf2,
                            IONO_IN(float) hmf2, IONO_IN(float) scale_h, IONO_IN(float) sp, IONO_IN(int) dims,
                            IONO_OUT(float) stec, IONO_OUT(float) ipp_lat, IONO_OUT(float) ipp_lon) {
    const int R = dims[0];
    const int nlat = dims[1];
    const int nlon = dims[2];
    if (gid >= R) return;
    stec[gid] = iono_nan();
    ipp_lat[gid] = iono_nan();
    ipp_lon[gid] = iono_nan();
    const float elev = el[gid];
    if (!(elev > 0.0f)) return;

    const float RE = sp[7];
    const float phi = sp[0] * IONO_DEG;
    const float lam = sp[1] * IONO_DEG;
    const float r0n = RE + sp[2];
    const float cp = cosf(phi);
    const float sph = sinf(phi);
    const float cl = cosf(lam);
    const float sl = sinf(lam);
    const float x0 = r0n * cp * cl;
    const float y0 = r0n * cp * sl;
    const float z0 = r0n * sph;
    /* direction from azimuth (clockwise from north) and elevation in the local east-north-up frame */
    const float A = az[gid] * IONO_DEG;
    const float E = elev * IONO_DEG;
    const float ce = cosf(E);
    const float se = sinf(E);
    const float de = ce * sinf(A);
    const float dn = ce * cosf(A);
    const float dx = -sl * de - sph * cl * dn + cp * cl * se;
    const float dy = cl * de - sph * sl * dn + cp * sl * se;
    const float dz = cp * dn + sph * se;
    /* forward intersection with the sphere of radius RE + h (the station is inside it) */
    const float bq = x0 * dx + y0 * dy + z0 * dz;
    const float r0sq = r0n * r0n;
    const float rb = RE + sp[3];
    const float rt = RE + sp[4];
    const float ri = RE + sp[6];
    const float s_in = -bq + sqrtf(fmaxf(bq * bq - (r0sq - rb * rb), 0.0f));
    const float s_out = -bq + sqrtf(fmaxf(bq * bq - (r0sq - rt * rt), 0.0f));
    const float s_ipp = -bq + sqrtf(fmaxf(bq * bq - (r0sq - ri * ri), 0.0f));
    {
        const float px = x0 + s_ipp * dx;
        const float py = y0 + s_ipp * dy;
        const float pz = z0 + s_ipp * dz;
        const float pr = sqrtf(px * px + py * py + pz * pz);
        ipp_lat[gid] = asinf(iono_clamp(pz / pr, -1.0f, 1.0f)) * IONO_RAD;
        ipp_lon[gid] = atan2f(py, px) * IONO_RAD;
    }
    const float length = s_out - s_in;
    if (!(length > 0.0f)) return;
    const int n_steps = iono_imax(1, (int)ceilf(length / sp[5]));
    const float ds = length / (float)n_steps;
    const float lat0 = sp[8];
    const float dlat = sp[9];
    const float lon0 = sp[10];
    const float dlon = sp[11];
    float sum = 0.0f;
    for (int k = 0; k < n_steps; ++k) {
        const float s = s_in + ((float)k + 0.5f) * ds;
        const float px = x0 + s * dx;
        const float py = y0 + s * dy;
        const float pz = z0 + s * dz;
        const float pr = sqrtf(px * px + py * py + pz * pz);
        const float plat = asinf(iono_clamp(pz / pr, -1.0f, 1.0f)) * IONO_RAD;
        const float plon = atan2f(py, px) * IONO_RAD;
        const iono_sample nm = iono_bilinear(nmf2, nlat, nlon, lat0, dlat, lon0, dlon, 1, plat, plon);
        const iono_sample hm = iono_bilinear(hmf2, nlat, nlon, lat0, dlat, lon0, dlon, 1, plat, plon);
        const iono_sample hh = iono_bilinear(scale_h, nlat, nlon, lat0, dlat, lon0, dlon, 1, plat, plon);
        if (!(nm.weight > 0.999f && hm.weight > 0.999f && hh.weight > 0.999f)) return;
        sum += nm.value * iono_chapman(pr - RE, hm.value, hh.value) * ds;
    }
    stec[gid] = sum * IONO_KM_TO_TECU;
}

/* ---------------------------------------------------------------------------------------------- */
/* 9. Empirical ionosphere maps: the background profile parameters (hmF2, H) for Eq. 6 and the      */
/*    synthetic demo VTEC. A deliberately simple, documented parameterisation - not IRI - driven by */
/*    the solar zenith angle, a centred-dipole magnetic latitude, F10.7 and Kp.                      */
/*    sp = [ut_hours, day_of_year, f107_sfu, kp, storm_age_hours, dipole_pole_lat, dipole_pole_lon] */
/*    dims = [nlat, nlon]; outputs vtec [TECU], hmf2 [km], scale_h [km] per cell.                   */
/* ---------------------------------------------------------------------------------------------- */
IONO_FN void empirical_maps_body(int gid, IONO_IN(float) lat, IONO_IN(float) lon, IONO_IN(float) sp,
                                 IONO_IN(int) dims, IONO_OUT(float) vtec, IONO_OUT(float) hmf2,
                                 IONO_OUT(float) scale_h) {
    const int I = dims[0];
    const int J = dims[1];
    if (gid >= I * J) return;
    const int i = gid / J;
    const int j = gid - i * J;
    const float phi = lat[i] * IONO_DEG;
    const float lam = lon[j] * IONO_DEG;
    const float ut = sp[0];
    const float doy = sp[1];
    const float f107 = sp[2];
    const float kp = sp[3];
    const float age = sp[4];
    const float pphi = sp[5] * IONO_DEG;
    const float plam = sp[6] * IONO_DEG;

    /* Sun: declination, local time and the zenith angle of a Sun lagging two hours (TEC peaks ~14 LT) */
    const float decl = 23.44f * IONO_DEG * sinf(2.0f * IONO_PI * (284.0f + doy) / 365.0f);
    const float lt = iono_wrap(ut + lon[j] / 15.0f, 24.0f);
    const float hour_angle = (lt - 14.0f) * 15.0f * IONO_DEG;
    const float cos_chi = sinf(phi) * sinf(decl) + cosf(phi) * cosf(decl) * cosf(hour_angle);
    const float day = powf(fmaxf(cos_chi, 0.0f), 0.75f);

    /* centred-dipole magnetic latitude (degrees) */
    const float sin_mlat = sinf(phi) * sinf(pphi) + cosf(phi) * cosf(pphi) * cosf(lam - plam);
    const float mlat = asinf(iono_clamp(sin_mlat, -1.0f, 1.0f)) * IONO_RAD;
    const float amlat = fabsf(mlat);

    const float solar = iono_clamp(f107 / 150.0f, 0.4f, 2.5f);
    const float activity = iono_clamp((kp - 4.0f) / 5.0f, 0.0f, 1.0f);

    /* equatorial ionization anomaly: crests near |mlat| = 15 deg in the afternoon and evening */
    const float eia_time = iono_gauss(lt, 16.0f, 3.5f);
    const float eia = 1.0f + eia_time * (1.1f * iono_gauss(amlat, 15.0f, 5.5f) - 0.45f * iono_gauss(mlat, 0.0f, 4.0f));
    /* decline towards high latitudes and a night-time mid-latitude trough that moves with Kp */
    const float decline = 0.3f + 0.7f * cosf(phi) * cosf(phi);
    const float trough = 1.0f - 0.35f * (1.0f - day) * iono_gauss(amlat, 62.0f - 2.0f * kp, 4.0f);
    float v = solar * (3.0f + 4.0f * decline + 34.0f * day * eia * decline) * trough;

    /* storm: positive phase at low/mid latitudes early, negative phase at mid/high latitudes later,
       auroral enhancement in an oval that expands equatorward with Kp */
    const float positive = activity * expf(-age / 10.0f) * (0.3f + 0.7f * day) * iono_gauss(amlat, 30.0f, 18.0f);
    const float negative = activity * (1.0f - expf(-age / 8.0f)) * iono_smoothstep(28.0f, 55.0f, amlat);
    v *= 1.0f + 0.9f * positive - 0.55f * negative;
    v += (1.5f + 9.0f * activity) * solar * iono_gauss(amlat, 70.0f - 2.4f * kp, 3.5f);

    /* F2 peak height: higher by day, raised near the magnetic equator after sunset (pre-reversal
       enhancement) and lifted during storms */
    const float pre = iono_gauss(lt, 19.5f, 1.3f) * iono_gauss(mlat, 0.0f, 9.0f);
    const float hm = 265.0f + 45.0f * day + 90.0f * pre +
                     70.0f * activity * (0.4f + 0.6f * iono_smoothstep(15.0f, 50.0f, amlat));

    vtec[gid] = v;
    hmf2[gid] = iono_clamp(hm, 200.0f, 500.0f);
    scale_h[gid] = iono_clamp(44.0f + 16.0f * day + 8.0f * (1.0f - cosf(phi)) + 10.0f * activity, 30.0f, 90.0f);
}
