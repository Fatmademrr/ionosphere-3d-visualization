import { describe, expect, it } from 'vitest'
import { loadConfig, normalizeBaseUrl } from './config'

describe('config', () => {
  it('strips trailing slashes', () => {
    expect(normalizeBaseUrl('http://api.test///')).toBe('http://api.test')
  })

  it('falls back to the same origin when the variable is unset', () => {
    expect(loadConfig({} as ImportMetaEnv).apiBaseUrl).toBe('')
    expect(loadConfig({ VITE_API_BASE_URL: '  ' } as ImportMetaEnv).apiBaseUrl).toBe('')
  })

  it('uses VITE_API_BASE_URL when provided', () => {
    const env = { VITE_API_BASE_URL: ' https://ionolander.example/api/ ' } as ImportMetaEnv
    expect(loadConfig(env).apiBaseUrl).toBe('https://ionolander.example/api')
  })

  it('reads the data mode (static build reads exported files)', () => {
    expect(loadConfig({} as ImportMetaEnv).dataMode).toBe('api')
    expect(loadConfig({ VITE_DATA_MODE: 'static' } as ImportMetaEnv).dataMode).toBe('static')
  })
})
