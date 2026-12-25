import { describe, expect, it } from 'vitest'
import { decodeHash, defaultState, encodeHash } from './viewState'

describe('view state in the URL', () => {
  it('round-trips through the hash', () => {
    const s = {
      ...defaultState('tr'),
      dataset: 'storm-2024-05__observed__2.5x5',
      epoch: 42,
      variable: 'fof2' as const,
      layers: { ...defaultState('en').layers, volume: true, delta: true, grid: false },
      deltaMode: 'pct' as const,
      exaggeration: 6,
      station: { lat: 39.93, lon: 32.85 },
      camera: { lat: 35.2, lon: 30.1, dist: 2.75 },
      view: '2d' as const,
    }
    const back = decodeHash(encodeHash(s), defaultState('en'))
    expect(back).toEqual(s)
  })

  it('ignores malformed values', () => {
    const base = defaultState('en')
    const s = decodeHash('#t=-3&v=bogus&ex=99&st=abc&ne=13,9&lang=de', base)
    expect(s).toEqual(base)
  })
})
