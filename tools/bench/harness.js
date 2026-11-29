// Shared measurement harness for the client-technology prototypes (issue C5).
//
// Every prototype (CesiumJS, Three.js, Unity WebGL wrapper page) loads the same synthetic volume, calls
// runBenchmark() with the same options and downloads the resulting JSON. Framework-neutral ES module,
// no dependencies. The measurement procedure is docs/benchmarks/procedure.md.

export const SCHEMA_VERSION = 1;

/** Fixed orbit: one full turn in `frames` steps at constant elevation and distance. */
export function cameraPath(i, frames) {
  return {
    azimuthDeg: (360 * (i % frames)) / frames,
    elevationDeg: 20,
    distance: 3.0, // in Earth radii from the centre
  };
}

/** Summary statistics of an array of numbers (milliseconds). */
export function summarize(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
  const mean = values.reduce((s, v) => s + v, 0) / values.length;
  return { mean, median: at(0.5), p95: at(0.95), p99: at(0.99), min: sorted[0], max: sorted[sorted.length - 1] };
}

/** GPU/browser description for the results file. Pass the WebGL context if the prototype has one. */
export function collectEnvironment(gl) {
  const env = {
    userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : 'unknown',
    devicePixelRatio: typeof window !== 'undefined' ? window.devicePixelRatio : 1,
    gpu: 'unknown',
  };
  if (gl) {
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    if (info) env.gpu = gl.getParameter(info.UNMASKED_RENDERER_WEBGL);
  }
  return env;
}

const defaultNextFrame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));

/**
 * @param {object} o
 * @param {string} o.label                 prototype name, e.g. "cesium"
 * @param {() => void} o.renderFrame       issue the draw calls for the current camera
 * @param {(cam) => void} o.setCamera      apply {azimuthDeg, elevationDeg, distance}
 * @param {() => Promise<void>|void} o.finishFrame  block until the GPU has finished (gl.finish() or a 1-pixel readPixels)
 * @param {number} [o.startTime=0]         performance.now() reference for time-to-first-image (0 = navigation start)
 * @param {number} [o.frames=600]          measured frames (one orbit)
 * @param {number} [o.warmupFrames=60]     frames rendered and discarded first
 * @param {object} [o.environment]         from collectEnvironment()
 * @param {object} [o.page]                free-form: resolution, volume sha256, build id
 */
export async function runBenchmark(o) {
  const now = o.now ?? (() => performance.now());
  const nextFrame = o.nextFrame ?? defaultNextFrame;
  const frames = o.frames ?? 600;
  const warmup = o.warmupFrames ?? 60;
  const startTime = o.startTime ?? 0;

  o.setCamera(cameraPath(0, frames));
  o.renderFrame();
  await o.finishFrame();
  const timeToFirstImageMs = now() - startTime;

  for (let i = 0; i < warmup; i++) {
    await nextFrame();
    o.setCamera(cameraPath(i, frames));
    o.renderFrame();
    await o.finishFrame();
  }

  const frameIntervals = [];
  const gpuTimes = [];
  let previous = null;
  for (let i = 0; i < frames; i++) {
    await nextFrame();
    const t0 = now();
    if (previous !== null) frameIntervals.push(t0 - previous);
    previous = t0;
    o.setCamera(cameraPath(i, frames));
    o.renderFrame();
    await o.finishFrame();
    gpuTimes.push(now() - t0);
  }

  const interval = summarize(frameIntervals);
  return {
    schemaVersion: SCHEMA_VERSION,
    label: o.label,
    measuredAt: new Date().toISOString(),
    timeToFirstImageMs,
    frames,
    warmupFrames: warmup,
    fpsMean: 1000 / interval.mean,
    fpsMin: 1000 / interval.max,
    frameIntervalMs: interval,
    renderMs: summarize(gpuTimes),
    environment: o.environment ?? {},
    page: o.page ?? {},
  };
}
