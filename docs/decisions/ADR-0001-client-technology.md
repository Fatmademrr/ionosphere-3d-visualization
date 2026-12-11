# ADR-0001: Client rendering technology

- Status: **Provisional** (to be confirmed once C5 numbers exist; formal review at Term 1 review R1)
- Date: 2026-11-29
- Deciders: IONOLANDER team (owner of this draft: AB)

## Context
IONOLANDER must render an electron-density volume (time, lat, lon, altitude) on a globe in the browser, interactively.
Options prototyped in C2-C4: CesiumJS, Three.js, Unity WebGL. Evidence: [comparison and weights](client-technology.md),
[procedure](../benchmarks/procedure.md).

## Decision
**Provisional choice: Three.js**, with CesiumJS as the fallback. This follows the weighted matrix in
[client-technology.md](client-technology.md) (`python tools/bench/score.py ...`): 3.69 vs 3.46 for CesiumJS, 2.77 for Unity WebGL.
Caveats: only the qualitative criteria are scored so far, the Three.js/CesiumJS gap is small, and rendering performance and
build size are unmeasured (C5). The line below must be confirmed or overturned when the numbers exist.
> TODO(C5): rerun `score.py` with measured scores; if CesiumJS leads, swap choice and fallback in this ADR.

## Alternatives considered
- **CesiumJS**: ready-made globe, coordinates and time APIs (geospatial fit 5), but the volume must be injected into its render pipeline, which is less documented.
- **Unity WebGL**: strong rendering tooling, but large build, slow load, weak web accessibility and testing, low team familiarity.

## Consequences
- Positive: full control of the volume shader, small dependency, good team familiarity.
- Negative: globe, coordinate transforms, imagery and time controls must be built and verified by us.
- Neutral: the data pipeline (D-series) is independent of the client; only the volume export format is shared.

## Fallback
**CesiumJS.** Switch if the Three.js prototype (a) averages below 30 FPS on the integrated-GPU reference machine at 1920x1080, or
(b) the globe/coordinate layer takes longer than two weeks to reach parity with the C3 prototype. The shared volume format and
benchmark harness mean switching costs one client rewrite, not a data rewrite.

## Reversal conditions and review
Reviewed again at Term 1 review R1, and earlier if a trigger above fires or a blocking CesiumJS licence/API change appears.
