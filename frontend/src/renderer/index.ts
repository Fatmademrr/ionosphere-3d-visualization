/** The renderer the app uses; the only module that names a concrete globe implementation. */

import type { IonosphereRenderer } from './GlobeRenderer'

export type { IonosphereRenderer, RayPath, RenderOptions, CameraState } from './GlobeRenderer'

/** Load the Three.js renderer lazily (keeps it out of the first bundle and out of unit tests). */
export async function createRenderer(): Promise<IonosphereRenderer> {
  const { ThreeGlobe } = await import('./three/ThreeGlobe')
  return new ThreeGlobe()
}

export async function canRender3d(): Promise<boolean> {
  const { webgl2Available } = await import('./three/ThreeGlobe')
  return webgl2Available()
}
