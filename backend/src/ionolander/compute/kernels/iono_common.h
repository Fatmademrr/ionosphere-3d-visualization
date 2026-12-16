/*
 * iono_common.h - portable device helpers shared by every IONOLANDER GPU kernel.
 *
 * The same text is compiled twice at run time:
 *   - for NVIDIA GPUs by NVRTC through CuPy (CUDA C++), see compute/kernels/cuda.py;
 *   - for Apple GPUs by the Metal compiler through MLX (Metal Shading Language), see metal.py.
 * A small prelude per back end (in cuda.py / metal.py) defines the macros used here:
 *
 *   IONO_FN        qualifier of a device helper function
 *   IONO_IN(T)     pointer to read-only global memory of element type T
 *   IONO_OUT(T)    pointer to writable global memory of element type T
 *   iono_u8/u16    unsigned 8- and 16-bit integer types
 *   iono_nan()     a quiet NaN; iono_isnan(x) tests for NaN through the bit pattern, so the code
 *                  stays correct when the compiler enables fast math
 *   expf, logf...  C float math names (mapped onto metal:: functions on Metal)
 *
 * Only the C++ subset both compilers accept is used: no std::, no lambdas, no recursion, no doubles,
 * no pointers to thread-local memory (helpers return small structs instead).
 *
 * Every function here has a NumPy twin in compute/kernels/reference.py; the tests compare them.
 */

#define IONO_PI 3.14159265358979323846f
#define IONO_DEG 0.017453292519943295f      /* degrees -> radians */
#define IONO_RAD 57.295779513082320876f     /* radians -> degrees */
#define IONO_SQRT_2PI_E 4.1327313541224930f /* sqrt(2 pi e): integral of the unit Chapman layer / H */
#define IONO_KM_TO_TECU 1.0e-13f            /* Ne [m^-3] x path [km] -> TECU (1e3 m/km / 1e16 el/m^2) */

/* Quality flags of the resampling kernels (mirrored in processing/flags.py). */
#define IONO_FLAG_NONE 0u
#define IONO_FLAG_FULL 1u        /* every interpolation neighbour was valid */
#define IONO_FLAG_PARTIAL 2u     /* some neighbours were missing; weights renormalised */
#define IONO_FLAG_POLE_FILLED 4u /* polar cap filled towards the ring mean (explicit option) */

IONO_FN int iono_imin(int a, int b) { return a < b ? a : b; }
IONO_FN int iono_imax(int a, int b) { return a > b ? a : b; }
IONO_FN int iono_floor_mod(int a, int n) {
    const int r = a % n;
    return r < 0 ? r + n : r;
}

IONO_FN float iono_clamp(float x, float lo, float hi) { return fminf(fmaxf(x, lo), hi); }

/* x wrapped into [0, period) */
IONO_FN float iono_wrap(float x, float period) { return x - period * floorf(x / period); }

IONO_FN float iono_smoothstep(float e0, float e1, float x) {
    const float t = iono_clamp((x - e0) / (e1 - e0), 0.0f, 1.0f);
    return t * t * (3.0f - 2.0f * t);
}

IONO_FN float iono_gauss(float x, float mu, float sigma) {
    const float d = (x - mu) / sigma;
    return expf(-0.5f * d * d);
}

/* Eq. 4 of the proposal: Chapman layer shape, equal to 1 at the peak h = hm, scale height H (km). */
IONO_FN float iono_chapman(float h, float hm, float H) {
    const float z = iono_clamp((h - hm) / H, -40.0f, 80.0f);
    return expf(0.5f * (1.0f - z - expf(-z)));
}

/* Area of the latitude band [lat - half_width, lat + half_width] per unit longitude on the unit sphere. */
IONO_FN float iono_band_area(float lat, float half_width) {
    const float hi = iono_clamp(lat + half_width, -90.0f, 90.0f);
    const float lo = iono_clamp(lat - half_width, -90.0f, 90.0f);
    return sinf(hi * IONO_DEG) - sinf(lo * IONO_DEG);
}

/* Mean of the valid (non-NaN) values of a row; NaN if there are none. */
IONO_FN float iono_row_mean(IONO_IN(float) row, int n) {
    float sum = 0.0f;
    int count = 0;
    for (int j = 0; j < n; ++j) {
        const float v = row[j];
        if (!iono_isnan(v)) {
            sum += v;
            ++count;
        }
    }
    return count > 0 ? sum / (float)count : iono_nan();
}

struct iono_sample {
    float value;  /* weighted mean of the valid neighbours, NaN if none */
    float weight; /* sum of the bilinear weights of the valid neighbours (1 if all are valid) */
};

