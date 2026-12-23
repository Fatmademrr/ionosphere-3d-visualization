/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the IONOLANDER REST API, without trailing slash. */
  readonly VITE_API_BASE_URL?: string
  /** 'static' = read the exported files in static-data/ instead of calling the API. */
  readonly VITE_DATA_MODE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
