# Common 4D grid

Every source product is resampled onto one common grid G = {lat_i, lon_j, h_k, t_n} before any further
processing. The grid is defined in one place, `ionolander.processing.grid.GridSpec` (issue E1, #29); processing
code takes a `GridSpec` argument instead of hard-coding a resolution.

## Defaults

| Setting | Default | Field |
|---|---|---|
| Latitude | -90 to +90 deg, 2.5 deg step, both poles included | `lat_step` |
| Longitude | -180 to 180 deg, 5 deg step, +180 identified with -180 | `lon_step` |
| Altitude | 80 to 1000 km, 10 km step (93 levels) | `alt_min_km`, `alt_max_km`, `alt_step_km` |
| Time | 15 min step, UTC | `time_step` |

Two candidate resolutions are predefined: `GRID_2P5X5` (the default, `GridSpec()`) and `GRID_1X1`. The final
horizontal resolution is decided after the technical investigation. The 15-minute time step is a starting value
that matches the IMPC update interval; it is a configuration option.

## Conventions

- **Axis order:** `(time, lat, lon, alt)`, available as `GridSpec.dims`.
- **Poles:** both poles are grid rows. Each pole is a single point stored `n_lon` times, so `lat_weights()`
  gives the pole rows weight 0 to avoid counting that point many times.
- **180 degree meridian:** there is no duplicated column at +180; the last column is `180 - lon_step`, and the
  step from it to the first column (-180) is the regular step. Use `wrap_longitude()` to bring any longitude
  into `[-180, 180)`.
- **Time:** `numpy.datetime64[ns]` in UTC. `times(start, end)` converts time-zone-aware datetimes to UTC.

## Weights and areas

- `lat_weights()` returns `cos(lat)`, the weights for area-weighted statistics such as the relative RMS in the
  consistency checks.
- `cell_areas_km2()` returns the surface area of each horizontal cell on a sphere of radius 6371 km. Each point
  owns the band from half a step below to half a step above it, so the areas add up to the whole sphere.

## Size and memory estimates per epoch

One variable, one epoch, from `GridSpec.voxel_count()` and `GridSpec.nbytes()` (the tests in
`backend/tests/test_grid.py` check these numbers):

| Grid | Shape (lat, lon, alt) | Voxels per epoch | float32 | 8-bit quantized | float32 per day (96 epochs) |
|---|---|---|---|---|---|
| 2.5 x 5 deg | 73 x 72 x 93 | 488,808 | 1.96 MB | 0.49 MB | 188 MB |
| 1 x 1 deg | 181 x 360 x 93 | 6,059,880 | 24.2 MB | 6.1 MB | 2.33 GB |

The per-day column shows why volumes are quantized, chunked and loaded per epoch for the web client (S4 web
export) rather than kept in memory for a whole event.

## Configuration

A grid can be built from a config mapping; missing keys keep their defaults and unknown keys raise an error:

```python
from ionolander.processing.grid import GridSpec

grid = GridSpec.from_dict({"lat_step": 1, "lon_step": 1, "time_step_minutes": 5})
grid.summary()   # shape, voxel count and memory estimates
grid.to_dict()   # plain values, e.g. for dataset attributes
```

Invalid settings (non-positive steps, a step that does not divide the range into whole steps) raise
`ValueError` when the `GridSpec` is created.
