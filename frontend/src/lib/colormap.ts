/**
 * Colour scales for the globe in dark space. Magnitude is sequential and gets lighter as the value
 * grows, so low values recede into the night-blue globe: VTEC uses a viridis ramp (violet -> teal
 * -> yellow), the electron-density volume an inferno ramp (black -> crimson -> orange -> pale
 * yellow), so the two never look alike when both are on. Both are perceptually uniform and
 * colour-blind safe. Polarity (storm minus quiet) is diverging: blue (depletion) <- dark neutral ->
 * red (enhancement), both arms lighter towards their extremes.
 */

export type Rgb = [number, number, number]

/** Documented blue ramp, steps 100..700. */
export const BLUE_STEPS = [
  '#cce3fd',
  '#b6d5f8',
  '#9dc8f7',
  '#84b9f3',
  '#6aabf1',
  '#519ced',
  '#338ced',
  '#257de0',
  '#2370cd',
  '#1b64be',
  '#1757ac',
  '#0f4a96',
  '#0e3d7e',
]

/** Viridis ramp for VTEC, dark (low) -> light (high). */
export const ION_STEPS = [
  '#440154',
  '#472d7b',
  '#3b528b',
  '#2c728e',
  '#21918c',
  '#28ae80',
  '#5ec962',
  '#addc30',
  '#fde725',
]

/** Inferno ramp for the electron-density volume, dark (low) -> light (high). */
export const COBALT_STEPS = [
  '#0d0829',
  '#320a5e',
  '#5c126e',
  '#87216b',
  '#b1325a',
  '#d64b40',
  '#f1711f',
  '#fb9e07',
  '#f6d13c',
  '#fcffa4',
]

/** Categorical slots for the light surface (validated on the panel surface #f6f8fa). */
export const SERIES = [
  '#2557c7',
  '#d6652b',
  '#0f8a74',
  '#a67a00',
  '#c2407c',
  '#2f8a3f',
  '#6c5bd0',
  '#c3323a',
]

export const STATUS = {
  good: '#1f8a3c',
  warning: '#c98a00',
  serious: '#d6652b',
  critical: '#c3323a',
}
export const NEUTRAL_MID = '#26272a'

export function hexToRgb(hex: string): Rgb {
  const h = hex.replace('#', '')
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}

export function rgbToHex([r, g, b]: Rgb): string {
  return (
    '#' +
    [r, g, b]
      .map((v) =>
        Math.round(Math.min(255, Math.max(0, v)))
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  )
}

const toLinear = (c: number) => {
  const v = c / 255
  return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
}
const fromLinear = (v: number) =>
  255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055)

export function rgbToOklab([r, g, b]: Rgb): [number, number, number] {
  const [lr, lg, lb] = [toLinear(r), toLinear(g), toLinear(b)]
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb)
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb)
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb)
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ]
}

function oklabToLinear(L: number, a: number, b: number): [number, number, number] {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
}

/** OKLCH -> sRGB, reducing chroma until the colour fits the gamut (hue and lightness kept). */
export function oklchToRgb(L: number, C: number, hDeg: number): Rgb {
  const h = (hDeg * Math.PI) / 180
  let c = C
  for (let i = 0; i < 40; i++) {
    const lin = oklabToLinear(L, c * Math.cos(h), c * Math.sin(h))
    if (lin.every((v) => v >= -1e-4 && v <= 1 + 1e-4)) {
      return lin.map((v) => fromLinear(Math.min(1, Math.max(0, v)))) as Rgb
    }
    c *= 0.9
  }
  const grey = oklabToLinear(L, 0, 0)
  return grey.map((v) => fromLinear(Math.min(1, Math.max(0, v)))) as Rgb
}

export function hueOf(hex: string): number {
  const [, a, b] = rgbToOklab(hexToRgb(hex))
  return ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360
}

/** A one-hue ramp from dark (near the surface) to light, ``n`` colours. */
export function oklchRamp(hex: string, n: number, lMin = 0.3, lMax = 0.93, cMax = 0.17): Rgb[] {
  const hue = hueOf(hex)
  return Array.from({ length: n }, (_, i) => {
    const t = n === 1 ? 1 : i / (n - 1)
    const L = lMin + (lMax - lMin) * t
    const C = cMax * Math.sin(Math.PI * (0.15 + 0.7 * t)) // most colourful in the middle
    return oklchToRgb(L, C, hue)
  })
}

