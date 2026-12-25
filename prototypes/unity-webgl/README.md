# Prototype C: Unity WebGL (C4, #15)

Time-boxed prototype for the client technology comparison
([docs/decisions/client-technology.md](../../docs/decisions/client-technology.md)). It ray-marches the shared synthetic
128^3 volume around a globe in Unity and runs the C5 benchmark. It is not part of the product and may be discarded
once the comparison is closed.

## What it shows

- A plain globe with day/night shading and a 30° graticule (`Assets/Resources/Earth.shader`).
- The electron-density volume as a `Texture3D`, ray-marched in `Assets/Resources/VolumeRaymarch.shader`: 25 km steps
  (at most 192 per ray), vertical exaggeration 4, orange ramp over log10(Ne) 11-12.6, opacity 0.6. These values are the
  ones used by the Three.js client on the `ionolander-test` branch.
- The benchmark of [docs/benchmarks/procedure.md](../../docs/benchmarks/procedure.md): same camera path, warm-up, frame
  count and JSON fields as `tools/bench/harness.js`.

The scene is created from code by `Assets/Editor/BuildWebGL.cs`, so there is nothing to set up in the editor.

## Build

Needs Unity **6000.3.18f1** with the *Web Build Support* module and an activated Unity licence. Run from the repository root:

```bash
# 1. the benchmark volume (not committed; deterministic)
python tools/bench/make_synthetic_volume.py --size 128 --out prototypes/unity-webgl/Assets/StreamingAssets/volume-128

# 2. the WebGL build -> prototypes/unity-webgl/Build/WebGL (about 8 minutes the first time)
"<Unity editor folder>/Unity.exe" -batchmode -quit -projectPath prototypes/unity-webgl -buildTarget WebGL \
  -executeMethod Ionolander.Prototype.EditorTools.BuildWebGL.Build -logFile unity-build.log
```

Or open the folder in Unity Hub and choose **IONOLANDER > Build WebGL prototype**.

## Run

```bash
python -m http.server 8123 --bind 127.0.0.1 --directory prototypes/unity-webgl/Build/WebGL
```

- <http://127.0.0.1:8123/>: the globe turns.
- <http://127.0.0.1:8123/?bench>: runs the benchmark (60 + 600 frames) and downloads the result JSON. Keep the window
  visible; browsers stop drawing hidden pages.
- `?bench&frames=60`: quick check, not for the results table.

## Results

Median of five runs on 2026-12-23, output of `tools/bench/summarize.py`. Raw files:
`docs/benchmarks/results/unity-webgl-r5-5625u-{1..5}.json` and `build-unity-webgl.json`.

| Prototype | Runs | FPS (mean) | FPS (min) | Time to first image (ms) | Build (MB) | Download gzip (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| unity-webgl | 5 | 28.9 | 14.7 | 4661 | 18.3 | 5.1 |

Machine: laptop, AMD Ryzen 5 5625U with integrated Radeon graphics, 16 GB RAM, Windows 11, plugged in, "Balanced"
power plan, Microsoft Edge 159.0.4402.78 (ANGLE Direct3D 11), canvas 1920x1080, devicePixelRatio 1.

- The mean is just below the 30 FPS target for an integrated GPU; the five runs lie between 28.6 and 29.3 FPS.
- Time to first image is just under the 5 s target, served from localhost. A real network adds the 5.1 MB download. It
  includes Unity's splash screen, which was left at the editor default (on).
- The build size includes the 2.1 MB test volume.

Deviations from the procedure: a clean temporary browser profile, with the browser restarted for every run, instead of
an incognito window; Balanced instead of high-performance power mode; other apps were open; the browser was started and
read by a script over the DevTools protocol; no discrete-GPU machine.

## Limits of the comparison

- The volume is marched at full canvas resolution. The Three.js client marches at half resolution, which is a quarter
  of the rays, so the frame rates are not like for like. The published Three.js numbers
  also come from a different machine (Apple M2) and a different volume.
- The build is uncompressed; `measure_build.py` computes the gzip size. Unity's own compression needs server headers.
- `renderMs` covers the frame's script update up to `gl.finish()`. In Chromium that call does not reliably wait for the
  GPU, so use the frame interval, not `renderMs`, to judge the speed.

## Licence notes

Read in December 2026. This is our reading of the public pages, not legal advice.

- **Our own code** (C#, shaders, page template) is ours and can be published under the project's licence.
- **Unity itself** cannot be published in the repository: the editor, the runtime and the packages stay under Unity's terms.
  `Library/` and `Build/` are therefore git-ignored; only our sources, settings and package names are committed.
- **Plan**: Unity Personal is free under a revenue/funding limit, but Unity's pricing page describes it as for gaming and
  entertainment applications. Unity Student is free for verified students and allows educational, non-commercial work.
  Which plan fits a public scientific tool after graduation is open.
- **Public hosting** of the WebGL build ships Unity's runtime. We did not find a clear statement covering our case; ask
  Unity before deploying.
- **Consequence for an open-source project**: contributors can read and change our code, but need a proprietary editor
  and their own Unity licence to build it. Three.js (MIT) and CesiumJS (Apache-2.0) do not have this restriction.

Sources: [Editor Software Terms](https://unity.com/legal/editor-terms-of-service/software),
[Terms of Service](https://unity.com/legal/terms-of-service),
[Companion License](https://unity.com/legal/licenses/unity-companion-license),
[pricing updates](https://unity.com/pricing-updates), [Personal](https://unity.com/products/unity-personal),
[Student](https://unity.com/products/unity-student).
