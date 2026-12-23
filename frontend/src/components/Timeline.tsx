import { useMemo, useState } from 'react'
import type { Timeline as TimelineData } from '../api/types'
import { useT } from '../i18n/useT'
import { kpLevel, niceCeil, SERIES, ticks } from '../lib/colormap'
import { formatNumber, formatTick, shortTime } from '../lib/format'
import { useElementWidth } from '../lib/useElementWidth'

interface Props {
  data: TimelineData | null
  times: string[]
  epoch: number
  playing: boolean
  speed: number
  onEpoch: (epoch: number) => void
  onPlay: (playing: boolean) => void
  onSpeed: (speed: number) => void
  /** Show the Kp / global VTEC chart above the scrubber. */
  expanded: boolean
  onToggle: () => void
}

const KP_H = 46
const LINE_H = 40
const PAD_L = 64
const PAD_R = 8
const SVG_H = KP_H + LINE_H + 24
/** half the range thumb, so the thumb centre lines up with the plot's time axis */
const THUMB_R = 7

/**
 * The time axis of the event: Kp as 3-hour bars coloured by storm level (status colours, always
 * with a label), the area-mean VTEC as its own small line chart below (no second y-axis), a
 * playhead, and the playback controls.
 */
export function Timeline({
  data,
  times,
  epoch,
  playing,
  speed,
  onEpoch,
  onPlay,
  onSpeed,
  expanded,
  onToggle,
}: Props) {
  const t = useT()
  const [hover, setHover] = useState<number | null>(null)
  const [plotRef, measured] = useElementWidth<HTMLDivElement>()
  const W = measured || 1000
  const n = times.length
  const x = (i: number) => PAD_L + ((W - PAD_L - PAD_R) * i) / Math.max(1, n - 1)
  const bars = useMemo(() => {
    if (!data) return []
    const out: { i0: number; i1: number; kp: number }[] = []
    data.kp.forEach((kp, i) => {
      const hour = Number(times[i]?.slice(11, 13))
      const startOfBin = hour % 3 === 0 && times[i]?.slice(14, 16) === '00'
      if (kp === null) return
      if (!out.length || startOfBin) out.push({ i0: i, i1: i, kp })
      else out[out.length - 1].i1 = i
    })
    return out
  }, [data, times])
  const mean = data?.vtec_mean ?? []
  const meanTop = niceCeil(Math.max(1, ...mean.filter((v): v is number => v !== null)))
  const meanTicks = ticks(0, meanTop, 3)
  const yMean = (v: number) => KP_H + 12 + (LINE_H - 8) * (1 - v / meanTop)
  const yKp = (kp: number) => KP_H - 2 - ((KP_H - 8) * kp) / 9
  let meanPath = ''
  mean.forEach((v, i) => {
    if (v === null) return
    meanPath += `${meanPath ? 'L' : 'M'}${x(i).toFixed(1)},${yMean(v).toFixed(1)}`
  })

  const indexAt = (event: React.PointerEvent<SVGRectElement>) => {
    const rect = event.currentTarget.ownerSVGElement?.getBoundingClientRect()
    if (!rect) return null
    const px = ((event.clientX - rect.left) / rect.width) * W
    return Math.max(0, Math.min(n - 1, Math.round(((px - PAD_L) / (W - PAD_L - PAD_R)) * (n - 1))))
  }
  const hk = hover !== null && data ? data.kp[hover] : null
  const level = kpLevel(hk ?? 0)

  return (
    <section className={`timeline ${expanded ? 'expanded' : ''}`} aria-label="timeline">
      <div className="timeline-controls">
        <button
          type="button"
          className="icon-btn"
          onClick={() => onEpoch(Math.max(0, epoch - 1))}
          title={t('stepBack')}
          aria-label={t('stepBack')}
        >
          ⏮
        </button>
        <button
          type="button"
          className="icon-btn play"
          onClick={() => onPlay(!playing)}
          title={playing ? t('pause') : t('play')}
          aria-label={playing ? t('pause') : t('play')}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <button
          type="button"
          className="icon-btn"
          onClick={() => onEpoch(Math.min(n - 1, epoch + 1))}
          title={t('stepForward')}
          aria-label={t('stepForward')}
        >
          ⏭
        </button>
        <label className="speed">
          <span>{t('speed')}</span>
          <select value={speed} onChange={(e) => onSpeed(Number(e.target.value))}>
            {[0.5, 1, 2, 4].map((s) => (
              <option key={s} value={s}>
                {s}×
              </option>
            ))}
          </select>
        </label>
        <div className="timeline-now">
          <strong>{shortTime(times[epoch], true)}</strong>
          <span>
            {epoch + 1}/{n}
          </span>
        </div>
        <button
          type="button"
          className={`chart-toggle ${expanded ? 'active' : ''}`}
          onClick={onToggle}
          aria-expanded={expanded}
        >
          {t('timelineChart')} {expanded ? '▾' : '▴'}
        </button>
        {expanded && (
          <div className="kp-legend" aria-label="Kp">
            {(['quiet', 'active', 'minor', 'severe'] as const).map((key) => {
              const sample = { quiet: 2, active: 4, minor: 5, severe: 8 }[key]
              return (
                <span key={key} className="legend-item">
                  <i style={{ background: kpLevel(sample).color }} />
                  {t(key === 'minor' ? 'minor' : key)}
                </span>
              )
            })}
          </div>
        )}
      </div>
      {expanded && (
        <div className="timeline-plot" ref={plotRef}>
          <svg
            viewBox={`0 0 ${W} ${SVG_H}`}
            width={W}
            height={SVG_H}
            role="img"
            aria-label="Kp and global mean VTEC"
          >
            {[3, 6, 9].map((k) => (
              <g key={k}>
                <line className="grid" x1={PAD_L} x2={W - PAD_R} y1={yKp(k)} y2={yKp(k)} />
                <text className="tick" x={PAD_L - 6} y={yKp(k) + 3} textAnchor="end">
                  {k}
                </text>
              </g>
            ))}
            <text className="tick unit" x={2} y={yKp(6) + 3}>
              Kp
            </text>
            {bars.map((b) => {
              const x0 = x(b.i0) + 1
              const x1 = x(Math.min(n - 1, b.i1 + 1)) - 1
              const top = yKp(b.kp)
              const base = KP_H - 2
              const w = Math.max(1, x1 - x0)
              const r = Math.min(4, w / 2, base - top)
              return (
                <path
                  key={b.i0}
                  d={`M${x0},${base}V${top + r}Q${x0},${top} ${x0 + r},${top}H${x0 + w - r}Q${x0 + w},${top} ${x0 + w},${top + r}V${base}Z`}
                  fill={kpLevel(b.kp).color}
                  opacity={hover !== null && (hover < b.i0 || hover > b.i1) ? 0.55 : 1}
                />
              )
            })}
            <line className="axis" x1={PAD_L} x2={W - PAD_R} y1={KP_H - 2} y2={KP_H - 2} />
            {meanTicks.map((v) => (
              <text key={v} className="tick" x={PAD_L - 6} y={yMean(v) + 3} textAnchor="end">
                {formatTick(v)}
              </text>
            ))}
            <text className="tick unit" x={2} y={yMean(meanTop / 2) + 3}>
              TECU
            </text>
            <path d={meanPath} fill="none" stroke={SERIES[0]} strokeWidth={2} />
            {times.map((iso, i) =>
              iso.endsWith('T00:00:00Z') ? (
                <g key={iso}>
                  <line className="grid" x1={x(i)} x2={x(i)} y1={0} y2={KP_H + LINE_H + 8} />
                  <text className="tick" x={x(i) + 4} y={SVG_H - 4}>
                    {iso.slice(0, 10)}
                  </text>
                </g>
              ) : null,
            )}
            <line className="playhead" x1={x(epoch)} x2={x(epoch)} y1={0} y2={KP_H + LINE_H + 10} />
            {hover !== null && (
              <line
                className="crosshair"
                x1={x(hover)}
                x2={x(hover)}
                y1={0}
                y2={KP_H + LINE_H + 10}
              />
            )}
            <rect
              className="hit"
              x={PAD_L}
              y={0}
              width={W - PAD_L}
              height={SVG_H}
              onPointerMove={(e) => setHover(indexAt(e))}
              onPointerLeave={() => setHover(null)}
              onClick={(e) => {
                const i = indexAt(e as unknown as React.PointerEvent<SVGRectElement>)
                if (i !== null) onEpoch(i)
              }}
            />
          </svg>
          {hover !== null && data && (
            <div className="tooltip" style={{ left: `${(x(hover) / W) * 100}%` }}>
              <div className="tooltip-title">{shortTime(times[hover], true)}</div>
              <div className="tooltip-row">
                <i className="status-dot" style={{ background: level.color }} />
                <strong>Kp {formatNumber(hk)}</strong>
                <span>
                  {t(level.key)} {level.g}
                </span>
              </div>
              <div className="tooltip-row">
                <strong>{formatNumber(data.vtec_mean[hover])} TECU</strong>
                <span>{t('globalMean')}</span>
              </div>
              <div className="tooltip-row">
                <strong>{formatNumber(data.dst[hover])} nT</strong>
                <span>Dst</span>
              </div>
            </div>
          )}
        </div>
      )}
      <input
        className="scrubber"
        style={{
          marginLeft: PAD_L - THUMB_R,
          width: `calc(100% - ${PAD_L + PAD_R - 2 * THUMB_R}px)`,
        }}
        type="range"
        min={0}
        max={Math.max(0, n - 1)}
        value={epoch}
        onChange={(e) => onEpoch(Number(e.target.value))}
        aria-label={t('time')}
      />
    </section>
  )
}