export interface ColorScale {
  name: 'blue' | 'orange' | 'diverging'
  /** 256 RGBA entries (alpha 255) for textures and canvases. */
  lut: Uint8Array
  /** Colour at t in [0, 1]. */
  at(t: number): Rgb
  /** CSS gradient for legends, left = 0. */
  css: string
}

function interpolate(stops: Rgb[], t: number): Rgb {
  const x = Math.min(1, Math.max(0, t)) * (stops.length - 1)
  const i = Math.min(stops.length - 2, Math.floor(x))
  const f = x - i
  return [0, 1, 2].map((k) => stops[i][k] + (stops[i + 1][k] - stops[i][k]) * f) as Rgb
}

function makeScale(name: ColorScale['name'], stops: Rgb[]): ColorScale {
  const lut = new Uint8Array(256 * 4)
  for (let i = 0; i < 256; i++) {
    const [r, g, b] = interpolate(stops, i / 255)
    lut.set([Math.round(r), Math.round(g), Math.round(b), 255], i * 4)
  }
  const css = `linear-gradient(90deg, ${Array.from({ length: 9 }, (_, i) => rgbToHex(interpolate(stops, i / 8))).join(', ')})`
  return { name, lut, at: (t) => interpolate(stops, t), css }
}

/** VTEC magnitude: viridis, dark violet (low, recedes into the night globe) -> yellow (high). */
export const blueScale = makeScale('blue', ION_STEPS.map(hexToRgb))

/** Electron density volume: inferno, dark (low, transparent in the volume) -> pale yellow (high). */
export const orangeScale = makeScale('orange', COBALT_STEPS.map(hexToRgb))

/**
 * Polarity: blue (depletion) <- dark neutral -> red (enhancement), four steps per arm. On the dark
 * globe the midpoint recedes and both arms get lighter towards their extremes.
 */
export const divergingScale = makeScale('diverging', [
  ...['#cfe0ff', '#8db4f2', '#4f83d6', '#2b4f8f'].map(hexToRgb),
  hexToRgb(NEUTRAL_MID),
  ...['#8c2f2a', '#c9503c', '#ee8a5e', '#ffd3b8'].map(hexToRgb),
])

/** Normalised position of ``v`` in [lo, hi]; NaN stays NaN. */
export function normalize(v: number, lo: number, hi: number): number {
  return hi > lo ? (v - lo) / (hi - lo) : 0.5
}

/** Nice symmetric range for a difference map, from the data's extremes (98th percentile). */
export function symmetricRange(values: Float32Array): number {
  const finite: number[] = []
  for (const v of values) if (Number.isFinite(v)) finite.push(Math.abs(v))
  if (!finite.length) return 1
  finite.sort((a, b) => a - b)
  const p = finite[Math.floor(0.98 * (finite.length - 1))]
  return niceCeil(p || 1)
}

/** Range for a magnitude map: 0 (or the minimum if negative) to the 99th percentile, rounded. */
export function magnitudeRange(values: Float32Array): [number, number] {
  const finite: number[] = []
  for (const v of values) if (Number.isFinite(v)) finite.push(v)
  if (!finite.length) return [0, 1]
  finite.sort((a, b) => a - b)
  const lo = Math.min(0, finite[0])
  const hi = finite[Math.floor(0.995 * (finite.length - 1))]
  return [lo < 0 ? -niceCeil(-lo) : 0, niceCeil(hi || 1)]
}

export function niceCeil(x: number): number {
  if (x <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(x))
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= x) return m * p
  return 10 * p
}

/** Evenly spaced, rounded tick values between lo and hi (inclusive). */
export function ticks(lo: number, hi: number, count = 5): number[] {
  if (!(hi > lo)) return [lo]
  const raw = (hi - lo) / Math.max(1, count - 1)
  const p = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) ?? raw
  const out: number[] = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-6; v += step)
    out.push(Number(v.toFixed(10)))
  return out
}

/** Kp storm level (NOAA G scale) with its status colour; labels come from i18n keys. */
export function kpLevel(kp: number): {
  key: 'quiet' | 'active' | 'minor' | 'strong' | 'severe'
  color: string
  g: string
} {
  if (kp >= 7)
    return { key: 'severe', color: STATUS.critical, g: kp >= 9 ? 'G5' : kp >= 8 ? 'G4' : 'G3' }
  if (kp >= 5)
    return { key: kp >= 6 ? 'strong' : 'minor', color: STATUS.serious, g: kp >= 6 ? 'G2' : 'G1' }
  if (kp >= 4) return { key: 'active', color: STATUS.warning, g: '' }
  return { key: 'quiet', color: STATUS.good, g: '' }
}
