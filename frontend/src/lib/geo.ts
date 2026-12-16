/**
 * Geometry shared by the 3D globe and the 2D map.
 *
 * Globe frame (Three.js, y up): x = cos(lat) cos(lon), y = sin(lat), z = -cos(lat) sin(lon), so the
 * north pole is +y and east is to the right when looking at the globe from outside.
 */

export const EARTH_RADIUS_KM = 6371
const DEG = Math.PI / 180

export type Vec3 = [number, number, number]

export function latLonToVec3(lat: number, lon: number, r = 1): Vec3 {
  const phi = lat * DEG
  const lambda = lon * DEG
  return [
    r * Math.cos(phi) * Math.cos(lambda),
    r * Math.sin(phi),
    -r * Math.cos(phi) * Math.sin(lambda),
  ]
}

export function vec3ToLatLon([x, y, z]: Vec3): { lat: number; lon: number; r: number } {
  const r = Math.hypot(x, y, z)
  return { lat: Math.asin(Math.max(-1, Math.min(1, y / r))) / DEG, lon: Math.atan2(-z, x) / DEG, r }
}

export function wrapLon(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180
}

/** Display radius of altitude ``hKm`` with vertical exaggeration ``ex`` (Earth radius = 1). */
export function displayRadius(hKm: number, ex: number): number {
  return 1 + (ex * hKm) / EARTH_RADIUS_KM
}

/**
 * Subsolar point (degrees) at ``date``: NOAA low-precision solar position (declination and the
 * equation of time), good to a fraction of a degree, enough for the day/night terminator.
 */
export function subsolarPoint(date: Date): { lat: number; lon: number } {
  const jd = date.getTime() / 86400000 + 2440587.5
  const n = jd - 2451545.0
  const L = (280.46 + 0.9856474 * n) % 360
  const g = ((357.528 + 0.9856003 * n) % 360) * DEG
  const lambda = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * DEG
  const eps = (23.439 - 0.0000004 * n) * DEG
  const decl = Math.asin(Math.sin(eps) * Math.sin(lambda))
  const ra = Math.atan2(Math.cos(eps) * Math.sin(lambda), Math.cos(lambda))
  let eqTimeDeg = L - ra / DEG // degrees, in [-180, 180)
  eqTimeDeg = ((((eqTimeDeg + 180) % 360) + 360) % 360) - 180
  const utHours = date.getUTCHours() + date.getUTCMinutes() / 60 + date.getUTCSeconds() / 3600
  const lon = wrapLon(-15 * (utHours - 12) - eqTimeDeg)
  return { lat: decl / DEG, lon }
}

/** Local ENU basis at (lat, lon) in the globe frame. */
export function enuBasis(lat: number, lon: number): { east: Vec3; north: Vec3; up: Vec3 } {
  const phi = lat * DEG
  const lambda = lon * DEG
  const up = latLonToVec3(lat, lon)
  const east: Vec3 = [-Math.sin(lambda), 0, -Math.cos(lambda)]
  const north: Vec3 = [
    -Math.sin(phi) * Math.cos(lambda),
    Math.cos(phi),
    Math.sin(phi) * Math.sin(lambda),
  ]
  return { east, north, up }
}

/** Unit direction of a ray at azimuth ``az`` (from north, clockwise) and elevation ``el``. */
export function azElDirection(lat: number, lon: number, az: number, el: number): Vec3 {
  const { east, north, up } = enuBasis(lat, lon)
  const ce = Math.cos(el * DEG)
  const a = [ce * Math.sin(az * DEG), ce * Math.cos(az * DEG), Math.sin(el * DEG)]
  return [0, 1, 2].map((k) => a[0] * east[k] + a[1] * north[k] + a[2] * up[k]) as Vec3
}

/**
 * Points of a straight line-of-sight from a ground station up to ``topKm``, as (lat, lon, hKm), in
 * true geometry (kilometres); the renderer applies its vertical exaggeration afterwards.
 */
export function lineOfSight(
  lat: number,
  lon: number,
  az: number,
  el: number,
  topKm = 1000,
  steps = 48,
): { lat: number; lon: number; h: number }[] {
  const R = EARTH_RADIUS_KM
  const origin = latLonToVec3(lat, lon, R)
  const dir = azElDirection(lat, lon, az, el)
  // distance s where |origin + s dir| = R + top
  const b = 2 * (origin[0] * dir[0] + origin[1] * dir[1] + origin[2] * dir[2])
  const c = R * R - (R + topKm) ** 2
  const sMax = (-b + Math.sqrt(b * b - 4 * c)) / 2
  const out = []
  for (let i = 0; i <= steps; i++) {
    const s = (sMax * i) / steps
    const p: Vec3 = [origin[0] + s * dir[0], origin[1] + s * dir[1], origin[2] + s * dir[2]]
    const ll = vec3ToLatLon(p)
    out.push({ lat: ll.lat, lon: ll.lon, h: ll.r - R })
  }
  return out
}

/** Great-circle distance in km. */
export function distanceKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const a =
    Math.sin(((lat2 - lat1) * DEG) / 2) ** 2 +
    Math.cos(lat1 * DEG) * Math.cos(lat2 * DEG) * Math.sin(((lon2 - lon1) * DEG) / 2) ** 2
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)))
}

/** Bilinear value of a (lat, lon) grid field at a point; NaN where neighbours are missing. */
export function sampleGrid(
  values: Float32Array,
  shape: [number, number],
  lat0: number,
  dlat: number,
  lon0: number,
  dlon: number,
  lat: number,
  lon: number,
): number {
  const [nlat, nlon] = shape
  const fi = Math.min(nlat - 1, Math.max(0, (lat - lat0) / dlat))
  const fj = ((((wrapLon(lon) - lon0) / dlon) % nlon) + nlon) % nlon
  const i0 = Math.min(nlat - 2, Math.floor(fi))
  const j0 = Math.floor(fj) % nlon
  const j1 = (j0 + 1) % nlon
  const ti = fi - i0
  const tj = fj - Math.floor(fj)
  const v = (i: number, j: number) => values[i * nlon + j]
  let sum = 0
  let weight = 0
  const corners: [number, number, number][] = [
    [i0, j0, (1 - ti) * (1 - tj)],
    [i0, j1, (1 - ti) * tj],
    [i0 + 1, j0, ti * (1 - tj)],
    [i0 + 1, j1, ti * tj],
  ]
  for (const [i, j, w] of corners) {
    const x = v(i, j)
    if (Number.isFinite(x) && w > 0) {
      sum += w * x
      weight += w
    }
  }
  return weight > 0.25 ? sum / weight : NaN
}

/** Nearby cities for the readout and the station presets. */
export const PLACES: { name: string; lat: number; lon: number }[] = [
  { name: 'Ankara', lat: 39.93, lon: 32.85 },
  { name: 'Istanbul', lat: 41.01, lon: 28.98 },
  { name: 'Boston', lat: 42.36, lon: -71.06 },
  { name: 'Tromsø', lat: 69.65, lon: 18.96 },
  { name: 'Lima', lat: -12.05, lon: -77.04 },
  { name: 'Tokyo', lat: 35.68, lon: 139.69 },
  { name: 'Darwin', lat: -12.46, lon: 130.84 },
  { name: 'Cape Town', lat: -33.92, lon: 18.42 },
]

export function formatLatLon(lat: number, lon: number): string {
  const ns = lat >= 0 ? 'N' : 'S'
  const ew = lon >= 0 ? 'E' : 'W'
  return `${Math.abs(lat).toFixed(2)}°${ns} ${Math.abs(lon).toFixed(2)}°${ew}`
}
