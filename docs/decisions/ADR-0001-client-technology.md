# ADR-0001: Client rendering technology

- Status: **Provisional** (to be confirmed once C5 numbers exist; formal review at Term 1 review R1)
- Date: 2026-11-29
- Deciders: IONOLANDER team (owner of this draft: AB)

## Context
IONOLANDER must render an electron-density volume (time, lat, lon, altitude) on a globe in the browser, interactively.
Options prototyped in C2-C4: CesiumJS, Three.js, Unity WebGL. Evidence: [comparison and weights](client-technology.md),
[procedure](../benchmarks/procedure.md).

## Decision
**Provisional choice: CesiumJS**, because the geospatial fit and time-dynamic features are weighted highest of the
qualitative criteria, with custom volume ray-marching added as a rendering primitive.
> TODO(C5): confirm or overturn this line with the weighted score. Replace "CesiumJS" everywhere if the scores say otherwise.

## Alternatives considered
- **Three.js**: best control over a custom volume shader and smallest cost to start, but globe, coordinates and time handling must be built.
- **Unity WebGL**: strong rendering tooling, but large build, slow load, weak web accessibility and testing, low team familiarity.

## Consequences
- Positive: ready-made globe, imagery and time APIs; less geospatial code to write and verify.
- Negative: volume rendering has to be injected into Cesium's render pipeline, which is less documented; larger dependency.
- Neutral: the data pipeline (D-series) is independent of the client; only the volume export format is shared.

## Fallback
**Three.js.** Switch if, in C5/C-series measurements, CesiumJS with the volume layer (a) averages below 30 FPS on the integrated-GPU
reference machine at 1920x1080, or (b) the volume layer cannot be integrated within two weeks of the Term 1 prototype work.
The shared volume format and harness make switching cost one client rewrite, not a data rewrite.

## Reversal conditions and review
Reviewed again at Term 1 review R1, and earlier if a trigger above fires or a blocking CesiumJS licence/API change appears.
