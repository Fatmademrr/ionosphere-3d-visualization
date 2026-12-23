/** Typed calls to the IONOLANDER REST API. All paths live under /api. */

import { config } from '../config'
import { ApiError } from './errors'
import { staticApi } from './staticApi'
import type {
  ComputeInfo,
  DatasetDetail,
  DatasetEntry,
  EventInfo,
  Health,
  MapField,
  MapInfo,
  MapVar,
  Profile,
  Series,
  SkyMap,
  Slant,
  Timeline,
  VolumeField,
} from './types'

export { ApiError }

export function apiUrl(
  path: string,
  params: Record<string, string | number | undefined> = {},
): string {
  const query = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== '')
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
    .join('&')
  return `${config.apiBaseUrl}/api${path}${query ? `?${query}` : ''}`
}

async function request(url: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(url, init)
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, detail)
  }
  return response
}

async function getJson<T>(
  path: string,
  params?: Record<string, string | number | undefined>,
  signal?: AbortSignal,
): Promise<T> {
  return (await (await request(apiUrl(path, params), { signal })).json()) as T
}

const enc = encodeURIComponent

export const httpApi = {
  health: (signal?: AbortSignal) => getJson<Health>('/health', {}, signal),
  compute: (bench = false) =>
    getJson<ComputeInfo>('/compute', { bench: bench ? 'true' : undefined }),
  events: (signal?: AbortSignal) => getJson<EventInfo[]>('/events', {}, signal),
  datasets: (signal?: AbortSignal) => getJson<DatasetEntry[]>('/datasets', {}, signal),
  dataset: (id: string, signal?: AbortSignal) =>
    getJson<DatasetDetail>(`/datasets/${enc(id)}`, {}, signal),
  timeline: (id: string, signal?: AbortSignal) =>
    getJson<Timeline>(`/datasets/${enc(id)}/timeline`, {}, signal),

  async volume(id: string, epoch: number, lod = 0, signal?: AbortSignal): Promise<VolumeField> {
    const response = await request(apiUrl(`/datasets/${enc(id)}/volume`, { t: epoch, lod }), {
      signal,
    })
    const shape = (response.headers.get('X-Volume-Shape') ?? '').split(',').map(Number)
    const logRange = (response.headers.get('X-Log-Range') ?? '8,13').split(',').map(Number)
    const axes = JSON.parse(response.headers.get('X-Axes') ?? '{}') as VolumeField['axes']
    const data = new Uint8Array(await response.arrayBuffer())
    if (shape.length !== 3 || shape[0] * shape[1] * shape[2] !== data.length) {
      throw new ApiError(500, `volume size ${data.length} does not match shape ${shape.join('x')}`)
    }
    return {
      data,
      shape: [shape[0], shape[1], shape[2]],
      logRange: [logRange[0], logRange[1]],
      time: response.headers.get('X-Time') ?? '',
      epoch: Number(response.headers.get('X-Epoch') ?? epoch),
      axes,
    }
  },

  async map(
    id: string,
    variable: MapVar,
    epoch: number,
    delta?: string,
    mode: 'abs' | 'pct' = 'abs',
    signal?: AbortSignal,
  ): Promise<MapField> {
    const url = apiUrl(`/datasets/${enc(id)}/map`, {
      var: variable,
      t: epoch,
      delta,
      mode: delta ? mode : undefined,
      format: 'f32',
    })
    const response = await request(url, { signal })
    const info = JSON.parse(response.headers.get('X-Map-Info') ?? '{}') as MapInfo
    const values = new Float32Array(await response.arrayBuffer())
    return { ...info, values }
  },

  async mapCsv(id: string, variable: MapVar, epoch: number, delta?: string): Promise<string> {
    const url = apiUrl(`/datasets/${enc(id)}/map`, {
      var: variable,
      t: epoch,
      delta,
      format: 'csv',
    })
    return (await request(url)).text()
  },

  profile: (id: string, lat: number, lon: number, epoch: number, signal?: AbortSignal) =>
    getJson<Profile>(`/datasets/${enc(id)}/profile`, { lat, lon, t: epoch }, signal),

  series: (id: string, lat: number, lon: number, compare: boolean, signal?: AbortSignal) =>
    getJson<Series>(
      `/datasets/${enc(id)}/series`,
      {
        lat,
        lon,
        var: 'vtec,vtec_volume,vtec_sigma,hmf2,fof2',
        compare: compare ? 'pair' : undefined,
      },
      signal,
    ),

  slant: (id: string, lat: number, lon: number, az: number[], el: number[], epoch: number) =>
    getJson<Slant>(`/datasets/${enc(id)}/slant`, {
      lat,
      lon,
      az: az.join(','),
      el: el.join(','),
      t: epoch,
    }),

  skymap: (id: string, lat: number, lon: number, epoch: number, signal?: AbortSignal) =>
    getJson<SkyMap>(
      `/datasets/${enc(id)}/skymap`,
      { lat, lon, t: epoch, az_step: 10, el_step: 5, el_min: 10 },
      signal,
    ),

  async demo(event?: string): Promise<{ built: { id: string; seconds: number }[] }> {
    const response = await request(apiUrl('/demo', { event }), { method: 'POST' })
    return (await response.json()) as { built: { id: string; seconds: number }[] }
  },
}

/** The data source: the REST API, or the static files of a static build (VITE_DATA_MODE=static). */
export const api: typeof httpApi = config.dataMode === 'static' ? staticApi : httpApi
