import type { MapVar } from '../api/types'
import { useT } from '../i18n/useT'
import { blueScale, divergingScale, orangeScale } from '../lib/colormap'
import type { StringKey } from '../i18n/strings'
import type { Layers, ViewState } from '../state/viewState'
import { ColorBar } from './ColorBar'

interface Props {
  state: ViewState
  update: (patch: Partial<ViewState>) => void
  setLayer: (key: keyof Layers, on: boolean) => void
  range: [number, number]
  units: string
  hasVolume: boolean
  pairAvailable: boolean
}

/** Colour legends of the layers that are on (floating over the globe while the layer panel is closed). */
export function Legends({
  state,
  range,
  units,
  hasVolume,
  pairAvailable,
}: Pick<Props, 'state' | 'range' | 'units' | 'hasVolume' | 'pairAvailable'>) {
  const t = useT()
  const { layers } = state
  const varLabel = VARIABLES.find((v) => v.key === state.variable)?.label ?? 'varVtec'
  const delta = layers.delta && pairAvailable
  if (!layers.vtec && !((layers.volume || layers.slice) && hasVolume)) return null
  return (
    <div className="legend-float" aria-label={t('legend')}>
      {layers.vtec && (
        <ColorBar
          scale={delta ? divergingScale : blueScale}
          range={range}
          unit={units}
          label={delta ? `Δ ${t(varLabel)}` : t(varLabel)}
          symmetric={delta}
        />
      )}
      {(layers.volume || layers.slice) && hasVolume && (
        <ColorBar
          scale={orangeScale}
          range={[state.logLo, state.logHi]}
          unit="log₁₀ m⁻³"
          label={`Ne · ${t('layerVolume')}`}
        />
      )}
    </div>
  )
}

const LAYERS: { key: keyof Layers; label: StringKey }[] = [
  { key: 'vtec', label: 'layerVtec' },
  { key: 'delta', label: 'layerDelta' },
  { key: 'volume', label: 'layerVolume' },
  { key: 'slice', label: 'layerSlice' },
  { key: 'modelHatch', label: 'layerModel' },
  { key: 'station', label: 'layerStation' },
  { key: 'night', label: 'layerNight' },
  { key: 'coast', label: 'layerCoast' },
  { key: 'grid', label: 'layerGrid' },
]

const VARIABLES: { key: MapVar; label: StringKey }[] = [
  { key: 'vtec_volume', label: 'varVtecVolume' },
  { key: 'vtec', label: 'varVtec' },
  { key: 'vtec_sigma', label: 'varSigma' },
  { key: 'vtec_model', label: 'varModel' },
  { key: 'hmf2', label: 'varHmf2' },
  { key: 'nmf2', label: 'varNmf2' },
  { key: 'fof2', label: 'varFof2' },
]

