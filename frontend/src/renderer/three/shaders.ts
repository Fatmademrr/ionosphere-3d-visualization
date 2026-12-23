/**
 * GLSL (WebGL 2) for the globe. All meshes sit at the origin with Earth radius 1, so object space
 * is world space. Latitude/longitude follow src/lib/geo.ts: lon = atan(-z, x), lat = asin(y / r).
 */

const COMMON = /* glsl */ `
  #define PI 3.141592653589793
  float latOf(vec3 p) { return degrees(asin(clamp(p.y / length(p), -1.0, 1.0))); }
  float lonOf(vec3 p) { return degrees(atan(-p.z, p.x)); }
`

export const passVertex = /* glsl */ `
  varying vec3 vPos;
  void main() {
    vPos = (modelMatrix * vec4(position, 1.0)).xyz;
    gl_Position = projectionMatrix * viewMatrix * vec4(vPos, 1.0);
  }
`

/** Night-blue globe in dark space: deep navy ocean, slate land, day/night shading from the subsolar direction. */
export const earthFragment = /* glsl */ `
  ${COMMON}
  uniform sampler2D landMask;
  uniform vec3 sunDir;
  uniform float nightOn;
  varying vec3 vPos;
  void main() {
    vec3 n = normalize(vPos);
    vec2 uv = vec2((lonOf(n) + 180.0) / 360.0, (latOf(n) + 90.0) / 180.0);
    float land = texture2D(landMask, uv).r;
    vec3 col = mix(vec3(0.030, 0.062, 0.128), vec3(0.105, 0.150, 0.225), land);
    float d = dot(n, normalize(sunDir));
    float day = smoothstep(-0.10, 0.15, d);
    col *= mix(1.0, mix(0.42, 1.12, day), nightOn);
    vec3 viewDir = normalize(cameraPosition - vPos);
    float rim = pow(1.0 - max(dot(n, viewDir), 0.0), 3.0);
    col = mix(col, vec3(0.28, 0.48, 0.85), 0.45 * rim);
    gl_FragColor = vec4(col, 1.0);
  }
`

/**
 * A 2D field draped over a shell: manual bilinear interpolation of a float texture (missing cells
 * are -1e30 and drop out of the weights), colour from a 256-entry LUT, optional 45-degree hatching
 * where the model filled the cell (flag bit 8).
 */
export const fieldFragment = /* glsl */ `
  ${COMMON}
  precision highp float;
  precision highp sampler2D;
  uniform sampler2D values;
  uniform sampler2D flags;
  uniform sampler2D lut;
  uniform vec2 range;
  uniform float opacity;
  uniform vec4 axes; // lat0, dlat, lon0, dlon
  uniform vec2 size; // nlat, nlon
  uniform float hatchOn;
  uniform float hasFlags;
  uniform vec3 sunDir;
  uniform float nightOn;
  varying vec3 vPos;

  float fetchValue(int i, int j) {
    return texelFetch(values, ivec2(j, i), 0).r;
  }

  void main() {
    vec3 n = normalize(vPos);
    float fi = clamp((latOf(n) - axes.x) / axes.y, 0.0, size.x - 1.0);
    float fj = mod((lonOf(n) - axes.z) / axes.w, size.y);
    int i0 = int(min(floor(fi), size.x - 2.0));
    int j0 = int(floor(fj));
    int j1 = int(mod(float(j0 + 1), size.y));
    float ti = fi - float(i0);
    float tj = fj - floor(fj);
    float v[4];
    v[0] = fetchValue(i0, j0); v[1] = fetchValue(i0, j1);
    v[2] = fetchValue(i0 + 1, j0); v[3] = fetchValue(i0 + 1, j1);
    float w[4];
    w[0] = (1.0 - ti) * (1.0 - tj); w[1] = (1.0 - ti) * tj; w[2] = ti * (1.0 - tj); w[3] = ti * tj;
    float sum = 0.0;
    float wsum = 0.0;
    for (int k = 0; k < 4; k++) {
      if (v[k] > -1e29) { sum += w[k] * v[k]; wsum += w[k]; }
    }
    if (wsum < 0.25) discard;
    float value = sum / wsum;
    float t = clamp((value - range.x) / (range.y - range.x), 0.0, 1.0);
    vec3 col = texture2D(lut, vec2(t, 0.5)).rgb;
    if (hatchOn > 0.5 && hasFlags > 0.5) {
      int ni = int(floor(fi + 0.5));
      int nj = int(mod(floor(fj + 0.5), size.y));
      float flag = texelFetch(flags, ivec2(nj, ni), 0).r;
      bool modelFilled = mod(floor(flag / 8.0), 2.0) > 0.5;
      if (modelFilled && mod(gl_FragCoord.x + gl_FragCoord.y, 9.0) < 1.6) col *= 0.45;
    }
    float d = dot(n, normalize(sunDir));
    col *= mix(1.0, mix(0.62, 1.0, smoothstep(-0.1, 0.15, d)), nightOn);
    // a floating shell: low values thin out so the globe shows through, the limb thickens and
    // brightens a little (looking through more of the shell), which gives the layer its depth
    vec3 viewDir = normalize(cameraPosition - vPos);
    float limb = pow(1.0 - max(dot(n, viewDir), 0.0), 2.5);
    col = mix(col, vec3(1.0), 0.18 * limb);
    float alpha = opacity * mix(0.38 + 0.62 * t, 1.0, limb);
    gl_FragColor = vec4(col, alpha);
  }
`

