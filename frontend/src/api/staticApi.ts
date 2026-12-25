/* eslint-disable @typescript-eslint/no-unused-vars -- the methods keep the REST client signatures (signal, lod) */
/**
 * Static data mode: the same calls as the REST client, answered from files exported by
 * tools/static/export_static.py (public/static-data). Nothing is sent to a server.
 *
 * What the API computes per request is computed here from the exported fields with the same
 * formulas as the back end: nearest-cell selection, the Chapman profile (Eq. 4), difference maps
 * against the paired quiet day at the same UT, and slant TEC by ray integration (Eqs. 1-3).
 */

import type {
  ComputeInfo,
  DatasetDetail,
  DatasetEntry,
  EventInfo,
  Health,
  MapField,
  MapVar,
  Profile,
  Series,
  SkyMap,
  Slant,
  Timeline,
  VolumeField,
} from './types'

import { ApiError } from './errors'

export class StaticDataError extends ApiError {
  constructor(message: string) {
    super(404, message)
  }
}

interface StaticMeta {
  vars: string[]
  ranges: Record<string, { min: number; max: number }>
  shape: [number, number, number] // epochs, lat, lon
  volume_shape: [number, number, number] // alt, lat, lon
  volume_lod: number
  log_range: [number, number]
  units: Record<string, string>
}

type StaticDetail = DatasetDetail & { static: StaticMeta }

interface Manifest {
  health: Health
  compute: ComputeInfo
  events: EventInfo[]
  datasets: DatasetEntry[]
}

interface Bundle {
  detail: StaticDetail
  timeline: Timeline
  maps: Uint16Array
  volume: Uint8Array
  timesMs: number[]
}

const NODATA = 65535
const EARTH_RADIUS_KM = 6371.0
const KM_TO_TECU = 1.0e-13
const GPS_L1_HZ = 1575.42e6

const base = `${import.meta.env.BASE_URL ?? '/'}static-data/`

async function fetchOk(path: string, signal?: AbortSignal): Promise<Response> {
  const response = await fetch(base + path, { signal })
  if (!response.ok) throw new StaticDataError(`static file ${path}: ${response.status}`)
  return response
}

/** Gzip files: some hosts decode them already (Content-Encoding), so check the magic bytes. */
async function fetchBinary(path: string, signal?: AbortSignal): Promise<ArrayBuffer> {
  const raw = await (await fetchOk(path, signal)).arrayBuffer()
  const head = new Uint8Array(raw, 0, Math.min(2, raw.byteLength))
  if (head[0] !== 0x1f || head[1] !== 0x8b) return raw
  const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).arrayBuffer()
}

let manifestPromise: Promise<Manifest> | null = null
function manifest(): Promise<Manifest> {
  manifestPromise ??= fetchOk('manifest.json').then((r) => r.json() as Promise<Manifest>)
  manifestPromise.catch(() => (manifestPromise = null))
  return manifestPromise
}

const bundles = new Map<string, Promise<Bundle>>()
function bundle(id: string): Promise<Bundle> {
  let p = bundles.get(id)
  if (!p) {
    const dir = encodeURIComponent(id)
    p = Promise.all([
      fetchOk(`${dir}/detail.json`).then((r) => r.json() as Promise<StaticDetail>),
      fetchOk(`${dir}/timeline.json`).then((r) => r.json() as Promise<Timeline>),
      fetchBinary(`${dir}/maps.bin.gz`),
      fetchBinary(`${dir}/volume.bin.gz`),
    ]).then(([detail, timeline, maps, volume]) => ({
      detail,
      timeline,
      maps: new Uint16Array(maps),
      volume: new Uint8Array(volume),
      timesMs: detail.times.map((t) => Date.parse(t)),
    }))
    p.catch(() => bundles.delete(id))
    bundles.set(id, p)
  }
  return p
}

// -- field access ------------------------------------------------------------------------------------

function cellsPerEpoch(b: Bundle): number {
  return b.detail.static.shape[1] * b.detail.static.shape[2]
}

