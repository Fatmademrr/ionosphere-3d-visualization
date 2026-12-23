/**
 * Three.js (WebGL 2) implementation of the ionosphere renderer: dark globe with coastlines and a
 * day/night terminator, the VTEC (or difference) field draped just above the surface, the electron
 * density volume ray-marched through the 80-1000 km shell (vertically exaggerated), an altitude
 * slice, and a ground station with its lines of sight.
 */

import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { MapField, VolumeField } from '../../api/types'
import { blueScale, divergingScale, orangeScale, type ColorScale } from '../../lib/colormap'
import { displayRadius, latLonToVec3, subsolarPoint, vec3ToLatLon, type Vec3 } from '../../lib/geo'
import { DEFAULT_LAYERS } from '../../state/viewState'
import type {
  BenchmarkHooks,
  CameraState,
  IonosphereRenderer,
  PointCallback,
  RayPath,
  RenderOptions,
} from '../GlobeRenderer'
import { borders, coastlines, graticule, landMaskCanvas, splitAtDateline } from './basemap'
import {
  compositeFragment,
  compositeVertex,
  earthFragment,
  fieldFragment,
  glowFragment,
  passVertex,
  sliceFragment,
  volumeFragment,
} from './shaders'

const MISSING = -1e30
/** resolution of the volume pass relative to the canvas (half: a quarter of the rays) */
const VOLUME_SCALE = 0.5
const HOME: CameraState = { lat: 30, lon: 20, dist: 4.3 }

function lutTexture(scale: ColorScale): THREE.DataTexture {
  const tex = new THREE.DataTexture(scale.lut, 256, 1, THREE.RGBAFormat)
  tex.magFilter = THREE.LinearFilter
  tex.minFilter = THREE.LinearFilter
  tex.colorSpace = THREE.NoColorSpace
  tex.needsUpdate = true
  return tex
}

function floatTexture(values: Float32Array, nlat: number, nlon: number): THREE.DataTexture {
  const data = new Float32Array(values.length)
  for (let k = 0; k < values.length; k++) data[k] = Number.isFinite(values[k]) ? values[k] : MISSING
  const tex = new THREE.DataTexture(data, nlon, nlat, THREE.RedFormat, THREE.FloatType)
  tex.magFilter = THREE.NearestFilter
  tex.minFilter = THREE.NearestFilter
  tex.needsUpdate = true
  return tex
}

/** Dark navy space behind the globe. */
const SPACE = 0x060c1a
/** The 2D map layer floats on a shell a little above the ground (not to scale), so it reads as a layer. */
const FIELD_SHELL = 1.03

