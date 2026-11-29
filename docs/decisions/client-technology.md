# Client technology comparison (C5)

Status: **procedure ready, numbers pending** (C2-C4 prototypes are owned by other team members).
Procedure: [docs/benchmarks/procedure.md](../benchmarks/procedure.md). Tooling: `tools/bench/`.

## Results

Paste the output of `python tools/bench/summarize.py docs/benchmarks/results` here.

<!-- RESULTS-TABLE-START -->
| Prototype | Runs | FPS (mean) | FPS (min) | Time to first image (ms) | Build (MB) | Download gzip (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| cesium | 0 | n/a | n/a | n/a | n/a | n/a |
| three | 0 | n/a | n/a | n/a | n/a | n/a |
| unity | 0 | n/a | n/a | n/a | n/a | n/a |
<!-- RESULTS-TABLE-END -->

## Measurement environments
TODO(C2-C4): fill per machine (CPU, GPU, RAM, OS, browser version).

## Observations
TODO(C2-C4): qualitative notes (integration effort, API fit, debugging experience).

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
