import { useState } from 'react'
import { SERIES } from '../../lib/colormap'
import { formatDensity } from '../../lib/format'

interface Props {
  alt: number[]
  ne: (number | null)[]
  hmf2: number | null
  label: string
  altitudeLabel: string
  tableLabel: string
}

const W = 340
const H = 226
const PAD = { left: 40, right: 14, top: 22, bottom: 36 }
const LOG_MIN = 9
const LOG_MAX = 13

/** Ne(h) on a log axis (x) against altitude (y), with the hmF2 reference line and a table view. */
export function ProfileChart({ alt, ne, hmf2, label, altitudeLabel, tableLabel }: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const top = alt[alt.length - 1] ?? 1000
  const bottom = alt[0] ?? 80
  const x = (v: number) =>
    PAD.left +
    ((W - PAD.left - PAD.right) * (Math.log10(Math.max(v, 10 ** LOG_MIN)) - LOG_MIN)) /
      (LOG_MAX - LOG_MIN)
  const y = (h: number) => PAD.top + ((H - PAD.top - PAD.bottom) * (top - h)) / (top - bottom || 1)
  let d = ''
  ne.forEach((v, i) => {
    if (v === null || v <= 0) return
    d += `${d ? 'L' : 'M'}${x(v).toFixed(1)},${y(alt[i]).toFixed(1)}`
  })
  const altTicks = [100, 200, 300, 400, 600, 800, 1000].filter((h) => h >= bottom && h <= top)
  const onMove = (event: React.PointerEvent<SVGRectElement>) => {
    const rect = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!rect) return
    const py = ((event.clientY - rect.top) / rect.height) * H
    const h = top - ((py - PAD.top) / (H - PAD.top - PAD.bottom)) * (top - bottom)
    let best = 0
    alt.forEach((a, i) => {
      if (Math.abs(a - h) < Math.abs(alt[best] - h)) best = i
    })
    setHover(best)
  }

  return (
    <div className="chart">
      <div className="chart-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
          {[9, 10, 11, 12, 13].map((e) => (
            <g key={e}>
              <line
                className="grid"
                x1={x(10 ** e)}
                x2={x(10 ** e)}
                y1={PAD.top}
                y2={H - PAD.bottom}
              />
              <text className="tick" x={x(10 ** e)} y={H - PAD.bottom + 13} textAnchor="middle">
                10{['⁹', '¹⁰', '¹¹', '¹²', '¹³'][e - 9]}
              </text>
            </g>
          ))}
          {altTicks.map((h) => (
            <text key={h} className="tick" x={PAD.left - 4} y={y(h) + 3} textAnchor="end">
              {h}
            </text>
          ))}
          <text className="tick unit" x={PAD.left} y={PAD.top - 9} textAnchor="middle">
            km
          </text>
          <text
            className="tick unit"
            x={(PAD.left + W - PAD.right) / 2}
            y={H - 5}
            textAnchor="middle"
          >
            Ne (m⁻³, log)
          </text>
          <line className="axis" x1={PAD.left} x2={PAD.left} y1={PAD.top} y2={H - PAD.bottom} />
          {hmf2 !== null && (
            <g>
              <line
                className="ref-line"
                x1={PAD.left}
                x2={W - PAD.right}
                y1={y(hmf2)}
                y2={y(hmf2)}
              />
              <text className="tick ref-label" x={PAD.left + 4} y={y(hmf2) - 4}>
                hmF2 {hmf2.toFixed(0)} km
              </text>
            </g>
          )}
          <path
            d={d}
            fill="none"
            stroke={SERIES[0]}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          {hover !== null && ne[hover] !== null && (
            <g>
              <line
                className="crosshair"
                x1={PAD.left}
                x2={W - PAD.right}
                y1={y(alt[hover])}
                y2={y(alt[hover])}
              />
              <circle
                cx={x(ne[hover] as number)}
                cy={y(alt[hover])}
                r={4}
                fill={SERIES[0]}
                stroke="var(--surface)"
                strokeWidth={2}
              />
            </g>
          )}
          <rect
            className="hit"
            x={PAD.left}
            y={0}
            width={W - PAD.left}
            height={H}
            onPointerMove={onMove}
            onPointerLeave={() => setHover(null)}
          />
        </svg>
        {hover !== null && (
          <div className="tooltip" style={{ left: '60%', top: `${(y(alt[hover]) / H) * 100}%` }}>
            <div className="tooltip-row">
              <strong>{formatDensity(ne[hover])} m⁻³</strong>
              <span>
                {altitudeLabel} {alt[hover]} km
              </span>
            </div>
          </div>
        )}
      </div>
      <details className="chart-table">
        <summary>{tableLabel}</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{altitudeLabel} (km)</th>
                <th>Ne (m⁻³)</th>
              </tr>
            </thead>
            <tbody>
              {alt.map((a, i) => (
                <tr key={a}>
                  <td>{a}</td>
                  <td>{formatDensity(ne[i])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
}
