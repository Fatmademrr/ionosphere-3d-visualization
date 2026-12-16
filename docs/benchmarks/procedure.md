# Prototype benchmark procedure (C5)

Goal: every client prototype (C2 CesiumJS, C3 Three.js, C4 Unity WebGL) is measured the same way so the numbers in
`docs/decisions/client-technology.md` can be reproduced by any team member.

## 1. Fixed inputs
- Volume: `python tools/bench/make_synthetic_volume.py --size 128 --out volume-128` (deterministic; compare the SHA-256 in `volume-128.json` with the value recorded in the results).
- Camera: fixed orbit from `tools/bench/harness.js` `cameraPath` (20° elevation, 3 Earth radii, one full turn in 600 frames).
- Transfer function: the same preset in all prototypes (record its name in `page`).
- Canvas: 1920x1080 CSS pixels, devicePixelRatio 1 (use a 1920x1080 window or device emulation).

## 2. Environment (record all of it)
Hardware (CPU, GPU, RAM), OS, browser name and version, power mode (plugged in, high performance), other apps closed,
browser extensions disabled (use a clean profile). The harness records user agent and GPU string automatically.
Minimum two machines: one with a discrete GPU and one integrated-GPU laptop.

## 3. Procedure
1. `npm run build` the prototype in production mode and serve `dist/` statically (no dev server).
2. Open the page in a fresh incognito window with the cache cleared and DevTools closed.
3. Call `runBenchmark({...})` from `tools/bench/harness.js` (60 warm-up frames, 600 measured frames). It reports mean/min FPS, frame interval percentiles, render time and time to first image.
4. Download the JSON to `docs/benchmarks/results/<prototype>-<machine>-<n>.json`. Repeat 5 times, restarting the browser between runs.
5. Build size: `python tools/bench/measure_build.py dist --label <prototype> --out docs/benchmarks/results/build-<prototype>.json`.
6. Table: `python tools/bench/summarize.py docs/benchmarks/results` (median over runs) and paste it into the results section of `docs/decisions/client-technology.md`.

### Product client (Three.js)
The IONOLANDER client wires the harness in already: build it (`cd frontend && npm run build`), start
`ionolander serve`, and open `http://127.0.0.1:8000/?bench#d=<dataset id>&t=<epoch>&l=vtec.volume.slice.coast.grid.night`
in a 1920x1080 window. Once the data is on screen the page stops its own render loop and mouse input, runs the
harness on the real renderer (`renderFrame` = one full frame, `finishFrame` = one-pixel read-back), shows the result
and downloads `threejs-ionolander-<time>.json`. `&frames=200` shortens a run for quick comparisons; keep the default
600 for recorded results. Reload the page to get back to normal use.

## 4. Pass/fail reading
Target is at least 30 FPS mean on the integrated-GPU machine and at least 60 on the discrete one; time to first image under 5 s
on a cached volume. Record "n/a" and the reason when a prototype cannot run a metric; never leave a cell silently blank.

## 5. Reproducibility check
A second member repeats one prototype on their own machine from this document alone. Medians within about 15 % of the original count as reproduced; otherwise note the difference and investigate before deciding (C6).
