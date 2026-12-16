/** Runtime configuration read from Vite environment variables. */

/** Same origin: the dev server proxies /api, and `ionolander serve` hosts the built client. */
const DEFAULT_API_BASE_URL = ''

export interface AppConfig {
  /** Base URL of the REST API, without a trailing slash ('' = the page's own origin). */
  apiBaseUrl: string
}

/** Strip trailing slashes so callers can always append `/path`. */
export function normalizeBaseUrl(url: string): string {
  return url.replace(/\/+$/, '')
}

export function loadConfig(env: ImportMetaEnv = import.meta.env): AppConfig {
  const raw = env.VITE_API_BASE_URL?.trim()
  return { apiBaseUrl: normalizeBaseUrl(raw ? raw : DEFAULT_API_BASE_URL) }
}

export const config: AppConfig = loadConfig()