function epochIndex(b: Bundle, epoch: number): number {
  const n = b.detail.static.shape[0]
  if (!Number.isInteger(epoch) || epoch < -n || epoch >= n)
    throw new StaticDataError(`epoch index ${epoch} out of range 0..${n - 1}`)
  return ((epoch % n) + n) % n
}

function hasVar(b: Bundle, name: string): boolean {
  return b.detail.static.vars.includes(name)
}

/** One decoded 2D field (NaN = no data). */
function field(b: Bundle, name: string, k: number): Float32Array {
  const v = b.detail.static.vars.indexOf(name)
  if (v < 0) throw new StaticDataError(`unknown map variable ${name}`)
  const n = cellsPerEpoch(b)
  const { min, max } = b.detail.static.ranges[name]
  const scale = (max - min) / (NODATA - 1)
  const offset = (v * b.detail.static.shape[0] + k) * n
  const out = new Float32Array(n)
  for (let c = 0; c < n; c++) {
    const q = b.maps[offset + c]
    out[c] = q === NODATA ? NaN : min + q * scale
  }
  return out
}

/** One cell's value of a variable over all epochs. */
function column(b: Bundle, name: string, cell: number): (number | null)[] {
  const v = b.detail.static.vars.indexOf(name)
  if (v < 0) return []
  const [nt] = b.detail.static.shape
  const n = cellsPerEpoch(b)
  const { min, max } = b.detail.static.ranges[name]
  const scale = (max - min) / (NODATA - 1)
  return Array.from({ length: nt }, (_, k) => {
    const q = b.maps[(v * nt + k) * n + cell]
    return q === NODATA ? null : min + q * scale
  })
}

function cellOf(b: Bundle, lat: number, lon: number): { i: number; j: number; cell: number } {
  if (!(lat >= -90 && lat <= 90)) throw new StaticDataError('lat must be in [-90, 90]')
  const { lat: la, lon: lo } = b.detail.axes
  const i = Math.min(la.size - 1, Math.max(0, Math.round((lat - la.start) / la.step)))
  const wrapped = ((((lon + 180) % 360) + 360) % 360) - 180
  let best = 0
  let bestD = Infinity
  for (let j = 0; j < lo.size; j++) {
    const d = Math.abs(((((lo.start + j * lo.step - wrapped + 180) % 360) + 360) % 360) - 180)
    if (d < bestD) {
      bestD = d
      best = j
    }
  }
  return { i, j: best, cell: i * lo.size + best }
}

const round = (v: number | null | undefined, digits: number) =>
  v === null || v === undefined || !Number.isFinite(v) ? null : Number(v.toFixed(digits))
const sig = (v: number | null | undefined) =>
  v === null || v === undefined || !Number.isFinite(v) ? null : Number(v.toPrecision(4))

// -- paired quiet day ----------------------------------------------------------------------------------

async function pairBundle(b: Bundle, explicit?: string): Promise<Bundle> {
  if (explicit && explicit !== 'pair') return bundle(explicit)
  const pair = b.detail.pair
  if (!pair) throw new StaticDataError(`${b.detail.id} has no paired event to compare with`)
  const id = `${pair}__${b.detail.kind}__${b.detail.grid}`
  const m = await manifest()
  if (!m.datasets.some((d) => d.id === id))
    throw new StaticDataError(`no ${b.detail.kind} dataset of the paired event ${pair}`)
  return bundle(id)
}

/** Epoch of ``other`` at the same UT (on its first day plus the same day offset if it has it). */
function sameTimeOfDay(b: Bundle, k: number, other: Bundle): number {
  const day = 86_400_000
  const t = other.timesMs
  const offset = b.timesMs[k] - b.timesMs[0]
  const daysOther = Math.max(1, Math.ceil((t[t.length - 1] - t[0] + 1000) / day))
  const wanted = t[0] + (offset % (day * daysOther))
  let best = 0
  for (let q = 1; q < t.length; q++)
    if (Math.abs(t[q] - wanted) < Math.abs(t[best] - wanted)) best = q
  return best
}