/** Electron density at one altitude: a shell sampling the 3D texture at a fixed depth. */
export const sliceFragment = /* glsl */ `
  ${COMMON}
  precision highp float;
  precision highp sampler3D;
  uniform sampler3D volume;
  uniform sampler2D lut;
  uniform vec4 axes; // lat0, dlat, lon0, dlon
  uniform vec3 size; // nalt, nlat, nlon
  uniform vec2 altAxis; // alt0, dalt
  uniform vec2 logRange; // quantisation range
  uniform vec2 showRange; // displayed log10 Ne range
  uniform float sliceKm;
  uniform float opacity;
  varying vec3 vPos;
  void main() {
    vec3 n = normalize(vPos);
    vec3 uvw = vec3(
      ((lonOf(n) - axes.z) / axes.w + 0.5) / size.z,
      ((latOf(n) - axes.x) / axes.y + 0.5) / size.y,
      ((sliceKm - altAxis.x) / altAxis.y + 0.5) / size.x);
    float q = texture(volume, uvw).r * 255.0;
    if (q < 0.5) discard;
    float lg = logRange.x + (q - 1.0) / 254.0 * (logRange.y - logRange.x);
    float t = clamp((lg - showRange.x) / (showRange.y - showRange.x), 0.0, 1.0);
    gl_FragColor = vec4(texture2D(lut, vec2(t, 0.5)).rgb, opacity);
  }
`

/**
 * Ray marching through the ionospheric shell (front-to-back emission-absorption). The ray runs from
 * where it enters the outer shell to where it leaves it or hits the Earth; alt = (r - 1) R / ex.
 */
export const volumeFragment = /* glsl */ `
  ${COMMON}
  precision highp float;
  precision highp sampler3D;
  uniform sampler3D volume;
  uniform sampler2D lut;
  uniform vec4 axes; // lat0, dlat, lon0, dlon
  uniform vec3 size; // nalt, nlat, nlon
  uniform vec2 altAxis; // alt0, dalt
  uniform vec2 logRange;
  uniform vec2 showRange;
  uniform float opacity;
  uniform float rTop;
  uniform float rBottom;
  uniform float exaggeration;
  varying vec3 vPos;
  const int MAX_STEPS = 192;
  // physical sampling distance: 2.5 altitude cells, ample for a smooth Chapman profile with
  // trilinear filtering; rays through the globe's face need ~40 steps, limb rays up to MAX_STEPS
  const float STEP_KM = 25.0;
  const float EARTH_KM = 6371.0;

  float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }

  void main() {
    vec3 ro = cameraPosition;
    vec3 rd = normalize(vPos - ro);
    float b = dot(ro, rd);
    float h = b * b - (dot(ro, ro) - rTop * rTop);
    if (h < 0.0) discard;
    float tNear = max(-b - sqrt(h), 0.0);
    float tFar = -b + sqrt(h);
    float he = b * b - (dot(ro, ro) - 1.0);
    if (he > 0.0) {
      float tEarth = -b - sqrt(he);
      if (tEarth > 0.0) tFar = min(tFar, tEarth);
    }
    if (tFar <= tNear) discard;
    float len = tFar - tNear;
    int n = int(clamp(ceil(len * EARTH_KM / (STEP_KM * exaggeration)), 8.0, float(MAX_STEPS)));
    float dt = len / float(n);
    float jitter = hash(gl_FragCoord.xy);
    vec4 acc = vec4(0.0);
    for (int i = 0; i < MAX_STEPS; i++) {
      if (i >= n) break;
      vec3 p = ro + rd * (tNear + (float(i) + jitter) * dt);
      float r = length(p);
      if (r < rBottom || r > rTop) continue;
      float alt = (r - 1.0) * EARTH_KM / exaggeration;
      vec3 uvw = vec3(
        ((lonOf(p) - axes.z) / axes.w + 0.5) / size.z,
        ((latOf(p) - axes.x) / axes.y + 0.5) / size.y,
        ((alt - altAxis.x) / altAxis.y + 0.5) / size.x);
      float q = texture(volume, uvw).r * 255.0;
      if (q < 0.5) continue;
      float lg = logRange.x + (q - 1.0) / 254.0 * (logRange.y - logRange.x);
      float t = clamp((lg - showRange.x) / (showRange.y - showRange.x), 0.0, 1.0);
      if (t <= 0.0) continue;
      vec3 col = texture2D(lut, vec2(t, 0.5)).rgb;
      float dkm = dt * EARTH_KM / exaggeration; // physical path length of the step
      float a = 1.0 - exp(-opacity * 0.004 * t * t * t * dkm);
      acc.rgb += (1.0 - acc.a) * a * col;
      acc.a += (1.0 - acc.a) * a;
      if (acc.a > 0.97) break;
    }
    if (acc.a < 0.003) discard;
    gl_FragColor = acc; // premultiplied
  }
`

/** Thin atmosphere rim seen from outside. */
export const glowFragment = /* glsl */ `
  varying vec3 vPos;
  void main() {
    vec3 n = normalize(vPos);
    vec3 viewDir = normalize(cameraPosition - vPos);
    float rim = pow(clamp(1.0 - abs(dot(n, viewDir)), 0.0, 1.0), 4.0);
    gl_FragColor = vec4(vec3(0.30, 0.55, 1.0) * rim, rim * 0.75);
  }
`

/** Full-screen quad that lays the reduced-resolution volume pass (premultiplied) over the frame. */
export const compositeVertex = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`

export const compositeFragment = /* glsl */ `
  uniform sampler2D tex;
  varying vec2 vUv;
  void main() {
    gl_FragColor = texture2D(tex, vUv);
  }
`
