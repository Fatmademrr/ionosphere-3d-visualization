import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

function mockApi(routes: Record<string, unknown>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    const path = url.replace(/^https?:\/\/[^/]+/, '').split('?')[0]
    const body = routes[path]
    if (body === undefined)
      return new Response(JSON.stringify({ detail: 'not found' }), { status: 404 })
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const health = {
  status: 'ok',
  version: '0.1.0',
  device: 'cpu',
  datasets: 0,
  data_dir: '/tmp',
  readonly: false,
  hint: 'x',
}

afterEach(() => {
  vi.unstubAllGlobals()
  history.replaceState(null, '', '/')
})

describe('App', () => {
  it('offers to build demo data when the catalogue is empty', async () => {
    mockApi({ '/api/health': health, '/api/events': [], '/api/datasets': [] })
    render(<App />)
    expect(screen.getByTestId('canvas-container')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'IONOLANDER' })).toBeInTheDocument()
    expect(
      await screen.findByRole('button', { name: /Build demo data|Demo verisi oluştur/ }),
    ).toBeInTheDocument()
  })

  it('hides the build button on a read-only server', async () => {
    mockApi({
      '/api/health': { ...health, readonly: true },
      '/api/events': [],
      '/api/datasets': [],
    })
    render(<App />)
    await screen.findByRole('heading', {
      name: /No processed datasets yet|Henüz işlenmiş veri seti yok/,
    })
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /Build demo data|Demo verisi/ })).toBeNull(),
    )
  })

  it('shows the API error when the backend is down', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))),
    )
    render(<App />)
    expect(await screen.findByText('Failed to fetch')).toBeInTheDocument()
  })
})
