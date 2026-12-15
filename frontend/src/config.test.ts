import { describe, expect, it } from 'vitest'
import { loadConfig, normalizeBaseUrl } from './config'

describe('config', () => {
  it('strips trailing slashes', () => {
    expect(normalizeBaseUrl('http://api.test///')).toBe('http://api.test')
  })

  it('falls back to the local API when the variable is unset', () => {
    expect(loadConfig({} as ImportMetaEnv).apiBaseUrl).toBe('http://localhost:8000')
  })

  it('uses VITE_API_BASE_URL when provided', () => {
    const env = { VITE_API_BASE_URL: ' https://ionolander.example/api/ ' } as ImportMetaEnv
    expect(loadConfig(env).apiBaseUrl).toBe('https://ionolander.example/api')
  })
})
