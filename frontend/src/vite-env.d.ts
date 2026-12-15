/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the IONOLANDER REST API, without trailing slash. */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
