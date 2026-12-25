// The C5 client benchmark for this app (docs/benchmarks/procedure.md): open the client with `?bench`
// in the query string; once the data is on screen it runs the shared harness on the real renderer
// and offers the result as JSON.
import { collectEnvironment, runBenchmark, type BenchResult } from '../../tools/bench/harness.js'
import type { IonosphereRenderer } from './renderer/GlobeRenderer'

export type { BenchResult }

export function benchRequested(): boolean {
  return typeof location !== 'undefined' && new URLSearchParams(location.search).has('bench')
}

export async function runClientBenchmark(
  renderer: IonosphereRenderer,
  page: Record<string, unknown>,
): Promise<BenchResult> {
  const hooks = renderer.benchmark()
  const frames = Number(new URLSearchParams(location.search).get('frames')) || 600
  const result = await runBenchmark({
    label: 'threejs-ionolander',
    frames,
    setCamera: hooks.setCamera,
    renderFrame: hooks.renderFrame,
    finishFrame: hooks.finishFrame,
    environment: collectEnvironment(hooks.gl),
    page: { ...page, canvas: [hooks.gl?.drawingBufferWidth, hooks.gl?.drawingBufferHeight] },
  })
  ;(window as unknown as { __ionolanderBench?: BenchResult }).__ionolanderBench = result
  return result
}

/** Saves the result where docs/benchmarks/procedure.md expects it to be copied from. */
export function downloadResult(result: BenchResult): void {
  const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `threejs-ionolander-${result.measuredAt.slice(0, 19).replace(/[:T]/g, '-')}.json`
  a.click()
  URL.revokeObjectURL(a.href)
}