/** Left rail: layer switches, the map variable, display settings and the colour legends. */
export function LayerRail({
  state,
  update,
  setLayer,
  range,
  units,
  hasVolume,
  pairAvailable,
}: Props) {
  const t = useT()
  const { layers } = state
  const varLabel = VARIABLES.find((v) => v.key === state.variable)?.label ?? 'varVtec'
  return (
    <aside className="rail rail-left" aria-label={t('layers')}>
      <h2 className="panel-title">{t('layers')}</h2>
      <ul className="layer-list">
        {LAYERS.map(({ key, label }) => {
          const disabled =
            ((key === 'volume' || key === 'slice') && !hasVolume) ||
            (key === 'delta' && !pairAvailable)
          return (
            <li key={key}>
              <label
                className={disabled ? 'disabled' : undefined}
                title={key === 'delta' && !pairAvailable ? t('pairMissing') : undefined}
              >
                <input
                  type="checkbox"
                  checked={layers[key] && !disabled}
                  disabled={disabled}
                  onChange={(e) => setLayer(key, e.target.checked)}
                />
                <span className="switch" aria-hidden="true" />
                {t(label)}
              </label>
            </li>
          )
        })}
      </ul>

      <div className="control">
        <label htmlFor="variable">{t('variable')}</label>
        <select
          id="variable"
          value={state.variable}
          onChange={(e) => update({ variable: e.target.value as MapVar })}
        >
          {VARIABLES.map((v) => (
            <option key={v.key} value={v.key}>
              {t(v.label)}
            </option>
          ))}
        </select>
      </div>

      {layers.delta && pairAvailable && (
        <div className="control segmented" role="group" aria-label={t('deltaMode')}>
          <span>{t('deltaMode')}</span>
          {(['abs', 'pct'] as const).map((m) => (
            <button
              key={m}
              type="button"
              className={state.deltaMode === m ? 'active' : ''}
              onClick={() => update({ deltaMode: m })}
            >
              {t(m === 'abs' ? 'deltaAbs' : 'deltaPct')}
            </button>
          ))}
        </div>
      )}

      <div className="control">
        <label htmlFor="vtec-opacity">
          {t('opacity')} <output>{Math.round(state.vtecOpacity * 100)}%</output>
        </label>
        <input
          id="vtec-opacity"
          type="range"
          min={0.1}
          max={1}
          step={0.05}
          value={state.vtecOpacity}
          onChange={(e) => update({ vtecOpacity: Number(e.target.value) })}
        />
      </div>

      {layers.vtec && (
        <ColorBar
          scale={layers.delta && pairAvailable ? divergingScale : blueScale}
          range={range}
          unit={units}
          label={layers.delta && pairAvailable ? `Δ ${t(varLabel)}` : t(varLabel)}
          symmetric={layers.delta && pairAvailable}
        />
      )}

      {(layers.volume || layers.slice) && hasVolume && (
        <>
          <p className="estimate-note" role="note">
            {t('estimateNote')}
          </p>
          <div className="control">
            <label htmlFor="ne-lo">
              {t('densityRange')}{' '}
              <output>
                {state.logLo.toFixed(1)} – {state.logHi.toFixed(1)}
              </output>
            </label>
            <input
              id="ne-lo"
              type="range"
              min={9}
              max={12.5}
              step={0.1}
              value={state.logLo}
              onChange={(e) =>
                update({ logLo: Math.min(Number(e.target.value), state.logHi - 0.3) })
              }
            />
            <input
              aria-label={`${t('densityRange')} max`}
              type="range"
              min={10}
              max={13}
              step={0.1}
              value={state.logHi}
              onChange={(e) =>
                update({ logHi: Math.max(Number(e.target.value), state.logLo + 0.3) })
              }
            />
          </div>
          <div className="control">
            <label htmlFor="vol-opacity">
              {t('opacity')} Ne <output>{Math.round(state.volumeOpacity * 100)}%</output>
            </label>
            <input
              id="vol-opacity"
              type="range"
              min={0.1}
              max={1.5}
              step={0.05}
              value={state.volumeOpacity}
              onChange={(e) => update({ volumeOpacity: Number(e.target.value) })}
            />
          </div>
          {layers.slice && (
            <div className="control">
              <label htmlFor="slice">
                {t('sliceAltitude')} <output>{state.sliceKm} km</output>
              </label>
              <input
                id="slice"
                type="range"
                min={100}
                max={950}
                step={10}
                value={state.sliceKm}
                onChange={(e) => update({ sliceKm: Number(e.target.value) })}
              />
            </div>
          )}
          <div className="control">
            <label htmlFor="ex">
              {t('exaggeration')} <output>{state.exaggeration}×</output>
            </label>
            <input
              id="ex"
              type="range"
              min={1}
              max={8}
              step={0.5}
              value={state.exaggeration}
              onChange={(e) => update({ exaggeration: Number(e.target.value) })}
            />
          </div>
          <ColorBar
            scale={orangeScale}
            range={[state.logLo, state.logHi]}
            unit="log₁₀ m⁻³"
            label="Ne"
          />
        </>
      )}
    </aside>
  )
}
