import { describe, expect, it } from 'vitest'
import {
  blueScale,
  divergingScale,
  hexToRgb,
  kpLevel,
  magnitudeRange,
  niceCeil,
  orangeScale,
  rgbToOklab,
  symmetricRange,
  ticks,
} from './colormap'

const lightness = (scale: typeof blueScale) =>
  Array.from({ length: 11 }, (_, i) => rgbToOklab(scale.at(i / 10))[0])

describe('colour scales', () => {
  it('sequential scales get lighter monotonically (dark globe: low values recede)', () => {
    for (const scale of [blueScale, orangeScale]) {
      const L = lightness(scale)
      for (let i = 1; i < L.length; i++) expect(L[i]).toBeGreaterThan(L[i - 1])
    }
  })

  it('the diverging scale has a dark neutral midpoint and lighter arms on both sides', () => {
    const [r, g, b] = divergingScale.at(0.5)
    expect(Math.max(r, g, b) - Math.min(r, g, b)).toBeLessThan(6)
    const L = lightness(divergingScale)
    expect(L[0]).toBeGreaterThan(L[5])
    expect(L[10]).toBeGreaterThan(L[5])
    const [, aBlue] = rgbToOklab(divergingScale.at(0.1))
    const [, aRed] = rgbToOklab(divergingScale.at(0.9))
    expect(aRed).toBeGreaterThan(aBlue) // red pole is warm, blue pole cool
  })

  it('LUTs have 256 opaque entries', () => {
    expect(blueScale.lut.length).toBe(1024)
    expect(blueScale.lut[3]).toBe(255)
    expect(Array.from(blueScale.lut.slice(1020, 1023))).toEqual(hexToRgb('#fde725'))
  })

  it('ranges and ticks are rounded', () => {
    expect(niceCeil(87)).toBe(100)
    expect(niceCeil(0.37)).toBe(0.4)
    expect(ticks(0, 100, 5)).toEqual([0, 25, 50, 75, 100])
    const field = Float32Array.from({ length: 1000 }, (_, i) => (i === 3 ? NaN : (46 * i) / 999))
    expect(magnitudeRange(field)).toEqual([0, 50]) // 99.5th percentile, rounded up
    const diff = Float32Array.from({ length: 1001 }, (_, i) =>
      i === 7 ? NaN : -12 + (24 * i) / 1000,
    )
    expect(symmetricRange(diff)).toBe(15) // 98th percentile of |value|, rounded up
  })

  it('maps Kp to storm levels', () => {
    expect(kpLevel(2).key).toBe('quiet')
    expect(kpLevel(4.3).key).toBe('active')
    expect(kpLevel(5).g).toBe('G1')
    expect(kpLevel(9).g).toBe('G5')
  })
})
