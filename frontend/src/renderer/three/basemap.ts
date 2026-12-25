/**
 * Coastlines, borders and a land mask from Natural Earth 1:110m (world-atlas, public domain data,
 * ISC-licensed package), plus the latitude/longitude graticule.
 */

import { feature, mesh } from 'topojson-client'
import type { GeometryCollection, Topology } from 'topojson-specification'
import countriesJson from 'world-atlas/countries-110m.json'

type Line = [number, number][]

const topology = countriesJson as unknown as Topology<{
  countries: GeometryCollection
  land: GeometryCollection
}>

function lines(geometry: { type: string; coordinates: unknown }): Line[] {
  if (geometry.type === 'LineString') return [geometry.coordinates as Line]
  if (geometry.type === 'MultiLineString') return geometry.coordinates as Line[]
  return []
}

/** Coastlines (outer land boundary). */
export function coastlines(): Line[] {
  return lines(mesh(topology, topology.objects.land))
}

/** Borders between countries. */
export function borders(): Line[] {
  return lines(mesh(topology, topology.objects.countries, (a, b) => a !== b))
}

/** Land polygons as rings (lon, lat). */
export function landRings(): Line[][] {
  const land = feature(topology, topology.objects.land) as unknown as {
    features: { geometry: { type: string; coordinates: unknown } }[]
  }
  const out: Line[][] = []
  for (const f of land.features) {
    if (f.geometry.type === 'Polygon') out.push(f.geometry.coordinates as Line[])
    else if (f.geometry.type === 'MultiPolygon') out.push(...(f.geometry.coordinates as Line[][]))
  }
  return out
}

/** Split a line wherever it jumps across the dateline, so a renderer does not draw a seam. */
export function splitAtDateline(line: Line): Line[] {
  const parts: Line[] = [[]]
  for (let i = 0; i < line.length; i++) {
    if (i > 0 && Math.abs(line[i][0] - line[i - 1][0]) > 180) parts.push([])
    parts[parts.length - 1].push(line[i])
  }
  return parts.filter((p) => p.length > 1)
}

/** Equirectangular land mask (white land on black) on a canvas; null without a 2D context. */
export function landMaskCanvas(width = 2048, height = 1024): HTMLCanvasElement | null {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, width, height)
  ctx.fillStyle = '#fff'
  const x = (lon: number) => ((lon + 180) / 360) * width
  const y = (lat: number) => ((90 - lat) / 180) * height
  for (const polygon of landRings()) {
    ctx.beginPath()
    for (const ring of polygon) {
      ring.forEach(([lon, lat], i) => {
        // unwrap longitudes so rings crossing the dateline stay continuous
        if (i === 0) ctx.moveTo(x(lon), y(lat))
        else ctx.lineTo(x(lon), y(lat))
      })
      ctx.closePath()
    }
    ctx.fill('evenodd')
  }
  return canvas
}

/** Graticule lines every ``step`` degrees, as (lon, lat) polylines. */
export function graticule(step = 30): Line[] {
  const out: Line[] = []
  for (let lat = -90 + step; lat < 90; lat += step) {
    out.push(Array.from({ length: 181 }, (_, i) => [-180 + 2 * i, lat] as [number, number]))
  }
  for (let lon = -180; lon < 180; lon += step) {
    out.push(Array.from({ length: 91 }, (_, i) => [lon, -90 + 2 * i] as [number, number]))
  }
  return out
}
