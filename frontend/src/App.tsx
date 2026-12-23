import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError } from './api/client'
import type {
  DatasetDetail,
  DatasetEntry,
  EventInfo,
  Health,
  MapField,
  Profile,
  Series,
  SkyMap,
  Timeline as TimelineData,
  VolumeField,
} from './api/types'
import { CursorReadout, Dock, EmptyState, NavPad, TopBar } from './components/Chrome'
import { GlobeView } from './components/GlobeView'
import { InfoRail } from './components/InfoRail'
import { Legends, LayerRail } from './components/LayerRail'
import { MapView2D, snapshot2d } from './components/MapView2D'
import { Timeline } from './components/Timeline'
import { detectLang, STRINGS } from './i18n/strings'
import { LangContext } from './i18n/useT'
import { magnitudeRange, niceCeil, symmetricRange } from './lib/colormap'
import { formatNumber } from './lib/format'
import { lineOfSight, sampleGrid } from './lib/geo'
import {
  canRender3d,
  type CameraState,
  type IonosphereRenderer,
  type RayPath,
  type RenderOptions,
} from './renderer'
import {
  decodeHash,
  defaultState,
  encodeHash,
  type Layers,
  type ViewState,
} from './state/viewState'

const VTEC_VARS = new Set(['vtec', 'vtec_volume', 'vtec_model'])

/** A small least-recently-used cache for map and volume responses. */
class Lru<T> {
  private items = new Map<string, T>()
  private max: number
  constructor(max: number) {
    this.max = max
  }
  get(key: string): T | undefined {
    const v = this.items.get(key)
    if (v !== undefined) {
      this.items.delete(key)
      this.items.set(key, v)
    }
    return v
  }
  set(key: string, value: T): void {
    this.items.delete(key)
    this.items.set(key, value)
    while (this.items.size > this.max) this.items.delete(this.items.keys().next().value as string)
  }
}

function pickDefault(datasets: DatasetEntry[], events: EventInfo[]): string | null {
  const storms = new Set(events.filter((e) => e.type === 'storm').map((e) => e.id))
  const rank = (d: DatasetEntry) =>
    (storms.has(d.event_id ?? '') ? 0 : 2) + (d.kind === 'observed' ? 0 : 1)
  const sorted = [...datasets].sort(
    (a, b) => rank(a) - rank(b) || b.time_start.localeCompare(a.time_start),
  )
  return sorted[0]?.id ?? null
}

/** Colour range key: fixed per dataset, variable and difference mode, so animation stays comparable. */
function rangeKey(field: MapField): string {
  return `${field.dataset}|${field.var}|${field.reference_dataset ? (field.mode ?? 'abs') : ''}`
}

function computeRange(field: MapField, timeline: TimelineData | null): [number, number] {
  if (field.reference_dataset) {
    const s = symmetricRange(field.values)
    return [-s, s]
  }
  if (VTEC_VARS.has(field.var) && timeline) {
    const peaks = timeline.vtec_max.filter((v): v is number => v !== null).sort((a, b) => a - b)
    return [0, niceCeil(peaks[Math.floor(0.95 * (peaks.length - 1))] ?? 100)]
  }
  return magnitudeRange(field.values)
}

function message(err: unknown): string {
  if (err instanceof DOMException && err.name === 'AbortError') return ''
  return err instanceof Error ? err.message : String(err)
}

