// Types for harness.js, so TypeScript clients (frontend/src/bench.ts) can import it unchanged.

export const SCHEMA_VERSION: number

export interface BenchCamera {
  azimuthDeg: number
  elevationDeg: number
  distance: number
}

export interface Stats {
  mean: number
  median: number
  p95: number
  p99: number
  min: number
  max: number
}

export interface BenchResult {
  schemaVersion: number
  label: string
  measuredAt: string
  timeToFirstImageMs: number
  frames: number
  warmupFrames: number
  fpsMean: number
  fpsMin: number
  frameIntervalMs: Stats
  renderMs: Stats
  environment: Record<string, unknown>
  page: Record<string, unknown>
}

export function cameraPath(i: number, frames: number): BenchCamera
export function summarize(values: number[]): Stats
export function collectEnvironment(gl?: WebGLRenderingContext | WebGL2RenderingContext | null): {
  userAgent: string
  devicePixelRatio: number
  gpu: string
}
export function runBenchmark(o: {
  label: string
  renderFrame: () => void
  setCamera: (cam: BenchCamera) => void
  finishFrame: () => Promise<void> | void
  startTime?: number
  frames?: number
  warmupFrames?: number
  environment?: Record<string, unknown>
  page?: Record<string, unknown>
  now?: () => number
  nextFrame?: () => Promise<void>
}): Promise<BenchResult>
