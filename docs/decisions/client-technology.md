# Client technology comparison (C5)

Status: **Three.js measured on the integrated-GPU machine; CesiumJS and Unity WebGL not measured** (their C2/C4
prototypes are owned by other team members and are not in this repository).
Procedure: [docs/benchmarks/procedure.md](../benchmarks/procedure.md). Tooling: `tools/bench/`.

## Results

Paste the output of `python tools/bench/summarize.py docs/benchmarks/results` here.

<!-- RESULTS-TABLE-START -->
| Prototype | Runs | FPS (mean) | FPS (min) | Time to first image (ms) | Build (MB) | Download gzip (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| threejs-ionolander | 3 | 59.9 | 43.9 | 372 | 1.0 | 0.3 |
| cesium | 0 | n/a (prototype not in the repository) | n/a | n/a | n/a | n/a |
| unity | 0 | n/a (prototype not in the repository) | n/a | n/a | n/a | n/a |
<!-- RESULTS-TABLE-END -->

`threejs-ionolander` is the product client itself (`frontend/`), not a throw-away prototype: open the built client with
`?bench` in the query string (for example `http://127.0.0.1:8000/?bench#d=<dataset>&l=vtec.volume.slice.coast.grid.night`)
and it runs `tools/bench/harness.js` on the real renderer once the data is on screen, then downloads the JSON. Raw
files: `docs/benchmarks/results/threejs-ionolander-m2-{1,2,3}.json`, `build-threejs-ionolander.json`.

The mean FPS is capped by the 60 Hz display; the render time per frame (draw calls plus a one-pixel read-back that
waits for the GPU) is the more telling number: median 12.7-14.2 ms over the three runs, p95 about 18 ms.

## Measurement environments

| Machine | GPU | OS | Browser | Canvas | Scene |
| --- | --- | --- | --- | --- | --- |
| MacBook, Apple M2 (integrated GPU) | Apple M2 via ANGLE Metal | macOS 26 (Darwin 25.6) | Chromium 159 (Playwright build, headed) | 1920x1080, devicePixelRatio 1 | storm-2024-05 observed, 2.5x5 grid, epoch 80; volume 93x73x72 (alt, lat, lon) uint8; layers VTEC map, 3D density, 350 km slice, model hatch, coastlines, graticule, night, station rays; vertical exaggeration 4 |

Deviations from the procedure, to be closed by the team: the scene is the product's real volume rather than the
128^3 synthetic one (`make_synthetic_volume.py`); three runs instead of five, with a page reload rather than a browser
restart between runs; no discrete-GPU machine yet.

## Observations

- Three.js: the first harness run of the full client gave **28.5 FPS** (render 33.6 ms), below the 30 FPS target,
  although the ray march already took 25 km physical steps sized to each ray's path through the shell instead of a
  fixed 192 steps. Almost all of the time was the volume (render 6.6 ms with it switched off). Ray-marching the
  volume into a half-resolution target and compositing it (a quarter of the rays, visually indistinguishable for a
  smooth haze) brought it to the 60 FPS display cap. Both changes are in `frontend/src/renderer/three/`. The
  diagnostic runs before the change are kept in `docs/benchmarks/results/threejs-ionolander-m2-diag-*.json`
  (full resolution: 28.5 FPS; without the slice: 28.6 FPS; without the volume: 60 FPS).
- Three.js: globe, coordinates, coastlines, day/night and time handling had to be written by hand (about 1,200 lines
  in `frontend/src/renderer/three/` and `frontend/src/lib/geo.ts`), as the ADR predicted.
- CesiumJS, Unity WebGL: TODO(C2, C4) owners' notes.

## Weighting (C6)

Scores live in [client-technology-scores.json](client-technology-scores.json); run
`python tools/bench/score.py docs/decisions/client-technology-scores.json`. Scale 0-5. `null` = awaiting C5 measurements.

| Criterion | Weight | Why |
| --- | --- | --- |
| Rendering performance | 0.25 | The product is an interactive 3D/4D view; low FPS makes it unusable (measured in C5). |
| Volume rendering support | 0.20 | Ray-marched electron density is the core feature, not a nice-to-have. |
| Geospatial fit | 0.15 | Globe, coordinate systems, map overlays and time dynamics. |
| Team familiarity | 0.15 | Three students, one semester: learning cost directly hits delivery. |
| Bundle size and load | 0.10 | Web delivery to users on ordinary connections (C5 build size, time to first image). |
| Maintenance and ecosystem | 0.10 | Releases, docs and community over the project and after handover. |
| Accessibility and testability | 0.05 | Keyboard/screen-reader fallbacks and automated tests (see S10+S11). |

Initial result: Three.js 3.69, CesiumJS 3.46, Unity WebGL 2.77 (provisional, two criteria unmeasured).

Qualitative scores (volume support, geospatial fit, familiarity, ecosystem, accessibility) are initial judgements by the
author and must be reviewed by the team; measured criteria stay `null` until C5 results exist.
