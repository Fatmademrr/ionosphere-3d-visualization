/** Number and time formatting for readouts, axes and tables. */

export function formatNumber(v: number | null | undefined, digits?: number): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '–'
  const a = Math.abs(v)
  if (digits !== undefined) return v.toFixed(digits)
  if (a !== 0 && (a >= 1e5 || a < 1e-2)) return v.toExponential(2).replace('e+', 'e')
  if (a >= 100) return v.toFixed(0)
  if (a >= 10) return v.toFixed(1)
  return v.toFixed(2)
}

/** Axis tick label: no padding zeros ("0", "25", "2.5", "1e6"). */
export function formatTick(v: number): string {
  if (!Number.isFinite(v)) return ''
  const a = Math.abs(v)
  if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(1).replace('e+', 'e')
  return String(Number(v.toPrecision(4)))
}

/** "1.63e12" style for densities. */
export function formatDensity(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return '–'
  const exp = Math.floor(Math.log10(v))
  return `${(v / 10 ** exp).toFixed(2)}×10${superscript(exp)}`
}

function superscript(n: number): string {
  const map: Record<string, string> = {
    '-': '⁻',
    '0': '⁰',
    '1': '¹',
    '2': '²',
    '3': '³',
    '4': '⁴',
    '5': '⁵',
    '6': '⁶',
    '7': '⁷',
    '8': '⁸',
    '9': '⁹',
  }
  return String(n)
    .split('')
    .map((c) => map[c] ?? c)
    .join('')
}

/** "05-10 14:00" (or "2024-05-10 14:00 UTC" with ``full``) from an ISO UTC string. */
export function shortTime(iso: string | undefined, full = false): string {
  if (!iso) return ''
  const s = iso.replace('Z', '')
  const [date, time = ''] = s.split('T')
  const hm = time.slice(0, 5)
  return full ? `${date} ${hm} UTC` : `${date.slice(5)} ${hm}`
}

export function utcClock(iso: string | undefined): string {
  if (!iso) return '--:--'
  return iso.slice(11, 16)
}

/** Display name of a product source: the generator prefix of demo products is dropped ("gim", "dense"). */
export function sourceLabel(name: string): string {
  return name.replace(/^synthetic[-_]/, '').toUpperCase()
}
