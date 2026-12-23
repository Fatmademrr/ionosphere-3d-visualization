# IONOLANDER frontend

Browser client for the web-based 3D/4D ionosphere visualization: a dark "command centre" around a
Three.js globe with the merged VTEC map, a ray-marched 3D electron-density volume, an altitude slice,
storm-minus-quiet difference maps, a station sky map and an event timeline (Vite + React 19 +
TypeScript, strict).

## Run it

The client talks to the IONOLANDER API (`ionolander serve`, see the [backend README](../backend/README.md)).

```bash
# terminal 1: the API on http://127.0.0.1:8000 (build a demo dataset first if none exists)
ionolander demo --all --grid 2.5x5
ionolander serve

# terminal 2: the client with hot reload on http://localhost:5173
cd frontend
npm install
npm run dev
```

`npm run dev` and `npm run preview` proxy `/api` to `http://127.0.0.1:8000`; set `IONOLANDER_API` to
proxy elsewhere (`IONOLANDER_API=http://127.0.0.1:8765 npm run dev`).

For a single process, build once and let the API serve the client: after `npm run build`,
`ionolander serve` serves `frontend/dist` at http://127.0.0.1:8000/ (override the folder with
`IONOLANDER_FRONTEND_DIST`).

## Commands

| Command                           | Purpose                                          |
| --------------------------------- | ------------------------------------------------ |
| `npm install`                     | Install dependencies                             |
| `npm run dev`                     | Dev server with `/api` proxy (port 5173)         |
| `npm run build`                   | Type-check and build for production into `dist/` |
| `npm run preview`                 | Serve `dist/` with the same proxy (port 4173)    |
| `npm test`                        | Unit tests once (Vitest + Testing Library)       |
| `npm run lint`                    | ESLint                                           |
| `npm run typecheck`               | TypeScript project check without emitting        |
| `npm run format` / `format:check` | Prettier write / check                           |

Node 20 or newer is required (CI uses Node 22). The 3D view needs WebGL 2 (current Chrome, Edge,
Firefox, Safari 15+); without it the client opens in the 2D map view and says why.

## Configuration

Copy `.env.example` to `.env.local`. `VITE_API_BASE_URL` is empty by default, meaning "same origin"
(the proxy, or the API serving the client). Set it only when the API runs on another origin, and then
list the client's origin in the API's `IONOLANDER_CORS_ORIGINS`.

### Static data mode

`npm run build:static` (or `npm run dev:static`) uses `.env.static`, which sets `VITE_DATA_MODE=static`.
In this mode `src/api/staticApi.ts` answers every call from the files in `public/static-data/`
written by `tools/static/export_static.py` (`scripts/build-static.sh` runs both steps), and the build
uses relative asset paths so it works from any sub-path. Building new demo data from the client is
disabled in this mode.

## What is on screen

| Area          | Contents                                                                                                                                                                                                    |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Top bar       | dataset picker (event, observed or demo, grid), UTC clock of the shown epoch, Kp with storm level, Dst, F10.7, 3D/2D, PNG and CSV export, share link, TR/EN, compute device of the backend                  |
| Layers (left) | VTEC map, Δ vs quiet day (TECU or %), 3D electron density (log₁₀ Ne range, opacity, vertical exaggeration), altitude slice, model-filled cells (hatched), station and sky, day/night, coastlines, graticule |
| Globe         | drag to rotate, wheel to zoom, click to select a location; the pad zooms, resets, spins and flies to preset places                                                                                          |
| Info (right)  | readout at the selected location (VTEC, σ, hmF2, NmF2, foF2, sources), Ne(h) profile, VTEC time series per source with the quiet-day reference, sky map of slant TEC, dataset provenance                    |
| Timeline      | Kp as 3-hour bars by storm level, area-mean VTEC, playhead, play/step/speed, scrubber                                                                                                                       |
| Ticker        | the event's daily indices and notes from `data/events.yaml`                                                                                                                                                 |

Every chart has a "Show table" view. The URL hash holds the whole view (dataset, epoch, layers, variable,
ranges, station, camera, language), so "Share link" copies a link that reopens the same view.

## Benchmark

Add `?bench` to the URL (before the `#`) to run the shared C5 harness on this client: once the data is on
screen it measures 600 frames on a fixed orbit and downloads the result JSON. On an Apple M2 at 1920x1080 the
full scene (volume, slice and overlays) runs at the 60 FPS display cap; see
[client-technology.md](../docs/decisions/client-technology.md) and the
[procedure](../docs/benchmarks/procedure.md).

## Structure

- `src/api/`: typed REST client (`client.ts`) and response types (`types.ts`); binary volumes and maps
  are parsed from their headers.
- `src/renderer/`: the only code that depends on a graphics library. `GlobeRenderer.ts` defines the
  neutral `IonosphereRenderer` contract; `three/` implements it with Three.js (decision:
  [ADR-0001](../docs/decisions/ADR-0001-client-technology.md)). The volume is a WebGL 2 3D texture
  (8-bit log₁₀ Ne) ray-marched in `three/shaders.ts` inside a spherical shell; the VTEC and difference
  maps are float textures sampled bilinearly on a shell just above the ground.
- `src/components/`: the shell (`Chrome.tsx`, `LayerRail.tsx`, `InfoRail.tsx`, `Timeline.tsx`), the
  2D map (`MapView2D.tsx`) and SVG charts (`charts/`).
- `src/lib/`: colour scales (`colormap.ts`), geometry (`geo.ts`), number and time formatting.
- `src/state/viewState.ts`: view state and its URL-hash encoding.
- `src/i18n/`: English and Turkish strings.

## Colour rules

The panels are light space-grey, while the globe sits in dark navy space. Magnitudes get lighter as they
grow, so low values recede into the night-blue globe: VTEC uses viridis (violet–teal–yellow) and Ne uses
inferno (black–crimson–orange–pale yellow). Both are perceptually uniform and colour-blind safe, and they
never look alike when both are on. The VTEC map is drawn on a shell slightly above the ground. Low values
there are more transparent, so the layer floats between the globe and the 3D electron-density volume.
Differences use a blue–dark neutral–red diverging scale centred on zero, and Kp uses the status colours,
always next to a text label. Line series follow a fixed categorical order chosen for the light panels; the
quiet-day reference is a dashed line in the secondary text colour.

Layout: the globe fills the screen. A dock on the left edge opens the layer drawer and the dataset card.
The location card opens when a point is picked. The time capsule at the bottom expands to the Kp / VTEC
chart, and colour legends float at the lower left while the layer drawer is closed.
