import { useMemo, useState } from 'react'
import { ticks } from '../../lib/colormap'
import { formatNumber, formatTick, shortTime } from '../../lib/format'

export interface LineSeries {
  key: string
  label: string
  color: string
  values: (number | null)[]
  /** reference curve (quiet day): 1.5px dashed in the secondary ink, not a series colour */
  reference?: boolean
}

interface Props {
  times: string[]
  series: LineSeries[]
  unit: string
  current?: number
  onSelect?: (index: number) => void
  height?: number
  tableLabel: string
  timeLabel: string
  ariaLabel: string
}

const W = 340
const PAD = { left: 34, right: 10, top: 8, bottom: 20 }

/** Time series with a snapping crosshair, a tooltip listing every series, a legend and a table view. */
export function LineChart({
  times,
  series,
  unit,
  current,
  onSelect,
  height = 150,
  tableLabel,
  timeLabel,
  ariaLabel,
}: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const H = height
  const n = times.length
  const { lo, hi, yTicks } = useMemo(() => {
    const all = series.flatMap((s) =>
      s.values.filter((v): v is number => v !== null && Number.isFinite(v)),
    )
    if (!all.length) return { lo: 0, hi: 1, yTicks: [0, 1] }
    const min = Math.min(0, ...all)
    const max = Math.max(...all)
    const t = ticks(min, max * 1.05, 4)
    return { lo: Math.min(min, t[0]), hi: Math.max(max, t[t.length - 1]), yTicks: t }
  }, [series])
  const x = (i: number) => PAD.left + ((W - PAD.left - PAD.right) * i) / Math.max(1, n - 1)
  const y = (v: number) => PAD.top + (H - PAD.top - PAD.bottom) * (1 - (v - lo) / (hi - lo || 1))
  const path = (values: (number | null)[]) => {
    let d = ''
    let pen = false
    values.forEach((v, i) => {
      if (v === null || !Number.isFinite(v)) {
        pen = false
        return
      }
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
      pen = true
    })
    return d
  }
  const xTickIdx = useMemo(() => {
    const out: number[] = []
    const step = Math.max(1, Math.round(n / 4))
    for (let i = 0; i < n; i += step) out.push(i)
    return out
  }, [n])

  const indexAt = (event: React.PointerEvent<SVGRectElement>) => {
    const rect = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!rect) return null
    const px = ((event.clientX - rect.left) / rect.width) * W
    const i = Math.round(((px - PAD.left) / (W - PAD.left - PAD.right)) * (n - 1))
    return Math.max(0, Math.min(n - 1, i))
  }

  return (
    <div className="chart">
      <div className="chart-legend">
        {series.map((s) => (
          <span key={s.key} className="legend-item">
            <svg width="16" height="8" aria-hidden="true">
              <line
                x1="0"
                y1="4"
                x2="16"
                y2="4"
                stroke={s.reference ? 'var(--text-2)' : s.color}
                strokeWidth={s.reference ? 1.5 : 2}
                strokeDasharray={s.reference ? '4 3' : undefined}
              />
            </svg>
            {s.label}
          </span>
        ))}
      </div>
      <div className="chart-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}>
          {yTicks.map((t) => (
            <g key={t}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} />
              <text className="tick" x={PAD.left - 4} y={y(t) + 3} textAnchor="end">
                {formatTick(t)}
              </text>
            </g>
          ))}
          <line
            className="axis"
            x1={PAD.left}
            x2={W - PAD.right}
            y1={H - PAD.bottom}
            y2={H - PAD.bottom}
          />
          {xTickIdx.map((i) => (
            <text key={i} className="tick" x={x(i)} y={H - 6} textAnchor="middle">
              {shortTime(times[i])}
            </text>
          ))}
          <text className="tick unit" x={4} y={PAD.top + 6}>
            {unit}
          </text>
          {current !== undefined && current < n && (
            <line
              className="ref-line"
              x1={x(current)}
              x2={x(current)}
              y1={PAD.top}
              y2={H - PAD.bottom}
            />
          )}
          {series.map((s) => (
            <path
              key={s.key}
              d={path(s.values)}
              fill="none"
              stroke={s.reference ? 'var(--text-2)' : s.color}
              strokeWidth={s.reference ? 1.5 : 2}
              strokeDasharray={s.reference ? '6 4' : undefined}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
          ))}
          {hover !== null && (
            <g>
              <line
                className="crosshair"
                x1={x(hover)}
                x2={x(hover)}
                y1={PAD.top}
                y2={H - PAD.bottom}
              />
              {series.map((s) => {
                const v = s.values[hover]
                return v === null || !Number.isFinite(v) ? null : (
                  <circle
                    key={s.key}
                    cx={x(hover)}
                    cy={y(v)}
                    r={4}
                    fill={s.reference ? 'var(--text-2)' : s.color}
                    stroke="var(--surface)"
                    strokeWidth={2}
                  />
                )
              })}
            </g>
          )}
          <rect
            className="hit"
            x={PAD.left}
            y={0}
            width={W - PAD.left - PAD.right}
            height={H}
            onPointerMove={(e) => setHover(indexAt(e))}
            onPointerLeave={() => setHover(null)}
            onClick={(e) => {
              const i = indexAt(e as unknown as React.PointerEvent<SVGRectElement>)
              if (i !== null) onSelect?.(i)
            }}
          />
        </svg>
        {hover !== null && (
          <div className="tooltip" style={{ left: `${(x(hover) / W) * 100}%` }}>
            <div className="tooltip-title">{shortTime(times[hover], true)}</div>
            {series.map((s) => (
              <div key={s.key} className="tooltip-row">
                <svg width="12" height="6" aria-hidden="true">
                  <line
                    x1="0"
                    y1="3"
                    x2="12"
                    y2="3"
                    stroke={s.reference ? 'var(--text-2)' : s.color}
                    strokeWidth="2"
                  />
                </svg>
                <strong>{formatNumber(s.values[hover])}</strong>
                <span>{s.label}</span>
              </div>
            ))}
          </div>
        )}
      </div>
      <details className="chart-table">
        <summary>{tableLabel}</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{timeLabel}</th>
                {series.map((s) => (
                  <th key={s.key}>{s.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {times.map((t, i) => (
                <tr key={t}>
                  <td>{shortTime(t, true)}</td>
                  {series.map((s) => (
                    <td key={s.key}>{formatNumber(s.values[i])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  )
}
