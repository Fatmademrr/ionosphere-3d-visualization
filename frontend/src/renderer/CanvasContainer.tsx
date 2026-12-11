import { useEffect, useRef } from 'react'
import type { GlobeRendererFactory } from './GlobeRenderer'

interface CanvasContainerProps {
  /** Optional renderer factory. Without one the container stays empty (placeholder mode). */
  createRenderer?: GlobeRendererFactory
}

/** Full-screen host element for the 3D view. */
export function CanvasContainer({ createRenderer }: CanvasContainerProps) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const element = ref.current
    if (!element || !createRenderer) return
    const renderer = createRenderer()
    renderer.mount(element)
    const observer = new ResizeObserver(([entry]) => {
      if (entry) renderer.resize(entry.contentRect.width, entry.contentRect.height)
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
      renderer.dispose()
    }
  }, [createRenderer])

  return <div ref={ref} className="canvas-container" data-testid="canvas-container" />
}
