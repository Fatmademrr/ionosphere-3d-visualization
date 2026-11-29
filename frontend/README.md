# IONOLANDER frontend

Browser client for the web-based 3D/4D ionosphere visualization (Vite + React + TypeScript, strict).

## Commands

| Command                           | Purpose                                          |
| --------------------------------- | ------------------------------------------------ |
| `npm install`                     | Install dependencies                             |
| `npm run dev`                     | Start the dev server (http://localhost:5173)     |
| `npm run build`                   | Type-check and build for production into `dist/` |
| `npm test`                        | Run unit tests once (Vitest + Testing Library)   |
| `npm run lint`                    | ESLint                                           |
| `npm run typecheck`               | TypeScript project check without emitting        |
| `npm run format` / `format:check` | Prettier write / check                           |

Node 20 or newer is required (CI uses Node 22).

## Configuration

Copy `.env.example` to `.env.local`. `VITE_API_BASE_URL` points to the REST API (default `http://localhost:8000`).

## Structure

- `src/config.ts` reads environment configuration.
- `src/renderer/` is the only place allowed to depend on a globe library. `GlobeRenderer` is a neutral interface;
  the CesiumJS / Three.js decision (issues C5, C6) therefore does not restructure the project.
- `src/test/setup.ts` registers jest-dom matchers.
