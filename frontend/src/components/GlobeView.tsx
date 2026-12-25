import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { MapField, VolumeField } from '../api/types'
import {
  createRenderer,
  type CameraState,
  type IonosphereRenderer,
  type RayPath,
  type RenderOptions,
} from '../renderer'

interface Props {
  field: MapField | null
  flags: MapField | null
  volume: VolumeField | null
  options: RenderOptions
  time: Date | null
  station: { lat: number; lon: number } | null
  rays: RayPath[]
  initialCamera: CameraState | null
  onHover: (p: { lat: number; lon: number } | null) => void
  onPick: (p: { lat: number; lon: number }) => void
  onCamera: (c: CameraState) => void
  onReady: (renderer: IonosphereRenderer | null) => void
  onError: (message: string) => void
}

/** Hosts the 3D renderer and forwards data and options to it. */
export function GlobeView(props: Props) {
  const { field, flags, volume, options, time, station, rays } = props
  const hostRef = useRef<HTMLDivElement>(null)
  const [renderer, setRenderer] = useState<IonosphereRenderer | null>(null)
  const callbacks = useRef(props)
  useLayoutEffect(() => {
    callbacks.current = props
  })

  useEffect(() => {
    let disposed = false
    let instance: IonosphereRenderer | null = null
    let observer: ResizeObserver | null = null
    createRenderer()
      .then((r) => {
        if (disposed || !hostRef.current) return r.dispose()
        instance = r
        r.mount(hostRef.current)
        if (callbacks.current.initialCamera) r.setCamera(callbacks.current.initialCamera)
        r.onHover((p) => callbacks.current.onHover(p))
        r.onPick((p) => p && callbacks.current.onPick(p))
        r.onCameraChange((c) => callbacks.current.onCamera(c))
        observer = new ResizeObserver(([entry]) =>
          r.resize(entry.contentRect.width, entry.contentRect.height),
        )
        observer.observe(hostRef.current)
        setRenderer(r)
        callbacks.current.onReady(r)
      })
      .catch((err: unknown) =>
        callbacks.current.onError(err instanceof Error ? err.message : String(err)),
      )
    return () => {
      disposed = true
      observer?.disconnect()
      instance?.dispose()
      callbacks.current.onReady(null)
    }
  }, [])

  useEffect(() => renderer?.setMap(field, flags), [renderer, field, flags])
  useEffect(() => renderer?.setVolume(volume), [renderer, volume])
  useEffect(() => renderer?.setOptions(options), [renderer, options])
  useEffect(() => {
    if (time) renderer?.setTime(time)
  }, [renderer, time])
  useEffect(() => renderer?.setStation(station, rays), [renderer, station, rays])

  return <div ref={hostRef} className="globe-host" data-testid="globe" />
}
