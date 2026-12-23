import { describe, expect, it } from 'vitest'
import { STRINGS } from './strings'

describe('translations', () => {
  it('Turkish and English have the same keys and no empty strings', () => {
    expect(Object.keys(STRINGS.tr).sort()).toEqual(Object.keys(STRINGS.en).sort())
    for (const lang of ['en', 'tr'] as const) {
      for (const [key, value] of Object.entries(STRINGS[lang]))
        expect(value, `${lang}.${key}`).not.toBe('')
    }
  })
})