/*
 * Bilinear sample of a row-major (nlat, nlon) grid with uniform ascending axes lat0 + i*dlat and
 * lon0 + j*dlon at (lat, lon) in degrees. periodic != 0: longitude wraps with period nlon*dlon (a global
 * grid without a duplicated seam column). Outside the latitude range (or the longitude range of a
 * non-periodic grid) the weight is 0: values are never extrapolated.
 */
IONO_FN iono_sample iono_bilinear(IONO_IN(float) grid, int nlat, int nlon, float lat0, float dlat,
                                  float lon0, float dlon, int periodic, float lat, float lon) {
    iono_sample r;
    r.value = iono_nan();
    r.weight = 0.0f;
    const float eps = 1.0e-4f;

    float fi = (lat - lat0) / dlat;
    if (fi < -eps || fi > (float)(nlat - 1) + eps) return r;
    fi = iono_clamp(fi, 0.0f, (float)(nlat - 1));
    int i0 = iono_imax(iono_imin((int)floorf(fi), nlat - 2), 0);
    const int i1 = nlat > 1 ? i0 + 1 : i0;
    const float ti = nlat > 1 ? fi - (float)i0 : 0.0f;

    float fj = (lon - lon0) / dlon;
    int j0;
    int j1;
    float tj;
    if (periodic != 0) {
        fj = iono_wrap(fj, (float)nlon);
        j0 = iono_imin((int)floorf(fj), nlon - 1);
        j1 = (j0 + 1) % nlon;
        tj = fj - (float)j0;
    } else {
        if (fj < -eps || fj > (float)(nlon - 1) + eps) return r;
        fj = iono_clamp(fj, 0.0f, (float)(nlon - 1));
        j0 = iono_imax(iono_imin((int)floorf(fj), nlon - 2), 0);
        j1 = nlon > 1 ? j0 + 1 : j0;
        tj = nlon > 1 ? fj - (float)j0 : 0.0f;
    }

    const float w00 = (1.0f - ti) * (1.0f - tj);
    const float w01 = (1.0f - ti) * tj;
    const float w10 = ti * (1.0f - tj);
    const float w11 = ti * tj;
    const float v00 = grid[i0 * nlon + j0];
    const float v01 = grid[i0 * nlon + j1];
    const float v10 = grid[i1 * nlon + j0];
    const float v11 = grid[i1 * nlon + j1];

    float sum = 0.0f;
    float wsum = 0.0f;
    if (!iono_isnan(v00)) { sum += w00 * v00; wsum += w00; }
    if (!iono_isnan(v01)) { sum += w01 * v01; wsum += w01; }
    if (!iono_isnan(v10)) { sum += w10 * v10; wsum += w10; }
    if (!iono_isnan(v11)) { sum += w11 * v11; wsum += w11; }
    if (wsum > 0.0f) r.value = sum / wsum;
    r.weight = wsum;
    return r;
}

/* log10 quantisation: 0 = no data, 1..levels = log10(x) in [log_min, log_max] (clamped). */
IONO_FN unsigned int iono_quantize(float x, float log_min, float log_max, unsigned int levels) {
    if (iono_isnan(x)) return 0u;
    const float lg = log10f(fmaxf(x, 1.0e-30f));
    const float t = iono_clamp((lg - log_min) / (log_max - log_min), 0.0f, 1.0f);
    return 1u + (unsigned int)(t * (float)(levels - 1u) + 0.5f);
}

IONO_FN float iono_dequantize(unsigned int q, float log_min, float log_max, unsigned int levels) {
    if (q == 0u) return iono_nan();
    const float t = (float)(q - 1u) / (float)(levels - 1u);
    return exp10f(log_min + t * (log_max - log_min));
}

/*
 * Eq. 6 for one column: the peak density NmF2 [m^-3] that scales the unit Chapman shape (hm, H) so its
 * trapezoidal integral over the altitude grid equals the observed VTEC [TECU]. NaN for invalid input.
 * Negative VTEC (small negative biases occur in some products) is clamped to 0: Ne cannot be negative.
 */
IONO_FN float iono_column_nmf2(float vtec, float hm, float H, IONO_IN(float) alt, int K) {
    if (iono_isnan(vtec) || iono_isnan(hm) || iono_isnan(H) || !(H > 0.0f) || K < 2) return iono_nan();
    float integral = 0.0f;
    float prev = iono_chapman(alt[0], hm, H);
    for (int k = 1; k < K; ++k) {
        const float cur = iono_chapman(alt[k], hm, H);
        integral += 0.5f * (prev + cur) * (alt[k] - alt[k - 1]);
        prev = cur;
    }
    if (!(integral > 0.0f)) return iono_nan();
    return fmaxf(vtec, 0.0f) / (integral * IONO_KM_TO_TECU);
}
