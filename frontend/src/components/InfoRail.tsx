import type { DatasetDetail, Profile, Series, SkyMap } from '../api/types'
import { useT } from '../i18n/useT'
import { SERIES } from '../lib/colormap'
import { formatDensity, formatNumber, sourceLabel } from '../lib/format'
import { formatLatLon } from '../lib/geo'
import { LineChart, type LineSeries } from './charts/LineChart'
import { ProfileChart } from './charts/ProfileChart'
import { SkyPlot } from './charts/SkyPlot'

interface Props {
  detail: DatasetDetail | null
  epoch: number
  selected: { lat: number; lon: number } | null
  profile: Profile | null
  series: Series | null
  sky: SkyMap | null
  showSky: boolean
  onEpoch: (epoch: number) => void
  /** 'location': readout, profile, series and sky; 'dataset': provenance of the dataset. */
  part: 'location' | 'dataset'
  className: string
  onClose: () => void
}

function Stat({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">
        {value}
        {unit && <small> {unit}</small>}
      </span>
    </div>
  )
}

/** Right rail: the selected location (profile, time series, sky) and the dataset's provenance. */
export function InfoRail({
  detail,
  epoch,
  selected,
  profile,
  series,
  sky,
  showSky,
  onEpoch,
  part,
  className,
  onClose,
}: Props) {
  const t = useT()
  const sourceColor = (i: number) => SERIES[(i + 1) % SERIES.length]
  const lines: LineSeries[] = series
    ? [
        {
          key: 'merged',
          label: t('merged'),
          color: SERIES[0],
          values: series.series.vtec_volume ?? [],
        },
        ...Object.entries(series.products).map(([name, values], i) => ({
          key: name,
          label: sourceLabel(name),
          color: sourceColor(i),
          values,
        })),
        ...(series.reference?.series.vtec_volume
          ? [
              {
                key: 'quiet',
                label: t('quietRef'),
                color: '',
                values: series.reference.series.vtec_volume,
                reference: true,
              },
            ]
          : []),
      ]
    : []

  return (
    <aside
      className={`rail ${className}`}
      aria-label={t(part === 'location' ? 'selected' : 'info')}
    >
      <button type="button" className="panel-close" onClick={onClose} aria-label={t('close')}>
        ×
      </button>
      {part === 'location' && (
        <>
          <section className="panel">
            <h2 className="panel-title">{t('selected')}</h2>
            {!selected && <p className="hint">{t('clickHint')}</p>}
            {selected && (
              <>
                <p className="coords">{formatLatLon(selected.lat, selected.lon)}</p>
                {profile && (
                  <div className="stats">
                    <Stat label="VTEC" value={formatNumber(profile.vtec_volume)} unit="TECU" />
                    <Stat label="σ" value={formatNumber(profile.vtec_sigma)} unit="TECU" />
                    <Stat label="hmF2" value={formatNumber(profile.hmf2, 0)} unit="km" />
                    <Stat label="NmF2" value={formatDensity(profile.nmf2)} unit="m⁻³" />
                    <Stat label="foF2" value={formatNumber(profile.fof2)} unit="MHz" />
                    <Stat label={t('sources')} value={String(profile.n_products ?? 0)} />
                  </div>
                )}
              </>
            )}
          </section>

          {selected && profile && (
            <section className="panel">
              <h3 className="panel-title">{t('profile')}</h3>
              <ProfileChart
                alt={profile.alt}
                ne={profile.ne}
                hmf2={profile.hmf2}
                label={t('profile')}
                altitudeLabel={t('altitude')}
                tableLabel={t('showTable')}
              />
              <p className="estimate-note" role="note">
                {t('estimateNote')}
              </p>
            </section>
          )}

          {selected && series && (
            <section className="panel">
              <h3 className="panel-title">{t('series')}</h3>
              <LineChart
                times={series.time}
                series={lines}
                unit="TECU"
                current={epoch}
                onSelect={onEpoch}
                tableLabel={t('showTable')}
                timeLabel={t('time')}
                ariaLabel={t('series')}
              />
            </section>
          )}

          {selected && showSky && sky && (
            <section className="panel">
              <h3 className="panel-title">{t('sky')}</h3>
              <SkyPlot
                sky={sky}
                labels={{
                  stec: t('stec'),
                  delay: t('delay'),
                  azimuth: t('azimuth'),
                  elevation: t('elevation'),
                }}
              />
            </section>
          )}
        </>
      )}

      {part === 'dataset' && detail && (
        <section className="panel">
          <h3 className="panel-title">{t('info')}</h3>
          <dl className="facts">
            <dt>{t('sources')}</dt>
            <dd>{detail.sources.map(sourceLabel).join(', ')}</dd>
            <dt>{t('reference')}</dt>
            <dd>{detail.reference}</dd>
            <dt>{t('bias')}</dt>
            <dd>
              {Object.entries(detail.bias)
                .map(([k, v]) => `${sourceLabel(k)} ${v >= 0 ? '+' : ''}${v.toFixed(2)}`)
                .join(' · ')}{' '}
              TECU
            </dd>
            <dt>{t('coverage')}</dt>
            <dd>{formatNumber(100 * (detail.summary.observed_fraction ?? 0), 1)} %</dd>
            <dt>{t('modelFilled')}</dt>
            <dd>{formatNumber(100 * (detail.summary.model_filled_fraction ?? 0), 1)} %</dd>
            <dt>{t('device')}</dt>
            <dd>{String(detail.device.name ?? detail.device.device ?? '')}</dd>
            <dt>{t('timings')}</dt>
            <dd>
              {formatNumber(detail.summary.total_s)} s (
              {Object.entries(detail.summary.timings_s ?? {})
                .map(([k, v]) => `${k} ${v.toFixed(2)}`)
                .join(', ')}
              )
            </dd>
          </dl>
          <details className="inputs">
            <summary>
              {t('inputs')} ({detail.inputs.length})
            </summary>
            <ul>
              {detail.inputs.map((i) => (
                <li key={i.file}>
                  <code>{i.file}</code> <span className="muted">{i.quality_flag}</span>
                  {i.sha256 && <span className="muted mono"> {i.sha256.slice(0, 12)}…</span>}
                </li>
              ))}
            </ul>
          </details>
        </section>
      )}
    </aside>
  )
}