// -- physics ------------------------------------------------------------------------------------------

function chapman(h: number, hm: number, H: number): number {
  const z = Math.min(80, Math.max(-40, (h - hm) / H))
  return Math.exp(0.5 * (1 - z - Math.exp(-z)))
}

/** Bilinear sample on the global grid (periodic in longitude); NaN if a corner has no data. */
function bilinear(grid: Float32Array, b: Bundle, lat: number, lon: number): number {
  const { lat: la, lon: lo } = b.detail.axes
  let fi = (lat - la.start) / la.step
  if (fi < -1e-4 || fi > la.size - 1 + 1e-4) return NaN
  fi = Math.min(la.size - 1, Math.max(0, fi))
  const i0 = Math.max(0, Math.min(Math.floor(fi), la.size - 2))
  const ti = fi - i0
  let fj = (lon - lo.start) / lo.step
  fj = ((fj % lo.size) + lo.size) % lo.size
  const j0 = Math.min(Math.floor(fj), lo.size - 1)
  const j1 = (j0 + 1) % lo.size
  const tj = fj - j0
  const v00 = grid[i0 * lo.size + j0]
  const v01 = grid[i0 * lo.size + j1]
  const v10 = grid[(i0 + 1) * lo.size + j0]
  const v11 = grid[(i0 + 1) * lo.size + j1]
  if (![v00, v01, v10, v11].every(Number.isFinite)) return NaN
  return (1 - ti) * ((1 - tj) * v00 + tj * v01) + ti * ((1 - tj) * v10 + tj * v11)
}

interface Ray {
  stec: number
  ippLat: number
  ippLon: number
}

/** Integrate Ne = NmF2 * Chapman(h; hmF2, H) along a ray from a ground station (midpoint rule). */
function slantRay(
  b: Bundle,
  maps: { nmf2: Float32Array; hmf2: Float32Array; scaleH: Float32Array },
  stLat: number,
  stLon: number,
  stHkm: number,
  azDeg: number,
  elDeg: number,
): Ray {
  const out: Ray = { stec: NaN, ippLat: NaN, ippLon: NaN }
  if (!(elDeg > 0)) return out
  const D = Math.PI / 180
  const phi = stLat * D
  const lam = stLon * D
  const r0 = EARTH_RADIUS_KM + stHkm
  const [cp, sp, cl, sl] = [Math.cos(phi), Math.sin(phi), Math.cos(lam), Math.sin(lam)]
  const x0 = r0 * cp * cl
  const y0 = r0 * cp * sl
  const z0 = r0 * sp
  const A = azDeg * D
  const E = elDeg * D
  const de = Math.cos(E) * Math.sin(A)
  const dn = Math.cos(E) * Math.cos(A)
  const up = Math.sin(E)
  const dx = -sl * de - sp * cl * dn + cp * cl * up
  const dy = cl * de - sp * sl * dn + cp * sl * up
  const dz = cp * dn + sp * up
  const bq = x0 * dx + y0 * dy + z0 * dz
  const hit = (h: number) => {
    const r = EARTH_RADIUS_KM + h
    return -bq + Math.sqrt(Math.max(bq * bq - (r0 * r0 - r * r), 0))
  }
  const sIn = hit(80)
  const sOut = hit(1000)
  const sIpp = hit(450)
  const toLatLon = (s: number) => {
    const px = x0 + s * dx
    const py = y0 + s * dy
    const pz = z0 + s * dz
    const pr = Math.hypot(px, py, pz)
    return {
      lat: Math.asin(Math.max(-1, Math.min(1, pz / pr))) / D,
      lon: Math.atan2(py, px) / D,
      pr,
    }
  }
  const ipp = toLatLon(sIpp)
  out.ippLat = ipp.lat
  out.ippLon = ipp.lon
  const length = sOut - sIn
  if (!(length > 0)) return out
  const steps = Math.max(1, Math.ceil(length / 5))
  const ds = length / steps
  let sum = 0
  for (let k = 0; k < steps; k++) {
    const p = toLatLon(sIn + (k + 0.5) * ds)
    const nm = bilinear(maps.nmf2, b, p.lat, p.lon)
    const hm = bilinear(maps.hmf2, b, p.lat, p.lon)
    const hh = bilinear(maps.scaleH, b, p.lat, p.lon)
    if (!(Number.isFinite(nm) && Number.isFinite(hm) && Number.isFinite(hh))) return out
    sum += nm * chapman(p.pr - EARTH_RADIUS_KM, hm, hh) * ds
  }
  out.stec = sum * KM_TO_TECU
  return out
}

