/**
 * Library-neutral contract for the 3D view.
 *
 * Nothing outside `src/renderer/` imports a globe library: the app talks to these interfaces, and
 * `createRenderer()` in `renderer/index.ts` picks the implementation (Three.js + WebGL 2 today,
 * see docs/decisions for why not CesiumJS). Swapping libraries only touches this folder.
 */

import type { MapField, VolumeField } from '../api/types'
import type { Layers } from '../state/viewState'

export interface GlobeRenderer {
  /** Attach to the container element and start rendering. */
  mount(container: HTMLElement): void
  /** Resize the drawing surface, e.g. on window resize. */
  resize(width: number, height: number): void
  /** Release GPU resources and detach from the DOM. */
  dispose(): void
}

export type GlobeRendererFactory = () => GlobeRenderer

export interface RenderOptions {
  layers: Layers
  vtecOpacity: number
  volumeOpacity: number
  /** log10(Ne) mapped to the ends of the volume colour scale */
  logLo: number
  logHi: number
  sliceKm: number
  exaggeration: number
  /** colour scale and value range of the 2D field */
  scale: 'blue' | 'diverging'
  range: [number, number]
}

export interface RayPath {
  points: { lat: number; lon: number; h: number }[]
  /** colour position in [0, 1] (slant TEC on the sky-map scale), or null for a neutral ray */
  t: number | null
}

export interface CameraState {
  lat: number
  lon: number
  dist: number
}

export type PointCallback = (point: { lat: number; lon: number } | null) => void

/** What the app needs from a 3D ionosphere renderer. */
export interface IonosphereRenderer extends GlobeRenderer {
  setMap(field: MapField | null, flags: MapField | null): void
  setVolume(volume: VolumeField | null): void
  setOptions(options: RenderOptions): void
  setTime(date: Date): void
  setStation(station: { lat: number; lon: number } | null, rays: RayPath[]): void
  onHover(callback: PointCallback): void
  onPick(callback: PointCallback): void
  flyTo(lat: number, lon: number, dist?: number): void
  zoom(factor: number): void
  resetView(): void
  setAutoRotate(on: boolean): void
  getCamera(): CameraState
  setCamera(camera: CameraState): void
  onCameraChange(callback: (camera: CameraState) => void): void
  /** PNG data URL of the current frame. */
  snapshot(): string
  /**
   * Hand the frame loop to a benchmark: stops the internal loop and mouse input and returns the
   * hooks `tools/bench/harness.js` drives (docs/benchmarks/procedure.md).
   */
  benchmark(): BenchmarkHooks
}

/** Camera and frame hooks for the shared benchmark harness. */
export interface BenchmarkHooks {
  setCamera(cam: { azimuthDeg: number; elevationDeg: number; distance: number }): void
  renderFrame(): void
  /** Blocks until the GPU has finished the frame (one-pixel read-back). */
  finishFrame(): void
  gl: WebGL2RenderingContext | null
}
