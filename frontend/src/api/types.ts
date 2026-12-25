/** Shapes of the REST API responses (backend: ionolander.api.app). */

export interface Health {
  status: string
  version: string
  device: string
  datasets: number
  data_dir: string
  readonly: boolean
  hint: string | null
}

export interface DailyIndices {
  kp_max?: number
  ap?: number
  dst_min?: number
  f107?: number
  qd?: string
}

export interface EventInfo {
  id: string
  name: string
  type: 'quiet' | 'storm'
  start: string
  end: string
  pair: string | null
  notes: string
  indices: Record<string, DailyIndices>
  products: Record<string, { available: boolean | null; ingestible: boolean | null; note: string }>
  datasets: string[]
}

export interface DatasetEntry {
  id: string
  event_id: string | null
  kind: 'observed' | 'demo'
  grid: string
  path: string
  time_start: string
  time_end: string
  n_epochs: number
  time_step_minutes: number
  sources: string[]
  created_at: string
  device: string | null
  summary: {
    vtec_max?: number
    vtec_mean?: number
    observed_fraction?: number
    model_filled_fraction?: number
    reference?: string
    bias?: Record<string, number>
    kp_max?: number
    dst_min?: number
    drivers?: string
    timings_s?: Record<string, number>
    total_s?: number
    skipped?: Record<string, string>
  }
}

export interface Axis {
  start: number
  step: number
  size: number
}

export interface DatasetDetail extends Omit<DatasetEntry, 'device'> {
  title: string
  event_type: 'quiet' | 'storm'
  pair: string | null
  times: string[]
  axes: { lat: Axis; lon: Axis; alt: Axis }
  volume: { order: string; dtype: string; log_min: number; log_max: number; bytes: number }
  variables: Record<string, { description: string; units: string }>
  reference: string
  bias: Record<string, number>
  sigma_r: Record<string, number>
  methods: Record<string, string>
  drivers_origin: string
  device: Record<string, unknown>
  flags: Record<string, number>
  inputs: {
    source: string
    product: string
    file: string
    sha256: string | null
    quality_flag: string | null
    publication_delay_hours: number | null
  }[]
}

export interface Timeline {
  time: string[]
  vtec_mean: (number | null)[]
  vtec_max: (number | null)[]
  observed: (number | null)[]
  kp: (number | null)[]
  f107: (number | null)[]
  dst: (number | null)[]
  storm_age: (number | null)[]
  fill_ratio: (number | null)[]
}

export type MapVar =
  'vtec' | 'vtec_volume' | 'vtec_sigma' | 'vtec_model' | 'hmf2' | 'nmf2' | 'fof2' | 'flag'

export interface MapInfo {
  dataset: string
  var: MapVar
  units: string
  time: string
  epoch: number
  shape: [number, number]
  lat: { start: number; step: number }
  lon: { start: number; step: number }
  min: number | null
  max: number | null
  reference_dataset?: string
  reference_time?: string
  mode?: 'abs' | 'pct'
}

/** A 2D field on the grid: values row-major (lat, lon), NaN where there is no data. */
export interface MapField extends MapInfo {
  values: Float32Array
}

export interface VolumeField {
  data: Uint8Array
  shape: [number, number, number] // alt, lat, lon
  logRange: [number, number]
  time: string
  epoch: number
  axes: { alt: [number, number]; lat: [number, number]; lon: [number, number] }
}

export interface Profile {
  dataset: string
  time: string
  epoch: number
  lat: number
  lon: number
  alt: number[]
  ne: (number | null)[]
  vtec: number | null
  vtec_volume: number | null
  vtec_sigma: number | null
  vtec_model: number | null
  hmf2: number | null
  scale_h: number | null
  nmf2: number | null
  fof2: number | null
  flag: number | null
  n_products: number | null
  products: Record<string, number | null>
}

export interface Series {
  dataset: string
  lat: number
  lon: number
  time: string[]
  series: Record<string, (number | null)[]>
  products: Record<string, (number | null)[]>
  kp: (number | null)[]
  dst: (number | null)[]
  reference?: { dataset: string; series: Record<string, (number | null)[]> }
}

export interface Slant {
  time: string
  station: { lat: number; lon: number; height_m: number }
  az: (number | null)[]
  el: (number | null)[]
  stec: (number | null)[]
  delay_l1_m: (number | null)[]
  ipp_lat: (number | null)[]
  ipp_lon: (number | null)[]
  stec_single_layer: (number | null)[]
}

export interface SkyMap {
  time: string
  station: { lat: number; lon: number }
  az: number[]
  el: number[]
  stec: (number | null)[][]
  delay_l1_m: (number | null)[][]
  max_stec: number
}

export interface ComputeInfo {
  device: string
  requested: string
  cuda_available: boolean
  metal_available: boolean
  name?: string
  kernels: string[]
  fallbacks: string[]
  benchmark?: Record<string, number | string>[]
}
