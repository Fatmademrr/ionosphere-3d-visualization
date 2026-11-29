import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'

describe('App', () => {
  it('renders the full-screen canvas container', () => {
    render(<App />)
    expect(screen.getByTestId('canvas-container')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'IONOLANDER' })).toBeInTheDocument()
  })
})
