import type { ColorScale } from '../lib/colormap'
import { ticks } from '../lib/colormap'
import { formatNumber, formatTick } from '../lib/format'

interface Props {
  scale: ColorScale
  range: [number, number]
  unit: string
  label: string
  symmetric?: boolean
}

/** Continuous colour legend: gradient, rounded ticks, unit and a label naming the variable. */
export function ColorBar({ scale, range, unit, label, symmetric }: Props) {
  const [lo, hi] = range
  const values = !(hi > lo) ? [lo] : symmetric ? [lo, lo / 2, 0, hi / 2, hi] : ticks(lo, hi, 5)
  return (
    <figure
      className="colorbar"
      aria-label={`${label}: ${formatNumber(lo)} – ${formatNumber(hi)} ${unit}`}
    >
      <figcaption>
        <span>{label}</span>
        <span className="unit">{unit}</span>
      </figcaption>
      <div className="colorbar-ramp" style={{ background: scale.css }} />
      <div className="colorbar-ticks">
        {values.map((v, i) => (
          <span key={i} style={{ left: `${((v - lo) / (hi - lo || 1)) * 100}%` }}>
            {formatTick(v)}
          </span>
        ))}
      </div>
    </figure>
  )
}
