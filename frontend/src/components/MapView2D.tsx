import { useEffect, useMemo, useRef } from 'react'
import type { MapField } from '../api/types'
import { blueScale, divergingScale, normalize } from '../lib/colormap'
import { subsolarPoint } from '../lib/geo'
import { coastlines, graticule, splitAtDateline } from '../renderer/three/basemap'
import type { Layers } from '../state/viewState'

interface Props {
  field: MapField | null
  flags: MapField | null
  scale: 'blue' | 'diverging'
  range: [number, number]
  opacity: number
  layers: Layers
  time: Date | null
  station: { lat: number; lon: number } | null
  onHover: (p: { lat: number; lon: number } | null) => void
  onPick: (p: { lat: number; lon: number }) => void
}

/** Equirectangular map: the same field, colours and overlays as the globe, drawn on a canvas. */
export function MapView2D({
  field,
  flags,
  scale,
  range,
  opacity,
  layers,
  time,
  station,
  onHover,
  onPick,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const coast = useMemo(() => coastlines().flatMap(splitAtDateline), [])
  const grid = useMemo(() => graticule(30).flatMap(splitAtDateline), [])

  useEffect(() => {
    const canvas = canvasRef.current
    const wrap = wrapRef.current
    if (!canvas || !wrap) return
    const draw = () => {
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      const ratio = window.devicePixelRatio || 1
      const avail = wrap.getBoundingClientRect()
      const width = Math.max(200, Math.min(avail.width, avail.height * 2))
      const height = width / 2
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
      canvas.style.width = `${width}px`
      canvas.style.height = `${height}px`
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      const x = (lon: number) => ((lon + 180) / 360) * width
      const y = (lat: number) => ((90 - lat) / 180) * height

      ctx.fillStyle = '#05080f'
      ctx.fillRect(0, 0, width, height)

      if (field && layers.vtec) {
        const [nlat, nlon] = field.shape
        const img = new ImageData(nlon, nlat)
        const lut = scale === 'diverging' ? divergingScale.lut : blueScale.lut
        for (let i = 0; i < nlat; i++) {
          for (let j = 0; j < nlon; j++) {
            const v = field.values[i * nlon + j]
            const row = nlat - 1 - i // north up
            const k = (row * nlon + j) * 4
            if (!Number.isFinite(v)) continue
            const t = Math.min(1, Math.max(0, normalize(v, range[0], range[1])))
            const c = Math.round(t * 255) * 4
            img.data.set([lut[c], lut[c + 1], lut[c + 2], Math.round(255 * opacity)], k)
          }
        }
        const off = document.createElement('canvas')
        off.width = nlon
        off.height = nlat
        off.getContext('2d')?.putImageData(img, 0, 0)
        ctx.imageSmoothingEnabled = true
        // cell centres: lon0 .. lon0 + (nlon-1) dlon, lat -90 .. 90
        const lon0 = field.lon.start - field.lon.step / 2
        const latTop = field.lat.start + field.lat.step * (nlat - 1) + field.lat.step / 2
        ctx.drawImage(
          off,
          x(lon0),
          y(Math.min(90, latTop)),
          (nlon * field.lon.step * width) / 360,
          (nlat * field.lat.step * height) / 180,
        )

        if (flags && layers.modelHatch && flags.shape[0] === nlat && flags.shape[1] === nlon) {
          ctx.save()
          ctx.strokeStyle = 'rgba(5, 8, 15, 0.55)'
          ctx.lineWidth = 1
          const cw = (field.lon.step / 360) * width
          const ch = (field.lat.step / 180) * height
          for (let i = 0; i < nlat; i++) {
            for (let j = 0; j < nlon; j++) {
              if (!((flags.values[i * nlon + j] & 8) > 0)) continue
              const cx = x(field.lon.start + j * field.lon.step) - cw / 2
              const cy = y(field.lat.start + i * field.lat.step) - ch / 2
              ctx.beginPath()
              ctx.moveTo(cx, cy + ch)
              ctx.lineTo(cx + cw, cy)
              ctx.stroke()
            }
          }
          ctx.restore()
        }
      }

      if (layers.night && time) {
        const sun = subsolarPoint(time)
        const dec = (sun.lat * Math.PI) / 180
        ctx.fillStyle = 'rgba(0, 0, 0, 0.35)'
        ctx.beginPath()
        const nightPole = dec >= 0 ? -90 : 90
        ctx.moveTo(0, y(nightPole))
        for (let lon = -180; lon <= 180; lon += 2) {
          const h = ((lon - sun.lon) * Math.PI) / 180
          const lat = (Math.atan(-Math.cos(h) / Math.tan(dec || 1e-6)) * 180) / Math.PI
          ctx.lineTo(x(lon), y(lat))
        }
        ctx.lineTo(width, y(nightPole))
        ctx.closePath()
        ctx.fill()
      }

      const stroke = (lines: [number, number][][], color: string, w: number) => {
        ctx.strokeStyle = color
        ctx.lineWidth = w
        ctx.beginPath()
        for (const line of lines) {
          line.forEach(([lon, lat], i) =>
            i ? ctx.lineTo(x(lon), y(lat)) : ctx.moveTo(x(lon), y(lat)),
          )
        }
        ctx.stroke()
      }
      if (layers.grid) stroke(grid, 'rgba(138, 160, 184, 0.18)', 1)
      if (layers.coast) stroke(coast, 'rgba(95, 182, 230, 0.8)', 0.8)
      if (station && layers.station) {
        ctx.fillStyle = '#fff'
        ctx.strokeStyle = '#338ced'
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.arc(x(station.lon), y(station.lat), 5, 0, Math.PI * 2)
        ctx.fill()
        ctx.stroke()
      }
    }
    draw()
    const observer = new ResizeObserver(draw)
    observer.observe(wrap)
    return () => observer.disconnect()
  }, [field, flags, scale, range, opacity, layers, time, station, coast, grid])

  const toLatLon = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    const lon = ((event.clientX - rect.left) / rect.width) * 360 - 180
    const lat = 90 - ((event.clientY - rect.top) / rect.height) * 180
    return { lat: Math.max(-90, Math.min(90, lat)), lon: Math.max(-180, Math.min(180, lon)) }
  }

  return (
    <div ref={wrapRef} className="map2d" data-testid="map-2d">
      <canvas
        ref={canvasRef}
        onPointerMove={(e) => onHover(toLatLon(e))}
        onPointerLeave={() => onHover(null)}
        onClick={(e) => onPick(toLatLon(e as unknown as React.PointerEvent<HTMLCanvasElement>))}
      />
    </div>
  )
}

/** Snapshot of the 2D map as a PNG data URL. */
export function snapshot2d(container: HTMLElement | null): string {
  const canvas = container?.querySelector('.map2d canvas') as HTMLCanvasElement | null
  return canvas ? canvas.toDataURL('image/png') : ''
}