export default function App() {
  const [state, setState] = useState<ViewState>(() =>
    decodeHash(typeof location !== 'undefined' ? location.hash : '', defaultState(detectLang())),
  )
  const [health, setHealth] = useState<Health | null>(null)
  const [online, setOnline] = useState(true)
  const [events, setEvents] = useState<EventInfo[]>([])
  const [datasets, setDatasets] = useState<DatasetEntry[] | null>(null)
  const [detail, setDetail] = useState<DatasetDetail | null>(null)
  const [timeline, setTimeline] = useState<TimelineData | null>(null)
  const [mapState, setMapState] = useState<{
    key: string
    field: MapField | null
    flags: MapField | null
  }>({
    key: '',
    field: null,
    flags: null,
  })
  const [volumeState, setVolumeState] = useState<{ key: string; volume: VolumeField | null }>({
    key: '',
    volume: null,
  })
  const [ranges, setRanges] = useState<Record<string, [number, number]>>({})
  const [hover, setHover] = useState<{ lat: number; lon: number } | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [series, setSeries] = useState<Series | null>(null)
  const [sky, setSky] = useState<SkyMap | null>(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [webgl, setWebgl] = useState<boolean | null>(null)
  const [building, setBuilding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [shared, setShared] = useState(false)
  const [spinning, setSpinning] = useState(false)
  const rendererRef = useRef<IonosphereRenderer | null>(null)
  const [rendererReady, setRendererReady] = useState(false)
  const [bench, setBench] = useState<string | null>(null)
  /** Floating panels opened from the dock; the location card opens when a location is picked. */
  const [panel, setPanel] = useState<'layers' | 'info' | null>(null)
  const [locationOpen, setLocationOpen] = useState(true)
  const [chartOpen, setChartOpen] = useState(false)
  const benchStarted = useRef(false)
  const cameraRef = useRef<CameraState | null>(state.camera)
  const appRef = useRef<HTMLDivElement>(null)
  const mapCache = useRef(new Lru<MapField>(96))
  const volumeCache = useRef(new Lru<VolumeField>(24))

  const update = useCallback(
    (patch: Partial<ViewState>) => setState((s) => ({ ...s, ...patch })),
    [],
  )
  const setLayer = useCallback(
    (key: keyof Layers, on: boolean) =>
      setState((s) => ({ ...s, layers: { ...s.layers, [key]: on } })),
    [],
  )
  const t = (key: keyof (typeof STRINGS)['en']) => STRINGS[state.lang][key]

  // -- lists and health ------------------------------------------------------------------------------

  const refreshLists = useCallback(async () => {
    const [h, ev, ds] = await Promise.all([api.health(), api.events(), api.datasets()])
    setHealth(h)
    setEvents(ev)
    setDatasets(ds)
    setOnline(true)
    return { ev, ds }
  }, [])

  useEffect(() => {
    Promise.all([api.health(), api.events(), api.datasets()]).then(
      ([h, ev, ds]) => {
        setHealth(h)
        setEvents(ev)
        setDatasets(ds)
        setOnline(true)
      },
      (err) => {
        setOnline(false)
        setDatasets([])
        setError(message(err))
      },
    )
    const timer = setInterval(() => {
      api.health().then(
        (h) => {
          setHealth(h)
          setOnline(true)
        },
        () => setOnline(false),
      )
    }, 20000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    canRender3d()
      .then(setWebgl)
      .catch(() => setWebgl(false))
  }, [])

  // The dataset shown: the one named in the state if it exists, else a sensible default.
  const datasetId =
    datasets && state.dataset && datasets.some((d) => d.id === state.dataset)
      ? state.dataset
      : datasets?.length
        ? pickDefault(datasets, events)
        : null

  // -- dataset ----------------------------------------------------------------------------------------

  useEffect(() => {
    if (!datasetId) return
    const ctrl = new AbortController()
    Promise.all([api.dataset(datasetId, ctrl.signal), api.timeline(datasetId, ctrl.signal)])
      .then(([d, tl]) => {
        setDetail(d)
        setTimeline(tl)
      })
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [datasetId])

  const ready = detail !== null && detail.id === datasetId
  const entry = datasets?.find((d) => d.id === datasetId) ?? null
  const pairId = detail?.pair ? `${detail.pair}__${detail.kind}__${detail.grid}` : null
  const pairAvailable = Boolean(pairId && datasets?.some((d) => d.id === pairId))
  const deltaOn = state.layers.delta && pairAvailable && state.variable !== 'flag'
  const epoch = detail ? Math.max(0, Math.min(state.epoch, detail.times.length - 1)) : 0
  const timeIso = detail?.times[epoch]
  const time = useMemo(() => (timeIso ? new Date(timeIso) : null), [timeIso])

  // -- map field (the last loaded field stays on screen while the next one loads) ----------------------

  const hatch = state.layers.modelHatch && !deltaOn
  const mapKey = ready
    ? `${datasetId}|${state.variable}|${epoch}|${deltaOn ? state.deltaMode : ''}|${hatch}`
    : ''
  useEffect(() => {
    if (!mapKey || !datasetId) return
    const ctrl = new AbortController()
    const fetchMap = async (variable: ViewState['variable'], delta: boolean) => {
      const key = `${datasetId}|${variable}|${epoch}|${delta ? state.deltaMode : ''}`
      const hit = mapCache.current.get(key)
      if (hit) return hit
      const m = await api.map(
        datasetId,
        variable,
        epoch,
        delta ? 'pair' : undefined,
        state.deltaMode,
        ctrl.signal,
      )
      mapCache.current.set(key, m)
      return m
    }
    Promise.all([fetchMap(state.variable, deltaOn), hatch ? fetchMap('flag', false) : null])
      .then(([m, f]) => {
        setMapState({ key: mapKey, field: m, flags: f })
        const rk = rangeKey(m)
        setRanges((r) => (r[rk] ? r : { ...r, [rk]: computeRange(m, timeline) }))
      })
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [mapKey, datasetId, epoch, state.variable, deltaOn, state.deltaMode, hatch, timeline])

  // -- volume ---------------------------------------------------------------------------------------------

  const wantVolume = state.layers.volume || state.layers.slice
  const volumeKey = ready && wantVolume ? `${datasetId}|${epoch}` : ''
  useEffect(() => {
    if (!volumeKey || !datasetId) return
    const ctrl = new AbortController()
    const hit = volumeCache.current.get(volumeKey)
    ;(hit ? Promise.resolve(hit) : api.volume(datasetId, epoch, 0, ctrl.signal))
      .then((v) => {
        volumeCache.current.set(volumeKey, v)
        setVolumeState({ key: volumeKey, volume: v })
      })
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [volumeKey, datasetId, epoch])

  const field = mapState.field
  const flags = mapState.flags
  const volume = volumeState.volume
  const pending =
    (mapKey !== '' && mapState.key !== mapKey) ||
    (volumeKey !== '' && volumeState.key !== volumeKey)
  const fieldIsDelta = Boolean(field?.reference_dataset)
  const range = useMemo<[number, number]>(
    () => (field ? (ranges[rangeKey(field)] ?? computeRange(field, timeline)) : [0, 1]),
    [field, ranges, timeline],
  )

  // -- selection ---------------------------------------------------------------------------------------------

  const station = state.station
  // `ready` waits for the time axis, so the first request is for the shared epoch, not epoch 0
  useEffect(() => {
    if (!datasetId || !station || !ready) return
    const ctrl = new AbortController()
    api
      .profile(datasetId, station.lat, station.lon, epoch, ctrl.signal)
      .then(setProfile)
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [datasetId, station, epoch, ready])

  useEffect(() => {
    if (!datasetId || !station) return
    const ctrl = new AbortController()
    api
      .series(datasetId, station.lat, station.lon, pairAvailable, ctrl.signal)
      .then(setSeries)
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [datasetId, station, pairAvailable])

  useEffect(() => {
    if (!datasetId || !station || !state.layers.station || !ready) return
    const ctrl = new AbortController()
    api
      .skymap(datasetId, station.lat, station.lon, epoch, ctrl.signal)
      .then(setSky)
      .catch((err) => message(err) && setError(message(err)))
    return () => ctrl.abort()
  }, [datasetId, station, epoch, state.layers.station, ready])

  const rays = useMemo<RayPath[]>(() => {
    if (!station || !state.layers.station) return []
    const out: RayPath[] = []
    const max = sky?.max_stec ?? 0
    const valueAt = (az: number, el: number) => {
      if (!sky || !max) return null
      const i = sky.az.reduce(
        (best, a, k) => (Math.abs(a - az) < Math.abs(sky.az[best] - az) ? k : best),
        0,
      )
      const j = sky.el.reduce(
        (best, e, k) => (Math.abs(e - el) < Math.abs(sky.el[best] - el) ? k : best),
        0,
      )
      const v = sky.stec[i]?.[j]
      return v === null || v === undefined ? null : v / max
    }
    for (const el of [15, 40]) {
      for (let az = 0; az < 360; az += el === 15 ? 30 : 60) {
        out.push({
          points: lineOfSight(station.lat, station.lon, az, el, 1000, 40),
          t: valueAt(az, el),
        })
      }
    }
    out.push({ points: lineOfSight(station.lat, station.lon, 0, 90, 1000, 8), t: valueAt(0, 90) })
    return out
  }, [station, sky, state.layers.station])

  // -- playback -----------------------------------------------------------------------------------------------

  const nEpochs = detail?.times.length ?? 0
  useEffect(() => {
    if (!playing || pending || nEpochs < 2) return
    const timer = setTimeout(
      () => setState((s) => ({ ...s, epoch: (s.epoch + 1) % nEpochs })),
      650 / speed,
    )
    return () => clearTimeout(timer)
  }, [playing, pending, nEpochs, speed, epoch])

  // -- benchmark (?bench, docs/benchmarks/procedure.md) ------------------------------------------------------

  useEffect(() => {
    if (typeof location === 'undefined' || !new URLSearchParams(location.search).has('bench'))
      return
    if (benchStarted.current || !rendererReady || pending || !field) return
    if (state.layers.volume && !volume) return
    const renderer = rendererRef.current
    if (!renderer) return
    benchStarted.current = true
    const page = {
      dataset: datasetId,
      epoch,
      layers: Object.entries(state.layers)
        .filter(([, on]) => on)
        .map(([k]) => k),
      volumeShape: volume?.shape,
      exaggeration: state.exaggeration,
    }
    import('./bench')
      .then(async ({ runClientBenchmark, downloadResult }) => {
        const result = await runClientBenchmark(renderer, page)
        downloadResult(result)
        setBench(
          `Benchmark: ${formatNumber(result.fpsMean)} FPS mean, ${formatNumber(result.fpsMin)} min, ` +
            `p95 frame ${formatNumber(result.frameIntervalMs.p95)} ms (reload to continue)`,
        )
      })
      .catch((err) => setError(message(err)))
  }, [rendererReady, pending, field, volume, state.layers, state.exaggeration, datasetId, epoch])

  // -- URL hash ------------------------------------------------------------------------------------------------

  const writeHash = useCallback(() => {
    if (typeof history === 'undefined') return
    // until the time axis is known, keep the epoch the link asked for
    const e = ready ? epoch : state.epoch
    history.replaceState(null, '', encodeHash({ ...state, epoch: e, camera: cameraRef.current }))
  }, [state, epoch, ready])
  useEffect(() => {
    if (!playing) writeHash()
  }, [writeHash, playing])
  const cameraTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const onCamera = useCallback(
    (c: CameraState) => {
      cameraRef.current = c
      if (cameraTimer.current) clearTimeout(cameraTimer.current)
      cameraTimer.current = setTimeout(writeHash, 600)
    },
    [writeHash],
  )

  // -- actions ----------------------------------------------------------------------------------------------------

  const buildDemo = async () => {
    setBuilding(true)
    setError(null)
    try {
      await api.demo()
      await refreshLists()
    } catch (err) {
      setError(err instanceof ApiError ? `${err.status}: ${err.message}` : message(err))
    } finally {
      setBuilding(false)
    }
  }

  const exportCsv = () => {
    if (!datasetId) return
    api
      .mapCsv(datasetId, state.variable, epoch, deltaOn ? 'pair' : undefined)
      .then((text) => {
        const url = URL.createObjectURL(new Blob([text], { type: 'text/csv' }))
        const a = document.createElement('a')
        a.href = url
        a.download = `${datasetId}_${state.variable}_${(timeIso ?? '').replace(/:/g, '')}.csv`
        a.click()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      })
      .catch((err) => setError(message(err)))
  }

  const exportPng = () => {
    const url =
      state.view === '3d' && rendererRef.current
        ? rendererRef.current.snapshot()
        : snapshot2d(appRef.current)
    if (!url) return
    const a = document.createElement('a')
    a.href = url
    a.download = `${datasetId ?? 'ionolander'}_${(timeIso ?? '').replace(/[:]/g, '')}.png`
    a.click()
  }

  const share = async () => {
    writeHash()
    try {
      await navigator.clipboard.writeText(location.href)
      setShared(true)
      setTimeout(() => setShared(false), 2000)
    } catch {
      window.prompt(t('share'), location.href)
    }
  }

  // -- derived view values ------------------------------------------------------------------------------------------

  const renderOptions = useMemo<RenderOptions>(
    () => ({
      layers: { ...state.layers, delta: fieldIsDelta },
      vtecOpacity: state.vtecOpacity,
      volumeOpacity: state.volumeOpacity,
      logLo: state.logLo,
      logHi: state.logHi,
      sliceKm: state.sliceKm,
      exaggeration: state.exaggeration,
      scale: fieldIsDelta ? 'diverging' : 'blue',
      range,
    }),
    [
      state.layers,
      fieldIsDelta,
      state.vtecOpacity,
      state.volumeOpacity,
      state.logLo,
      state.logHi,
      state.sliceKm,
      state.exaggeration,
      range,
    ],
  )

  const hoverValue =
    hover && field
      ? sampleGrid(
          field.values,
          field.shape,
          field.lat.start,
          field.lat.step,
          field.lon.start,
          field.lon.step,
          hover.lat,
          hover.lon,
        )
      : NaN
  const units = field?.units ?? ''

  const view = webgl === false ? '2d' : state.view
  const empty = datasets !== null && datasets.length === 0

  return (
    <LangContext.Provider value={state.lang}>
      <main className={`app ${chartOpen ? 'chart-open' : ''}`} ref={appRef}>
        <div className="canvas-container" data-testid="canvas-container">
          {!empty && view === '3d' && webgl && (
            <GlobeView
              field={state.layers.vtec ? field : null}
              flags={flags}
              volume={volume}
              options={renderOptions}
              time={time}
              station={station}
              rays={rays}
              initialCamera={state.camera}
              onHover={setHover}
              onPick={(p) => {
                update({ station: p })
                setLocationOpen(true)
              }}
              onCamera={onCamera}
              onReady={(r) => {
                rendererRef.current = r
                setRendererReady(r !== null)
              }}
              onError={(m) => {
                setWebgl(false)
                setError(m)
              }}
            />
          )}
          {!empty && view === '2d' && (
            <MapView2D
              field={field}
              flags={flags}
              scale={fieldIsDelta ? 'diverging' : 'blue'}
              range={range}
              opacity={state.vtecOpacity}
              layers={state.layers}
              time={time}
              station={station}
              onHover={setHover}
              onPick={(p) => {
                update({ station: p })
                setLocationOpen(true)
              }}
            />
          )}
        </div>

        <TopBar
          events={events}
          datasets={datasets ?? []}
          dataset={entry}
          timeline={timeline}
          epoch={epoch}
          time={timeIso}
          device={health?.device ?? null}
          online={online}
          lang={state.lang}
          view={view}
          onDataset={(id) => update({ dataset: id, epoch: 0 })}
          onLang={() => update({ lang: state.lang === 'en' ? 'tr' : 'en' })}
          onView={(v) => update({ view: v })}
          onPng={exportPng}
          onCsv={datasetId ? exportCsv : null}
          onShare={share}
          shared={shared}
        />

        {empty ? (
          <EmptyState
            onBuild={buildDemo}
            building={building}
            error={error}
            readonly={health?.readonly ?? false}
          />
        ) : (
          <>
            <Dock
              panel={panel}
              onPanel={(p) => setPanel(panel === p ? null : p)}
              hasLocation={Boolean(station)}
              locationOpen={locationOpen}
              onLocation={() => setLocationOpen(!locationOpen)}
            />
            {panel === 'layers' && (
              <LayerRail
                state={state}
                update={update}
                setLayer={setLayer}
                range={range}
                units={units}
                hasVolume={view === '3d' && Boolean(webgl)}
                pairAvailable={pairAvailable}
              />
            )}
            {panel === 'info' && (
              <InfoRail
                part="dataset"
                className="rail-left"
                onClose={() => setPanel(null)}
                detail={detail}
                epoch={epoch}
                selected={station}
                profile={profile}
                series={series}
                sky={sky}
                showSky={state.layers.station}
                onEpoch={(e) => update({ epoch: e })}
              />
            )}
            {station && locationOpen && (
              <InfoRail
                part="location"
                className="rail-right"
                onClose={() => setLocationOpen(false)}
                detail={detail}
                epoch={epoch}
                selected={station}
                profile={profile}
                series={series}
                sky={sky}
                showSky={state.layers.station}
                onEpoch={(e) => update({ epoch: e })}
              />
            )}
            {panel !== 'layers' && (
              <Legends
                state={state}
                range={range}
                units={units}
                hasVolume={view === '3d' && Boolean(webgl)}
                pairAvailable={pairAvailable}
              />
            )}
            <div className="overlay-bottom">
              <CursorReadout
                point={hover}
                value={hoverValue}
                units={units}
                label={field?.var ?? ''}
              />
              {view === '3d' && (
                <NavPad
                  onZoom={(f) => rendererRef.current?.zoom(f)}
                  onReset={() => rendererRef.current?.resetView()}
                  onSpin={() => {
                    rendererRef.current?.setAutoRotate(!spinning)
                    setSpinning(!spinning)
                  }}
                  spinning={spinning}
                  onFly={(lat, lon) => rendererRef.current?.flyTo(lat, lon)}
                />
              )}
            </div>
            <Timeline
              data={timeline}
              times={detail?.times ?? []}
              epoch={epoch}
              playing={playing}
              speed={speed}
              onEpoch={(e) => update({ epoch: e })}
              onPlay={setPlaying}
              onSpeed={setSpeed}
              expanded={chartOpen}
              onToggle={() => setChartOpen(!chartOpen)}
            />
          </>
        )}
        {webgl === false && !empty && <div className="notice">{t('webglMissing')}</div>}
        {error && !empty && (
          <div className="notice error" role="alert" onClick={() => setError(null)}>
            {error}
          </div>
        )}
        {bench && (
          <div className="notice" role="status">
            {bench}
          </div>
        )}
        {pending && <div className="loading-bar" aria-label={t('loading')} />}
      </main>
    </LangContext.Provider>
  )
}
