import { describe, expect, it } from 'vitest'
import { formatDensity, formatNumber, formatTick } from './format'

describe('formatTick', () => {
  it('drops padding zeros', () => {
    expect(formatTick(0)).toBe('0')
    expect(formatTick(25)).toBe('25')
    expect(formatTick(2.5)).toBe('2.5')
    expect(formatTick(-50)).toBe('-50')
    expect(formatTick(0.25)).toBe('0.25')
  })

  it('switches to exponents for very large or small values', () => {
    expect(formatTick(1e6)).toBe('1.0e6')
    expect(formatTick(2e-4)).toBe('2.0e-4')
    expect(formatTick(Number.NaN)).toBe('')
  })
})

describe('formatNumber', () => {
  it('keeps three significant figures for readouts', () => {
    expect(formatNumber(12.94)).toBe('12.9')
    expect(formatNumber(164.6)).toBe('165')
    expect(formatNumber(null)).toBe('–')
  })
})

describe('formatDensity', () => {
  it('writes a mantissa and a superscript exponent', () => {
    expect(formatDensity(8.81e11)).toBe('8.81×10¹¹')
  })
})