const delayL1 = (stec: number) => (40.3 * stec * 1e16) / (GPS_L1_HZ * GPS_L1_HZ)

function mappingFunction(elDeg: number, hShell = 450): number {
  const s = (EARTH_RADIUS_KM / (EARTH_RADIUS_KM + hShell)) * Math.cos((elDeg * Math.PI) / 180)
  return 1 / Math.sqrt(1 - s * s)
}

function slantMaps(b: Bundle, k: number) {
  return { nmf2: field(b, 'nmf2', k), hmf2: field(b, 'hmf2', k), scaleH: field(b, 'scale_h', k) }
}

function csvOf(b: Bundle, values: Float32Array, variable: string, units: string, time: string) {
  const { lat, lon } = b.detail.axes
  const lines = [
    `# ${variable} [${units}] at ${time} from ${b.detail.id} (static export)`,
    `# sources: ${b.detail.sources.join(', ')}; reference ${b.detail.reference ?? ''}`,
    '# note: hmF2, NmF2, foF2 and the 3D density are a model-based estimate (Chapman profile scaled to the observed VTEC), not a tomographic reconstruction',
    'lat,lon,value',
  ]
  for (let i = 0; i < lat.size; i++)
    for (let j = 0; j < lon.size; j++) {
      const v = values[i * lon.size + j]
      lines.push(
        `${lat.start + i * lat.step},${lon.start + j * lon.step},${Number.isFinite(v) ? Number(v.toPrecision(4)) : ''}`,
      )
    }
  return lines.join('\n') + '\n'
}

async function mapValues(
  id: string,
  variable: MapVar,
  epoch: number,
  delta?: string,
  mode: 'abs' | 'pct' = 'abs',
) {
  const b = await bundle(id)
  const k = epochIndex(b, epoch)
  let values = field(b, variable, k)
  const meta: Record<string, string> = {}
  if (delta) {
    if (variable === 'flag') throw new StaticDataError(`no difference map for ${variable}`)
    const other = await pairBundle(b, delta)
    const kq = sameTimeOfDay(b, k, other)
    const ref = field(other, variable, kq)
    values = values.map((v, c) =>
      mode === 'abs' ? v - ref[c] : ref[c] > 0 ? (100 * (v - ref[c])) / ref[c] : NaN,
    )
    Object.assign(meta, {
      reference_dataset: other.detail.id,
      reference_time: other.detail.times[kq],
      mode,
    })
  }
  return { b, k, values, meta }
}

// -- the API surface (same as api in client.ts) ---------------------------------------------------------

