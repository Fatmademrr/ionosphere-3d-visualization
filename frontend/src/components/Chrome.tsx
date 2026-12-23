/** The command-centre frame: top status bar, navigation pad, ticker, cursor readout, empty state. */

import type { ReactNode } from 'react'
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
  onCsv: (() => void) | null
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
        <svg className="logo-mark" viewBox="0 0 68 60" aria-hidden="true">
          <circle
            cx="34"
            cy="30"
            r="27"
            fill="none"
            stroke="var(--ion)"
            strokeWidth="3"
            opacity="0.55"
          />
          <g
            fill="none"
            stroke="var(--accent)"
            strokeWidth="3.2"
            strokeLinejoin="round"
            strokeLinecap="round"
          >
            <path d="M28 21 L30 15 H38 L40 21" fill="var(--surface-raised)" />
            <path d="M14 21 H54 L58 25 V33 L54 37 H14 L10 33 V25 Z" fill="var(--surface-raised)" />
            <path d="M17 37 L11 47 M51 37 L57 47 M8 47.5 H14 M54 47.5 H60" />
            <line x1="34" y1="15" x2="34" y2="9" />
          </g>
          <circle cx="34" cy="7.5" r="2.6" fill="var(--ion)" />
          <path d="M22 29 H46" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" />
        </svg>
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
        {p.onCsv && (
          <button type="button" className="btn" onClick={p.onCsv}>
            ⤓ {t('exportCsv')}
          </button>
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

interface DockProps {
  panel: 'layers' | 'info' | null
  onPanel: (panel: 'layers' | 'info') => void
  hasLocation: boolean
  locationOpen: boolean
  onLocation: () => void
}

/** Vertical dock on the left edge: opens the layer panel, the dataset card and the location card. */
export function Dock({ panel, onPanel, hasLocation, locationOpen, onLocation }: DockProps) {
  const t = useT()
  const item = (
    key: string,
    active: boolean,
    label: string,
    icon: ReactNode,
    onClick: () => void,
    disabled = false,
  ) => (
    <button
      key={key}
      type="button"
      className={`dock-btn ${active ? 'active' : ''}`}
      onClick={onClick}
      disabled={disabled}
      aria-pressed={active}
      aria-label={label}
      title={label}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {icon}
      </svg>
    </button>
  )
  return (
    <nav className="dock" aria-label="panels">
      {item(
        'layers',
        panel === 'layers',
        t('dockLayers'),
        <g fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
          <path d="M12 4 3 8.5l9 4.5 9-4.5z" />
          <path d="m3 12.5 9 4.5 9-4.5" />
          <path d="m3 16.5 9 4.5 9-4.5" />
        </g>,
        () => onPanel('layers'),
      )}
      {item(
        'info',
        panel === 'info',
        t('dockInfo'),
        <g fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="12" cy="12" r="8.5" />
          <path d="M12 11v5.5M12 7.6v.4" />
        </g>,
        () => onPanel('info'),
      )}
      {item(
        'location',
        hasLocation && locationOpen,
        t('dockLocation'),
        <g fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="12" cy="10" r="3" />
          <path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z" />
        </g>,
        onLocation,
        !hasLocation,
      )}
    </nav>
  )
}
