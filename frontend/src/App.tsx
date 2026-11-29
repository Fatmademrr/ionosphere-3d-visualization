import { config } from './config'
import { CanvasContainer } from './renderer/CanvasContainer'

export default function App() {
  return (
    <main className="app">
      <CanvasContainer />
      <header className="app-title">
        <h1>IONOLANDER</h1>
        <p>3D/4D ionosphere visualization (placeholder). API: {config.apiBaseUrl}</p>
      </header>
    </main>
  )
}
