/**
 * The view state that a shared link reproduces: dataset, epoch, layers, map variable, station and
 * camera. It is encoded in the URL hash (``#d=...&t=12&...``), so a link opens the same view.
 */

import type { MapVar } from '../api/types'
import type { Lang } from '../i18n/strings'

export interface Layers {
  vtec: boolean
  volume: boolean
  slice: boolean
  delta: boolean
  modelHatch: boolean
  coast: boolean
  grid: boolean
  night: boolean
  station: boolean
}

export interface ViewState {
  dataset: string | null
  epoch: number
  variable: MapVar
  deltaMode: 'abs' | 'pct'
  layers: Layers
  vtecOpacity: number
  volumeOpacity: number
  logLo: number
  logHi: number
  sliceKm: number
  exaggeration: number
  view: '3d' | '2d'
  station: { lat: number; lon: number } | null
  camera: { lat: number; lon: number; dist: number } | null
  lang: Lang
}

export const DEFAULT_LAYERS: Layers = {
  vtec: true,
  volume: false,
  slice: false,
  delta: false,
  modelHatch: true,
  coast: true,
  grid: true,
  night: true,
  station: true,
}

export function defaultState(lang: Lang): ViewState {
  return {
    dataset: null,
    epoch: 0,
    variable: 'vtec_volume',
    deltaMode: 'abs',
    layers: { ...DEFAULT_LAYERS },
    vtecOpacity: 0.85,
    volumeOpacity: 0.6,
    logLo: 11.0,
    logHi: 12.6,
    sliceKm: 350,
    exaggeration: 4,
    view: '3d',
    station: null,
    camera: null,
    lang,
  }
}

const LAYER_KEYS = Object.keys(DEFAULT_LAYERS) as (keyof Layers)[]
const VARIABLES: MapVar[] = [
  'vtec',
  'vtec_volume',
  'vtec_sigma',
  'vtec_model',
  'hmf2',
  'nmf2',
  'fof2',
  'flag',
]

const round = (v: number, d: number) => Number(v.toFixed(d))

export function encodeHash(s: ViewState): string {
  const p = new URLSearchParams()
  if (s.dataset) p.set('d', s.dataset)
  p.set('t', String(s.epoch))
  p.set('v', s.variable)
  p.set('l', LAYER_KEYS.filter((k) => s.layers[k]).join('.'))
  if (s.layers.delta) p.set('dm', s.deltaMode)
  p.set('ex', String(s.exaggeration))
  p.set('ne', `${s.logLo},${s.logHi}`)
  if (s.layers.slice) p.set('sk', String(s.sliceKm))
  if (s.view === '2d') p.set('view', '2d')
  if (s.station) p.set('st', `${round(s.station.lat, 2)},${round(s.station.lon, 2)}`)
  if (s.camera)
    p.set('cam', `${round(s.camera.lat, 1)},${round(s.camera.lon, 1)},${round(s.camera.dist, 2)}`)
  p.set('lang', s.lang)
  return '#' + p.toString()
}

function numbers(value: string | null, count: number): number[] | null {
  if (!value) return null
  const parts = value.split(',').map(Number)
  return parts.length === count && parts.every(Number.isFinite) ? parts : null
}

/** Apply a hash to a base state; unknown or malformed fields keep the base value. */
export function decodeHash(hash: string, base: ViewState): ViewState {
  const p = new URLSearchParams(hash.replace(/^#/, ''))
  const s: ViewState = { ...base, layers: { ...base.layers } }
  const d = p.get('d')
  if (d) s.dataset = d
  const t = Number(p.get('t'))
  if (p.has('t') && Number.isInteger(t) && t >= 0) s.epoch = t
  const v = p.get('v') as MapVar | null
  if (v && VARIABLES.includes(v)) s.variable = v
  if (p.has('l')) {
    const on = new Set((p.get('l') ?? '').split('.'))
    for (const k of LAYER_KEYS) s.layers[k] = on.has(k)
  }
  const dm = p.get('dm')
  if (dm === 'abs' || dm === 'pct') s.deltaMode = dm
  const ex = Number(p.get('ex'))
  if (p.has('ex') && ex >= 1 && ex <= 10) s.exaggeration = ex
  const ne = numbers(p.get('ne'), 2)
  if (ne && ne[0] < ne[1] && ne[0] >= 8 && ne[1] <= 13) [s.logLo, s.logHi] = ne
  const sk = Number(p.get('sk'))
  if (p.has('sk') && sk >= 80 && sk <= 1000) s.sliceKm = sk
  if (p.get('view') === '2d') s.view = '2d'
  const st = numbers(p.get('st'), 2)
  if (st && Math.abs(st[0]) <= 90) s.station = { lat: st[0], lon: st[1] }
  const cam = numbers(p.get('cam'), 3)
  if (cam) s.camera = { lat: cam[0], lon: cam[1], dist: cam[2] }
  const lang = p.get('lang')
  if (lang === 'en' || lang === 'tr') s.lang = lang
  return s
}