export const staticApi = {
  health: async (_signal?: AbortSignal): Promise<Health> => (await manifest()).health,
  compute: async (_bench = false): Promise<ComputeInfo> => (await manifest()).compute,
  events: async (_signal?: AbortSignal): Promise<EventInfo[]> => (await manifest()).events,
  datasets: async (_signal?: AbortSignal): Promise<DatasetEntry[]> => (await manifest()).datasets,
  dataset: async (id: string, _signal?: AbortSignal): Promise<DatasetDetail> =>
    (await bundle(id)).detail,
  timeline: async (id: string, _signal?: AbortSignal): Promise<Timeline> =>
    (await bundle(id)).timeline,

  async volume(id: string, epoch: number, _lod = 0, _signal?: AbortSignal): Promise<VolumeField> {
    const b = await bundle(id)
    const k = epochIndex(b, epoch)
    const shape = b.detail.static.volume_shape
    const size = shape[0] * shape[1] * shape[2]
    const { alt, lat, lon } = b.detail.axes
    return {
      data: b.volume.subarray(k * size, (k + 1) * size),
      shape: [shape[0], shape[1], shape[2]],
      logRange: [b.detail.static.log_range[0], b.detail.static.log_range[1]],
      time: b.detail.times[k],
      epoch: k,
      axes: {
        alt: [alt.start, alt.start + alt.step * (alt.size - 1)],
        lat: [lat.start, lat.start + lat.step * (lat.size - 1)],
        lon: [lon.start, lon.start + lon.step * lon.size],
      },
    }
  },

  async map(
    id: string,
    variable: MapVar,
    epoch: number,
    delta?: string,
    mode: 'abs' | 'pct' = 'abs',
    _signal?: AbortSignal,
  ): Promise<MapField> {
    const { b, k, values, meta } = await mapValues(id, variable, epoch, delta, mode)
    let min = Infinity
    let max = -Infinity
    for (const v of values)
      if (Number.isFinite(v)) {
        if (v < min) min = v
        if (v > max) max = v
      }
    const { lat, lon } = b.detail.axes
    return {
      dataset: id,
      var: variable,
      units: delta && mode === 'pct' ? '%' : (b.detail.static.units[variable] ?? ''),
      time: b.detail.times[k],
      epoch: k,
      shape: [lat.size, lon.size],
      lat: { start: lat.start, step: lat.step },
      lon: { start: lon.start, step: lon.step },
      min: Number.isFinite(min) ? min : null,
      max: Number.isFinite(max) ? max : null,
      ...meta,
      values,
    }
  },

  /** CSV text of a map (the REST client downloads the same from /map?format=csv). */
  async mapCsv(id: string, variable: MapVar, epoch: number, delta?: string): Promise<string> {
    const { b, k, values } = await mapValues(id, variable, epoch, delta, 'abs')
    return csvOf(b, values, variable, b.detail.static.units[variable] ?? '', b.detail.times[k])
  },

  async profile(
    id: string,
    lat: number,
    lon: number,
    epoch: number,
    _signal?: AbortSignal,
  ): Promise<Profile> {
    const b = await bundle(id)
    const k = epochIndex(b, epoch)
    const { i, j, cell } = cellOf(b, lat, lon)
    const value = (name: string) => (hasVar(b, name) ? field(b, name, k)[cell] : NaN)
    const nm = value('nmf2')
    const hm = value('hmf2')
    const H = value('scale_h')
    const { alt: ax, lat: la, lon: lo } = b.detail.axes
    const alt = Array.from({ length: ax.size }, (_, n) => ax.start + n * ax.step)
    const products: Record<string, number | null> = {}
    for (const s of b.detail.sources) products[s] = round(value(`product:${s}`), 2)
    return {
      dataset: id,
      time: b.detail.times[k],
      epoch: k,
      lat: la.start + i * la.step,
      lon: lo.start + j * lo.step,
      alt,
      ne: alt.map((h) => sig(nm * chapman(h, hm, H))),
      vtec: round(value('vtec'), 4),
      vtec_volume: round(value('vtec_volume'), 4),
      vtec_sigma: round(value('vtec_sigma'), 4),
      vtec_model: round(value('vtec_model'), 4),
      hmf2: round(hm, 4),
      scale_h: round(H, 4),
      nmf2: sig(nm),
      fof2: round(value('fof2'), 4),
      flag: round(value('flag'), 0),
      n_products: round(value('n_products'), 0),
      products,
    }
  },

  async series(
    id: string,
    lat: number,
    lon: number,
    compare: boolean,
    _signal?: AbortSignal,
  ): Promise<Series> {
    const b = await bundle(id)
    const { i, j, cell } = cellOf(b, lat, lon)
    const names = ['vtec', 'vtec_volume', 'vtec_sigma', 'hmf2', 'fof2']
    const { lat: la, lon: lo } = b.detail.axes
    const out: Series = {
      dataset: id,
      lat: la.start + i * la.step,
      lon: lo.start + j * lo.step,
      time: b.detail.times,
      series: Object.fromEntries(names.map((n) => [n, column(b, n, cell).map((v) => round(v, 3))])),
      products: Object.fromEntries(
        b.detail.sources.map((s) => [s, column(b, `product:${s}`, cell).map((v) => round(v, 2))]),
      ),
      kp: b.timeline.kp,
      dst: b.timeline.dst,
    }
    if (compare) {
      const other = await pairBundle(b)
      const oc = cellOf(other, out.lat, out.lon).cell
      const idx = b.detail.times.map((_, k) => sameTimeOfDay(b, k, other))
      out.reference = {
        dataset: other.detail.id,
        series: Object.fromEntries(
          names
            .filter((n) => hasVar(other, n))
            .map((n) => {
              const col = column(other, n, oc)
              return [n, idx.map((q) => round(col[q], 3))]
            }),
        ),
      }
    }
    return out
  },

  async slant(
    id: string,
    lat: number,
    lon: number,
    az: number[],
    el: number[],
    epoch: number,
  ): Promise<Slant> {
    const b = await bundle(id)
    const k = epochIndex(b, epoch)
    const maps = slantMaps(b, k)
    const vtec = field(b, 'vtec_volume', k)
    const n = Math.max(az.length, el.length)
    const rays = Array.from({ length: n }, (_, r) => {
      const a = az[az.length === 1 ? 0 : r]
      const e = el[el.length === 1 ? 0 : r]
      const ray = slantRay(b, maps, lat, lon, 0, a, e)
      const ipp = Number.isFinite(ray.ippLat) ? vtec[cellOf(b, ray.ippLat, ray.ippLon).cell] : NaN
      return { a, e, ray, single: ipp * mappingFunction(e) }
    })
    return {
      time: b.detail.times[k],
      station: { lat, lon, height_m: 0 },
      az: rays.map((r) => round(r.a, 2)),
      el: rays.map((r) => round(r.e, 2)),
      stec: rays.map((r) => round(r.ray.stec, 3)),
      delay_l1_m: rays.map((r) => round(delayL1(r.ray.stec), 3)),
      ipp_lat: rays.map((r) => round(r.ray.ippLat, 3)),
      ipp_lon: rays.map((r) => round(r.ray.ippLon, 3)),
      stec_single_layer: rays.map((r) => round(r.single, 3)),
    }
  },

  async skymap(
    id: string,
    lat: number,
    lon: number,
    epoch: number,
    _signal?: AbortSignal,
  ): Promise<SkyMap> {
    const b = await bundle(id)
    const k = epochIndex(b, epoch)
    const maps = slantMaps(b, k)
    const az = Array.from({ length: 36 }, (_, i) => i * 10)
    const el = [...Array.from({ length: 16 }, (_, i) => 10 + i * 5), 90]
    let maxStec = 0
    const stec = az.map((a) =>
      el.map((e) => {
        const s = slantRay(b, maps, lat, lon, 0, a, e).stec
        if (Number.isFinite(s)) maxStec = Math.max(maxStec, s)
        return round(s, 2)
      }),
    )
    return {
      time: b.detail.times[k],
      station: { lat, lon },
      az,
      el,
      stec,
      delay_l1_m: stec.map((row) => row.map((s) => (s === null ? null : round(delayL1(s), 3)))),
      max_stec: Number(maxStec.toFixed(2)),
    }
  },

  demo(_event?: string): Promise<{ built: { id: string; seconds: number }[] }> {
    return Promise.reject(new StaticDataError('the static build cannot build new datasets'))
  },
}
