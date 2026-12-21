# Synthetic Chapman test volume

A deterministic 3D electron-density volume with a **known VTEC in every column** (issue C1, #12). It is used
to compare the client prototypes (S2) and as a test dataset for profile scaling (S4), rendering (S6) and the
consistency checks (S7). It is synthetic test data, not an observation or a model of a real event.

Code: `ionolander.processing.chapman` (profile and integrals) and `ionolander.processing.synthetic`
(generator and exports). Tests: `backend/tests/test_chapman.py`, `backend/tests/test_synthetic.py`.

## Profile

Every column is an alpha-Chapman layer:

```
Ne(h) = NmF2 * exp(0.5 * (1 - z - exp(-z))),    z = (h - hmF2) / H
```

The peak density NmF2, peak height hmF2 and scale height H vary with latitude and longitude
(`default_fields`):

| Field | Pattern |
|---|---|
| NmF2 | Highest at the sub-solar longitude (0 deg), about 10x lower on the night side; two equatorial anomaly crests at +-15 deg; lower towards the poles; peak values of the order of 1e12 m^-3 |
| hmF2 | 350 km at the equator to 250 km at the poles |
| H | 60 km at the equator to 40 km at the poles |

A seeded random perturbation of NmF2 (5% by default) makes the field less regular. The same seed always gives
the same bytes; `seed=None` gives the smooth fields only.

## Analytic VTEC

The dataset stores two reference values for every column (in TECU, 1 TECU = 1e16 el/m^2):

- `vtec_analytic_inf`: the integral over all heights, `NmF2 * H * sqrt(2 * pi * e)` (the formula in the issue).
- `vtec_analytic`: the **exact** integral between the lowest and highest altitude of the volume. With
  `t = exp(-z) / 2` the integral becomes an incomplete gamma function, so it is computed in closed form with
  `scipy.special.gammainc`. Tests compare numerical integrals against this value.

Numerical (trapezoidal) VTEC from the volume matches `vtec_analytic` within 1% for both the 128^3 cube and the
2.5 x 5 deg grid with 10 km steps (`test_numerical_vtec_matches_analytic_within_1_percent`).

## Outputs

| Format | Files | Contents |
|---|---|---|
| 8-bit binary | `<name>.raw` + `<name>.json` | `log10(Ne)` quantized to 0..255 between 9 and 12 (1e9 to 1e12 m^-3); order altitude, latitude, longitude with longitude fastest; the JSON holds shape, axes, value mapping and SHA-256 |
| NetCDF | `<name>.nc` | `ne(lat, lon, alt)`, `nmf2`, `hmf2`, `scale_height`, `vtec_analytic`, `vtec_analytic_inf`, CF-style attributes |
| Zarr | `<name>.zarr` | same as NetCDF |

The 8-bit layout and value mapping are the same as in `tools/bench/make_synthetic_volume.py`, which produced
the volume for the S2 prototype measurements, so prototypes can load either file. That benchmark script is
unchanged; its SHA-256 stays valid for the recorded results. The maximum relative error of the 8-bit mapping
is about 1.4% (half a step of 3/255 decades).

## Command line

```bash
ionolander synthetic                          # 128^3 cube, all formats, in data/synthetic/volume-128.*
ionolander synthetic --size 64 --format raw   # 64^3 cube, .raw + .json only
ionolander synthetic --grid 2.5x5             # common grid: 73 x 72 lat/lon, 80-1000 km in 10 km steps
ionolander synthetic --seed 3 --out data/synthetic/storm-like
```

Files under `data/` are git-ignored, so generated volumes are never committed; regenerate them with the
command above.