function polylineGeometry(lines: [number, number][][], radius: number): THREE.BufferGeometry {
  const positions: number[] = []
  for (const line of lines) {
    for (const part of splitAtDateline(line)) {
      for (let i = 1; i < part.length; i++) {
        positions.push(...latLonToVec3(part[i - 1][1], part[i - 1][0], radius))
        positions.push(...latLonToVec3(part[i][1], part[i][0], radius))
      }
    }
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  return geometry
}

function seededStars(count: number): THREE.BufferGeometry {
  let seed = 12345
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  const positions = new Float32Array(count * 3)
  for (let i = 0; i < count; i++) {
    const u = rand() * 2 - 1
    const t = rand() * Math.PI * 2
    const s = Math.sqrt(1 - u * u)
    positions.set([60 * s * Math.cos(t), 60 * u, 60 * s * Math.sin(t)], i * 3)
  }
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  return geometry
}

export class ThreeGlobe implements IonosphereRenderer {
  private renderer: THREE.WebGLRenderer | null = null
  /** ground, field and slice; then the volume (own pass); then lines and markers on top */
  private scene = new THREE.Scene()
  private volumeScene = new THREE.Scene()
  private overlayScene = new THREE.Scene()
  /** the ray-marched volume is drawn at reduced resolution and composited (it is a smooth haze) */
  private volumeTarget = new THREE.WebGLRenderTarget(1, 1, {
    depthBuffer: false,
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
  })
  private compositeScene = new THREE.Scene()
  private camera = new THREE.PerspectiveCamera(40, 1, 0.01, 200)
  private controls: OrbitControls | null = null
  private frame = 0
  private disposables: { dispose(): void }[] = []

  private earthMaterial: THREE.ShaderMaterial
  private fieldMaterial: THREE.ShaderMaterial
  private sliceMaterial: THREE.ShaderMaterial
  private volumeMaterial: THREE.ShaderMaterial
  private fieldMesh: THREE.Mesh
  private sliceMesh: THREE.Mesh
  private volumeMesh: THREE.Mesh
  private coastLines: THREE.LineSegments
  private borderLines: THREE.LineSegments
  private gridLines: THREE.LineSegments
  private stationGroup = new THREE.Group()

  private luts = {
    blue: lutTexture(blueScale),
    diverging: lutTexture(divergingScale),
    orange: lutTexture(orangeScale),
  }
  private emptyFloat = floatTexture(new Float32Array([MISSING]), 1, 1)
  private volumeTexture: THREE.Data3DTexture | null = null
  private valuesTexture: THREE.DataTexture | null = null
  private flagsTexture: THREE.DataTexture | null = null
  private hasField = false
  private hasVolume = false
  private options: RenderOptions = {
    layers: { ...DEFAULT_LAYERS },
    vtecOpacity: 0.85,
    volumeOpacity: 0.6,
    logLo: 11,
    logHi: 12.6,
    sliceKm: 350,
    exaggeration: 4,
    scale: 'blue',
    range: [0, 100],
  }
  private hoverCallback: PointCallback = () => {}
  private pickCallback: PointCallback = () => {}
  private cameraCallback: (c: CameraState) => void = () => {}
  private flight: { from: THREE.Vector3; to: THREE.Vector3; start: number; ms: number } | null =
    null
  private pointerDown: { x: number; y: number } | null = null
  private station: { lat: number; lon: number } | null = null
  private rays: RayPath[] = []

  constructor() {
    const sunDir = { value: new THREE.Vector3(1, 0, 0) }
    const nightOn = { value: 1 }
    const mask = landMaskCanvas()
    const maskTexture = mask
      ? new THREE.CanvasTexture(mask)
      : new THREE.DataTexture(new Uint8Array([0, 0, 0, 255]), 1, 1)
    maskTexture.needsUpdate = true
    this.disposables.push(maskTexture)

    this.earthMaterial = new THREE.ShaderMaterial({
      vertexShader: passVertex,
      fragmentShader: earthFragment,
      uniforms: { landMask: { value: maskTexture }, sunDir, nightOn },
    })
    const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 64), this.earthMaterial)
    earth.renderOrder = 0
    this.scene.add(earth)

    this.fieldMaterial = new THREE.ShaderMaterial({
      vertexShader: passVertex,
      fragmentShader: fieldFragment,
      transparent: true,
      depthWrite: false,
      uniforms: {
        values: { value: this.emptyFloat },
        flags: { value: this.emptyFloat },
        lut: { value: this.luts.blue },
        range: { value: new THREE.Vector2(0, 100) },
        opacity: { value: 0.85 },
        axes: { value: new THREE.Vector4(-90, 2.5, -180, 5) },
        size: { value: new THREE.Vector2(1, 1) },
        hatchOn: { value: 1 },
        hasFlags: { value: 0 },
        sunDir,
        nightOn,
      },
    })
    this.fieldMesh = new THREE.Mesh(
      new THREE.SphereGeometry(FIELD_SHELL, 128, 64),
      this.fieldMaterial,
    )
    this.fieldMesh.renderOrder = 2
    this.scene.add(this.fieldMesh)

    // each material gets its own uniform objects (opacity differs between slice and volume)
    const volumeUniforms = () => ({
      volume: { value: null as THREE.Data3DTexture | null },
      lut: { value: this.luts.orange },
      axes: { value: new THREE.Vector4(-90, 2.5, -180, 5) },
      size: { value: new THREE.Vector3(1, 1, 1) },
      altAxis: { value: new THREE.Vector2(80, 10) },
      logRange: { value: new THREE.Vector2(8, 13) },
      showRange: { value: new THREE.Vector2(11, 12.6) },
      opacity: { value: 0.6 },
    })
    this.sliceMaterial = new THREE.ShaderMaterial({
      vertexShader: passVertex,
      fragmentShader: sliceFragment,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      uniforms: { ...volumeUniforms(), sliceKm: { value: 350 } },
    })
    this.sliceMesh = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 64), this.sliceMaterial)
    this.sliceMesh.renderOrder = 3
    this.scene.add(this.sliceMesh)

    this.volumeMaterial = new THREE.ShaderMaterial({
      vertexShader: passVertex,
      fragmentShader: volumeFragment,
      transparent: true,
      depthWrite: false,
      depthTest: false,
      side: THREE.BackSide,
      blending: THREE.CustomBlending,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneMinusSrcAlphaFactor,
      uniforms: {
        ...volumeUniforms(),
        rTop: { value: 1.6 },
        rBottom: { value: 1.05 },
        exaggeration: { value: 4 },
      },
    })
    this.volumeMesh = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 48), this.volumeMaterial)
    this.volumeMesh.renderOrder = 4
    this.volumeScene.add(this.volumeMesh)

    const composite = new THREE.Mesh(
      new THREE.PlaneGeometry(2, 2),
      new THREE.ShaderMaterial({
        vertexShader: compositeVertex,
        fragmentShader: compositeFragment,
        uniforms: { tex: { value: this.volumeTarget.texture } },
        transparent: true,
        depthTest: false,
        depthWrite: false,
        blending: THREE.CustomBlending,
        blendSrc: THREE.OneFactor,
        blendDst: THREE.OneMinusSrcAlphaFactor,
      }),
    )
    composite.frustumCulled = false
    this.compositeScene.add(composite)

    this.coastLines = new THREE.LineSegments(
      polylineGeometry(coastlines(), 1.0025),
      new THREE.LineBasicMaterial({
        color: 0xa9c2e6,
        transparent: true,
        opacity: 0.6,
        depthWrite: false,
      }),
    )
    this.borderLines = new THREE.LineSegments(
      polylineGeometry(borders(), 1.0025),
      new THREE.LineBasicMaterial({
        color: 0xa9c2e6,
        transparent: true,
        opacity: 0.2,
        depthWrite: false,
      }),
    )
    this.gridLines = new THREE.LineSegments(
      polylineGeometry(graticule(30), FIELD_SHELL + 0.002),
      new THREE.LineBasicMaterial({
        color: 0x7f9cc8,
        transparent: true,
        opacity: 0.22,
        depthWrite: false,
      }),
    )
    for (const lines of [this.coastLines, this.borderLines, this.gridLines]) {
      lines.renderOrder = 5
      this.overlayScene.add(lines)
    }

    const glow = new THREE.Mesh(
      new THREE.SphereGeometry(1.06, 96, 48),
      new THREE.ShaderMaterial({
        vertexShader: passVertex,
        fragmentShader: glowFragment,
        transparent: true,
        depthWrite: false,
        side: THREE.BackSide,
        blending: THREE.AdditiveBlending,
      }),
    )
    glow.renderOrder = 1
    this.scene.add(glow)

    const stars = new THREE.Points(
      seededStars(1800),
      new THREE.PointsMaterial({
        color: 0xdce6f7,
        size: 0.08,
        sizeAttenuation: true,
        transparent: true,
        opacity: 0.8,
      }),
    )
    this.scene.add(stars)
    this.stationGroup.renderOrder = 6
    this.overlayScene.add(this.stationGroup)

    this.setCamera(HOME)
    this.applyOptions()
  }

  // -- lifecycle -------------------------------------------------------------------------------------

  mount(container: HTMLElement): void {
    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      preserveDrawingBuffer: true,
      alpha: false,
    })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setClearColor(SPACE, 1)
    renderer.autoClear = false
    renderer.domElement.className = 'globe-canvas'
    container.appendChild(renderer.domElement)
    this.renderer = renderer

    const controls = new OrbitControls(this.camera, renderer.domElement)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.enablePan = false
    controls.minDistance = 1.25
    controls.maxDistance = 9
    controls.rotateSpeed = 0.45
    controls.zoomSpeed = 0.7
    controls.autoRotateSpeed = 0.35
    controls.addEventListener('change', () => this.cameraCallback(this.getCamera()))
    this.controls = controls

    const el = renderer.domElement
    el.addEventListener('pointermove', this.handleMove)
    el.addEventListener('pointerleave', this.handleLeave)
    el.addEventListener('pointerdown', this.handleDown)
    el.addEventListener('pointerup', this.handleUp)

    const rect = container.getBoundingClientRect()
    this.resize(rect.width || 800, rect.height || 600)
    const loop = (now: number) => {
      this.frame = requestAnimationFrame(loop)
      this.tick(now)
    }
    this.frame = requestAnimationFrame(loop)
  }

  resize(width: number, height: number): void {
    if (!this.renderer) return
    this.renderer.setSize(width, height, false)
    this.renderer.domElement.style.width = `${width}px`
    this.renderer.domElement.style.height = `${height}px`
    this.camera.aspect = width / Math.max(1, height)
    this.camera.updateProjectionMatrix()
    const buffer = this.renderer.getDrawingBufferSize(new THREE.Vector2())
    this.volumeTarget.setSize(
      Math.max(1, Math.ceil(buffer.x * VOLUME_SCALE)),
      Math.max(1, Math.ceil(buffer.y * VOLUME_SCALE)),
    )
  }

  /** One frame: scene, volume pass composited at reduced resolution, then the line overlay. */
  private draw(): void {
    const r = this.renderer
    if (!r) return
    r.setRenderTarget(null)
    r.clear()
    r.render(this.scene, this.camera)
    if (this.volumeMesh.visible) {
      r.setRenderTarget(this.volumeTarget)
      r.setClearColor(0x000000, 0)
      r.clear(true, false, false)
      r.render(this.volumeScene, this.camera)
      r.setRenderTarget(null)
      r.setClearColor(SPACE, 1)
      r.render(this.compositeScene, this.camera)
    }
    r.render(this.overlayScene, this.camera)
  }

  dispose(): void {
    cancelAnimationFrame(this.frame)
    const el = this.renderer?.domElement
    if (el) {
      el.removeEventListener('pointermove', this.handleMove)
      el.removeEventListener('pointerleave', this.handleLeave)
      el.removeEventListener('pointerdown', this.handleDown)
      el.removeEventListener('pointerup', this.handleUp)
      el.remove()
    }
    this.controls?.dispose()
    for (const scene of [this.scene, this.volumeScene, this.overlayScene, this.compositeScene]) {
      scene.traverse((obj) => {
        const mesh = obj as THREE.Mesh
        mesh.geometry?.dispose()
        const material = mesh.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(material)) material.forEach((m) => m.dispose())
        else material?.dispose()
      })
    }
    this.volumeTarget.dispose()
    for (const tex of [
      ...Object.values(this.luts),
      this.emptyFloat,
      this.volumeTexture,
      this.valuesTexture,
      this.flagsTexture,
    ]) {
      tex?.dispose()
    }
    this.disposables.forEach((d) => d.dispose())
    this.renderer?.dispose()
    this.renderer = null
  }

  private tick(now: number): void {
    if (!this.renderer) return
    if (this.flight) {
      const t = Math.min(1, (now - this.flight.start) / this.flight.ms)
      const e = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2
      const from = this.flight.from
      const to = this.flight.to
      const dir = from.clone().normalize().lerp(to.clone().normalize(), e).normalize()
      const len = from.length() + (to.length() - from.length()) * e
      this.camera.position.copy(dir.multiplyScalar(len))
      this.camera.lookAt(0, 0, 0)
      if (t >= 1) {
        this.flight = null
        this.cameraCallback(this.getCamera())
      }
    } else {
      this.controls?.update()
    }
    this.draw()
  }

  // -- data ------------------------------------------------------------------------------------------

  setMap(field: MapField | null, flags: MapField | null): void {
    const u = this.fieldMaterial.uniforms
    this.valuesTexture?.dispose()
    this.flagsTexture?.dispose()
    this.valuesTexture = null
    this.flagsTexture = null
    this.hasField = Boolean(field)
    if (field) {
      const [nlat, nlon] = field.shape
      this.valuesTexture = floatTexture(field.values, nlat, nlon)
      u.values.value = this.valuesTexture
      u.axes.value.set(field.lat.start, field.lat.step, field.lon.start, field.lon.step)
      u.size.value.set(nlat, nlon)
    } else {
      u.values.value = this.emptyFloat
    }
    if (flags && field && flags.shape[0] === field.shape[0] && flags.shape[1] === field.shape[1]) {
      this.flagsTexture = floatTexture(flags.values, flags.shape[0], flags.shape[1])
      u.flags.value = this.flagsTexture
      u.hasFlags.value = 1
    } else {
      u.flags.value = this.emptyFloat
      u.hasFlags.value = 0
    }
    this.applyOptions()
  }

  setVolume(volume: VolumeField | null): void {
    this.volumeTexture?.dispose()
    this.volumeTexture = null
    this.hasVolume = Boolean(volume)
    if (volume) {
      const [nalt, nlat, nlon] = volume.shape
      const tex = new THREE.Data3DTexture(volume.data, nlon, nlat, nalt)
      tex.format = THREE.RedFormat
      tex.type = THREE.UnsignedByteType
      tex.minFilter = THREE.LinearFilter
      tex.magFilter = THREE.LinearFilter
      tex.wrapS = THREE.RepeatWrapping
      tex.wrapT = THREE.ClampToEdgeWrapping
      tex.wrapR = THREE.ClampToEdgeWrapping
      tex.unpackAlignment = 1
      tex.needsUpdate = true
      this.volumeTexture = tex
      const dlat = (volume.axes.lat[1] - volume.axes.lat[0]) / Math.max(1, nlat - 1)
      const dlon = (volume.axes.lon[1] - volume.axes.lon[0]) / nlon
      const dalt = (volume.axes.alt[1] - volume.axes.alt[0]) / Math.max(1, nalt - 1)
      for (const m of [this.volumeMaterial, this.sliceMaterial]) {
        m.uniforms.volume.value = tex
        m.uniforms.axes.value.set(volume.axes.lat[0], dlat, volume.axes.lon[0], dlon)
        m.uniforms.size.value.set(nalt, nlat, nlon)
        m.uniforms.altAxis.value.set(volume.axes.alt[0], dalt)
        m.uniforms.logRange.value.set(volume.logRange[0], volume.logRange[1])
      }
    }
    this.applyOptions()
  }

  setOptions(options: RenderOptions): void {
    const rebuildStation = options.exaggeration !== this.options.exaggeration
    this.options = { ...options, layers: { ...options.layers } }
    this.applyOptions()
    if (rebuildStation) this.buildStation()
  }

  private applyOptions(): void {
    const o = this.options
    const L = o.layers
    this.earthMaterial.uniforms.nightOn.value = L.night ? 1 : 0
    const fu = this.fieldMaterial.uniforms
    fu.lut.value = o.scale === 'diverging' ? this.luts.diverging : this.luts.blue
    fu.range.value.set(o.range[0], o.range[1])
    fu.opacity.value = o.vtecOpacity
    fu.hatchOn.value = L.modelHatch ? 1 : 0
    this.fieldMesh.visible = L.vtec && this.hasField
    this.coastLines.visible = L.coast
    this.borderLines.visible = L.coast
    this.gridLines.visible = L.grid
    this.stationGroup.visible = L.station

    const top = displayRadius(1000, o.exaggeration)
    const bottom = displayRadius(80, o.exaggeration)
    const vu = this.volumeMaterial.uniforms
    vu.rTop.value = top
    vu.rBottom.value = bottom
    vu.exaggeration.value = o.exaggeration
    vu.opacity.value = o.volumeOpacity
    vu.showRange.value.set(o.logLo, o.logHi)
    this.volumeMesh.scale.setScalar(top)
    this.volumeMesh.visible = L.volume && this.hasVolume

    const su = this.sliceMaterial.uniforms
    su.sliceKm.value = o.sliceKm
    su.opacity.value = Math.max(0.35, o.volumeOpacity)
    su.showRange.value.set(o.logLo, o.logHi)
    this.sliceMesh.scale.setScalar(displayRadius(o.sliceKm, o.exaggeration))
    this.sliceMesh.visible = L.slice && this.hasVolume
  }

  setTime(date: Date): void {
    const sun = subsolarPoint(date)
    const v = latLonToVec3(sun.lat, sun.lon)
    this.earthMaterial.uniforms.sunDir.value.set(v[0], v[1], v[2])
  }

  setStation(station: { lat: number; lon: number } | null, rays: RayPath[]): void {
    this.station = station
    this.rays = rays
    this.buildStation()
  }

  private buildStation(): void {
    for (const child of [...this.stationGroup.children]) {
      this.stationGroup.remove(child)
      const mesh = child as THREE.Mesh
      mesh.geometry?.dispose()
      ;(mesh.material as THREE.Material | undefined)?.dispose()
    }
    if (!this.station) return
    const ex = this.options.exaggeration
    const base = latLonToVec3(this.station.lat, this.station.lon, 1.003)
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.012, 16, 8),
      new THREE.MeshBasicMaterial({ color: 0xffffff }),
    )
    marker.position.set(...base)
    this.stationGroup.add(marker)
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.02, 0.026, 48),
      new THREE.MeshBasicMaterial({
        color: 0xffb547,
        side: THREE.DoubleSide,
        transparent: true,
        opacity: 0.9,
      }),
    )
    ring.position.set(...base)
    ring.lookAt(new THREE.Vector3(...base).multiplyScalar(2))
    this.stationGroup.add(ring)

    const positions: number[] = []
    const colors: number[] = []
    for (const ray of this.rays) {
      const [r, g, b] =
        ray.t === null ? [0.75, 0.82, 0.9] : blueScale.at(0.25 + 0.75 * ray.t).map((c) => c / 255)
      for (let i = 1; i < ray.points.length; i++) {
        for (const p of [ray.points[i - 1], ray.points[i]]) {
          positions.push(...latLonToVec3(p.lat, p.lon, displayRadius(p.h, ex)))
          colors.push(r, g, b)
        }
      }
    }
    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
    const lines = new THREE.LineSegments(
      geometry,
      new THREE.LineBasicMaterial({
        vertexColors: true,
        transparent: true,
        opacity: 0.9,
        depthWrite: false,
      }),
    )
    lines.renderOrder = 6
    this.stationGroup.add(lines)
  }

  // -- interaction -------------------------------------------------------------------------------------

  onHover(callback: PointCallback): void {
    this.hoverCallback = callback
  }

  onPick(callback: PointCallback): void {
    this.pickCallback = callback
  }

  onCameraChange(callback: (camera: CameraState) => void): void {
    this.cameraCallback = callback
  }

  private pointAt(event: PointerEvent): { lat: number; lon: number } | null {
    if (!this.renderer) return null
    const rect = this.renderer.domElement.getBoundingClientRect()
    const ndc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    )
    const ray = new THREE.Raycaster()
    ray.setFromCamera(ndc, this.camera)
    const o = ray.ray.origin
    const d = ray.ray.direction
    const b = o.dot(d)
    const h = b * b - (o.lengthSq() - 1)
    if (h < 0) return null
    const t = -b - Math.sqrt(h)
    if (t < 0) return null
    const p = o.clone().addScaledVector(d, t)
    const ll = vec3ToLatLon([p.x, p.y, p.z] as Vec3)
    return { lat: ll.lat, lon: ll.lon }
  }

  private handleMove = (event: PointerEvent) => this.hoverCallback(this.pointAt(event))
  private handleLeave = () => this.hoverCallback(null)
  private handleDown = (event: PointerEvent) => {
    this.pointerDown = { x: event.clientX, y: event.clientY }
  }
  private handleUp = (event: PointerEvent) => {
    const down = this.pointerDown
    this.pointerDown = null
    if (!down || Math.hypot(event.clientX - down.x, event.clientY - down.y) > 4) return
    const point = this.pointAt(event)
    if (point) this.pickCallback(point)
  }

  // -- camera -------------------------------------------------------------------------------------------

  flyTo(lat: number, lon: number, dist?: number): void {
    const to = new THREE.Vector3(...latLonToVec3(lat, lon, dist ?? this.camera.position.length()))
    this.flight = { from: this.camera.position.clone(), to, start: performance.now(), ms: 900 }
  }

  zoom(factor: number): void {
    const len = Math.min(9, Math.max(1.25, this.camera.position.length() * factor))
    this.camera.position.setLength(len)
    this.cameraCallback(this.getCamera())
  }

  resetView(): void {
    this.flyTo(HOME.lat, HOME.lon, HOME.dist)
  }

  setAutoRotate(on: boolean): void {
    if (this.controls) this.controls.autoRotate = on
  }

  getCamera(): CameraState {
    const p = this.camera.position
    const ll = vec3ToLatLon([p.x, p.y, p.z])
    return { lat: ll.lat, lon: ll.lon, dist: ll.r }
  }

  setCamera(camera: CameraState): void {
    this.camera.position.set(...latLonToVec3(camera.lat, camera.lon, camera.dist))
    this.camera.lookAt(0, 0, 0)
  }

  snapshot(): string {
    if (!this.renderer) return ''
    this.draw()
    return this.renderer.domElement.toDataURL('image/png')
  }

  benchmark(): BenchmarkHooks {
    cancelAnimationFrame(this.frame)
    if (this.controls) {
      this.controls.enabled = false
      this.controls.autoRotate = false
    }
    this.flight = null
    const gl = this.renderer?.getContext() as WebGL2RenderingContext | undefined
    const pixel = new Uint8Array(4)
    return {
      gl: gl ?? null,
      setCamera: (cam) =>
        this.setCamera({ lat: cam.elevationDeg, lon: cam.azimuthDeg, dist: cam.distance }),
      renderFrame: () => this.draw(),
      finishFrame: () => gl?.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel),
    }
  }
}

/** True when the browser can create a WebGL 2 context. */
export function webgl2Available(): boolean {
  if (typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)) return false
  try {
    const canvas = document.createElement('canvas')
    return Boolean(canvas.getContext('webgl2'))
  } catch {
    return false
  }
}
