/** The command-centre frame: top status bar, navigation pad, ticker, cursor readout, empty state. */

import type { DatasetEntry, EventInfo, Timeline } from '../api/types'
import { useT } from '../i18n/useT'
import { kpLevel } from '../lib/colormap'
import { formatNumber, utcClock } from '../lib/format'
import { formatLatLon, PLACES } from '../lib/geo'

interface TopBarProps {
  events: EventInfo[]
  datasets: DatasetEntry[]
  dataset: DatasetEntry | null
  timeline: Timeline | null
  epoch: number
  time: string | undefined
  device: string | null
  online: boolean
  lang: 'en' | 'tr'
  view: '3d' | '2d'
  onDataset: (id: string) => void
  onLang: () => void
  onView: (view: '3d' | '2d') => void
  onPng: () => void
  csvUrl: string | null
  onShare: () => void
  shared: boolean
}

export function TopBar(p: TopBarProps) {
  const t = useT()
  const kp = p.timeline?.kp[p.epoch] ?? null
  const level = kpLevel(kp ?? 0)
  const event = p.events.find((e) => e.id === p.dataset?.event_id)
  return (
    <header className="topbar">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          ◎
        </span>
        <div>
          <h1>IONOLANDER</h1>
          <p>{t('appSubtitle')}</p>
        </div>
      </div>
      <label className="picker">
        <span>{t('dataset')}</span>
        <select value={p.dataset?.id ?? ''} onChange={(e) => p.onDataset(e.target.value)}>
          {p.events.map((ev) => (
            <optgroup
              key={ev.id}
              label={`${ev.name} (${ev.type === 'storm' ? t('storm') : t('quietDay')})`}
            >
              {p.datasets
                .filter((d) => d.event_id === ev.id)
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {ev.start}
                    {ev.end !== ev.start ? ` … ${ev.end.slice(5)}` : ''} ·{' '}
                    {d.kind === 'demo' ? t('demo') : t('observed')} · {d.grid}
                  </option>
                ))}
            </optgroup>
          ))}
        </select>
      </label>
      {p.dataset?.kind === 'demo' && <span className="badge demo">{t('demoBadge')}</span>}
      <div className="clock" aria-live="polite">
        <span className="clock-time">{utcClock(p.time)}</span>
        <span className="clock-date">{p.time?.slice(0, 10)} UTC</span>
      </div>
      <div className="indices">
        <span className="index">
          <i className="status-dot" style={{ background: level.color }} />
          Kp <strong>{formatNumber(kp)}</strong>
          <small>
            {t(level.key)} {level.g}
          </small>
        </span>
        <span className="index dst">
          Dst <strong>{formatNumber(p.timeline?.dst[p.epoch] ?? null, 0)}</strong>
          <small>nT</small>
        </span>
        <span className="index f107">
          F10.7 <strong>{formatNumber(p.timeline?.f107[p.epoch] ?? null, 0)}</strong>
          <small>sfu</small>
        </span>
      </div>
      <div className="topbar-right">
        <div className="segmented" role="group" aria-label="view">
          {(['3d', '2d'] as const).map((v) => (
            <button
              key={v}
              type="button"
              className={p.view === v ? 'active' : ''}
              onClick={() => p.onView(v)}
            >
              {t(v === '3d' ? 'view3d' : 'view2d')}
            </button>
          ))}
        </div>
        <button type="button" className="btn" onClick={p.onPng}>
          ⤓ {t('exportPng')}
        </button>
        {p.csvUrl && (
          <a className="btn" href={p.csvUrl} download>
            ⤓ {t('exportCsv')}
          </a>
        )}
        <button
          type="button"
          className="btn"
          onClick={p.onShare}
          title={t('share')}
          aria-label={p.shared ? t('copied') : t('share')}
        >
          {p.shared ? '✓' : '⧉'}{' '}
          <span className="btn-label">{p.shared ? t('copied') : t('share')}</span>
        </button>
        <button type="button" className="btn" onClick={p.onLang} aria-label={t('language')}>
          {p.lang === 'en' ? 'TR' : 'EN'}
        </button>
        <span
          className={`status ${p.online ? 'ok' : 'down'}`}
          title={p.online ? t('apiOnline') : t('apiOffline')}
        >
          <i className="status-dot" />
          {p.device ? p.device.toUpperCase() : '—'}
        </span>
      </div>
      {event && <span className="sr-only">{event.name}</span>}
    </header>
  )
}

interface NavProps {
  onZoom: (factor: number) => void
  onReset: () => void
  onSpin: () => void
  spinning: boolean
  onFly: (lat: number, lon: number) => void
}

export function NavPad({ onZoom, onReset, onSpin, spinning, onFly }: NavProps) {
  const t = useT()
  return (
    <div className="navpad" role="toolbar" aria-label="navigation">
      <button
        type="button"
        onClick={() => onZoom(0.8)}
        title={t('navZoomIn')}
        aria-label={t('navZoomIn')}
      >
        +
      </button>
      <button
        type="button"
        onClick={() => onZoom(1.25)}
        title={t('navZoomOut')}
        aria-label={t('navZoomOut')}
      >
        −
      </button>
      <button type="button" onClick={onReset} title={t('navReset')} aria-label={t('navReset')}>
        ⌂
      </button>
      <button
        type="button"
        className={spinning ? 'active' : ''}
        onClick={onSpin}
        title={t('navSpin')}
        aria-label={t('navSpin')}
      >
        ⟳
      </button>
      <select
        aria-label="fly to"
        value=""
        onChange={(e) => {
          const place = PLACES.find((pl) => pl.name === e.target.value)
          if (place) onFly(place.lat, place.lon)
        }}
      >
        <option value="">⌖</option>
        {PLACES.map((pl) => (
          <option key={pl.name} value={pl.name}>
            {pl.name}
          </option>
        ))}
      </select>
    </div>
  )
}

export function Ticker({ items }: { items: string[] }) {
  const t = useT()
  if (!items.length) return null
  const text = items.join('   ◆   ')
  return (
    <div className="ticker" aria-label={t('ticker')}>
      <span className="ticker-label">{t('ticker')}</span>
      <div className="ticker-track">
        <span className="ticker-text">{text}</span>
        <span className="ticker-text" aria-hidden="true">
          {text}
        </span>
      </div>
    </div>
  )
}

export function CursorReadout({
  point,
  value,
  units,
  label,
}: {
  point: { lat: number; lon: number } | null
  value: number
  units: string
  label: string
}) {
  const t = useT()
  if (!point) return null
  return (
    <div className="readout" aria-live="off">
      <span className="readout-label">{t('cursor')}</span>
      <span className="mono">{formatLatLon(point.lat, point.lon)}</span>
      <strong>
        {Number.isFinite(value) ? formatNumber(value) : t('noValue')}{' '}
        {Number.isFinite(value) ? units : ''}
      </strong>
      <span className="muted">{label}</span>
    </div>
  )
}

export function EmptyState({
  onBuild,
  building,
  error,
  readonly,
}: {
  onBuild: () => void
  building: boolean
  error: string | null
  readonly: boolean
}) {
  const t = useT()
  return (
    <div className="empty">
      <h2>{t('noData')}</h2>
      <p>{t('noDataHelp')}</p>
      {!readonly && (
        <button type="button" className="btn primary" onClick={onBuild} disabled={building}>
          {building ? t('building') : t('buildDemo')}
        </button>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  )
}
