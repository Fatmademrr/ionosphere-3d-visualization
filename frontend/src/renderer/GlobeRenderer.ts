/**
 * Library-neutral contract for the 3D view.
 *
 * The globe technology (CesiumJS preferred, Three.js as fallback) is decided in S2 (issues C5/C6),
 * so nothing outside `src/renderer/` may import Cesium or Three.js. A concrete renderer implements
 * this interface and is created by a factory that the app selects; swapping libraries then only
 * touches this folder.
 *
 * TODO(F/G issues): extend with volume upload, time-step selection and picking once the API
 * contract (F1) and volume format (E6) are fixed.
 */
export interface GlobeRenderer {
  /** Attach to the container element and start rendering. */
  mount(container: HTMLElement): void
  /** Resize the drawing surface, e.g. on window resize. */
  resize(width: number, height: number): void
  /** Release GPU resources and detach from the DOM. */
  dispose(): void
}

export type GlobeRendererFactory = () => GlobeRenderer
