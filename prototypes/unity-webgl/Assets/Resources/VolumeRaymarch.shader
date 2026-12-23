// Ray-marched electron-density shell for the Unity WebGL prototype (issue C4).
//
// Same model as the Three.js prototype on the ionolander-test branch, so the C5 comparison is fair:
// Earth radius 1, the 80-1000 km shell exaggerated 4x, a sample every 25 km of physical path, the
// orange electron-density ramp and the opacity law a = 1 - exp(-opacity * 0.004 * t^3 * dkm).
// The volume is the shared benchmark file (tools/bench/make_synthetic_volume.py): bytes ordered
// (altitude, latitude, longitude), longitude fastest, log10(Ne) = 9 + 3 * byte / 255.
Shader "Ionolander/VolumeRaymarch"
{
    Properties
    {
        _Volume ("Volume (R8, x = lon, y = lat, z = alt)", 3D) = "" {}
        _Size ("Samples per axis", Float) = 128
        _Exaggeration ("Vertical exaggeration", Float) = 4
        _Opacity ("Opacity", Float) = 0.6
        _ShowRange ("Shown log10(Ne) range", Vector) = (11, 12.6, 0, 0)
    }
    SubShader
    {
        Tags { "Queue" = "Transparent" "RenderType" = "Transparent" "IgnoreProjector" = "True" }
        // Back faces of the outer sphere, so every pixel covered by the shell runs the ray march; the
        // entry point and the Earth occlusion are computed analytically below.
        Cull Front
        ZWrite Off
        ZTest Always
        Blend One OneMinusSrcAlpha

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.5
            #include "UnityCG.cginc"

            #define MAX_STEPS 192
            #define STEP_KM 25.0
            #define EARTH_KM 6371.0
            #define ALT_MIN_KM 80.0
            #define ALT_MAX_KM 1000.0
            #define LOG_MIN 9.0
            #define LOG_MAX 12.0

            sampler3D _Volume;
            float _Size;
            float _Exaggeration;
            float _Opacity;
            float4 _ShowRange;

            struct v2f
            {
                float4 pos : SV_POSITION;
                float3 world : TEXCOORD0;
            };

            v2f vert(appdata_base v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.world = mul(unity_ObjectToWorld, v.vertex).xyz;
                return o;
            }

            float hash(float2 p) { return frac(sin(dot(p, float2(12.9898, 78.233))) * 43758.5453); }

            // Orange electron-density ramp of the ionolander-test client (frontend/src/lib/colormap.ts,
            // orangeScale), sampled at 9 evenly spaced points and interpolated linearly.
            float3 ramp(float t)
            {
                const float3 stops[9] = {
                    float3(0.333, 0.129, 0.024), float3(0.467, 0.173, 0.000), float3(0.588, 0.239, 0.051),
                    float3(0.714, 0.310, 0.098), float3(0.855, 0.373, 0.118), float3(0.980, 0.447, 0.188),
                    float3(1.000, 0.612, 0.443), float3(0.996, 0.761, 0.667), float3(0.996, 0.898, 0.859)
                };
                float x = saturate(t) * 8.0;
                int k = min((int)x, 7);
                return lerp(stops[k], stops[k + 1], x - k);
            }

            float displayRadius(float altKm) { return 1.0 + altKm * _Exaggeration / EARTH_KM; }

            fixed4 frag(v2f i) : SV_Target
            {
                float rTop = displayRadius(ALT_MAX_KM);
                float rBottom = displayRadius(ALT_MIN_KM);
                float3 ro = _WorldSpaceCameraPos;
                float3 rd = normalize(i.world - ro);
                float b = dot(ro, rd);
                float h = b * b - (dot(ro, ro) - rTop * rTop);
                if (h < 0.0) discard;
                float tNear = max(-b - sqrt(h), 0.0);
                float tFar = -b + sqrt(h);
                float he = b * b - (dot(ro, ro) - 1.0);
                if (he > 0.0)
                {
                    float tEarth = -b - sqrt(he);
                    if (tEarth > 0.0) tFar = min(tFar, tEarth);
                }
                if (tFar <= tNear) discard;

                float len = tFar - tNear;
                int n = (int)clamp(ceil(len * EARTH_KM / (STEP_KM * _Exaggeration)), 8.0, (float)MAX_STEPS);
                float dt = len / n;
                float dkm = dt * EARTH_KM / _Exaggeration; // physical path length of one step
                float jitter = hash(i.pos.xy);
                float dLat = 180.0 / (_Size - 1.0);
                float dLon = 360.0 / _Size;
                float dAlt = (ALT_MAX_KM - ALT_MIN_KM) / (_Size - 1.0);
                float4 acc = 0;

                [loop]
                for (int k = 0; k < MAX_STEPS; k++)
                {
                    if (k >= n) break;
                    float3 p = ro + rd * (tNear + (k + jitter) * dt);
                    float r = length(p);
                    if (r < rBottom || r > rTop) continue;
                    float alt = (r - 1.0) * EARTH_KM / _Exaggeration;
                    float lat = degrees(asin(clamp(p.y / r, -1.0, 1.0)));
                    float lon = degrees(atan2(p.z, p.x)); // Unity is left-handed: +z here is -z in Three.js
                    float3 uvw = float3(
                        ((lon + 180.0) / dLon + 0.5) / _Size,
                        ((lat + 90.0) / dLat + 0.5) / _Size,
                        ((alt - ALT_MIN_KM) / dAlt + 0.5) / _Size);
                    float q = tex3Dlod(_Volume, float4(uvw, 0)).r * 255.0;
                    float lg = LOG_MIN + (LOG_MAX - LOG_MIN) * q / 255.0;
                    float t = saturate((lg - _ShowRange.x) / (_ShowRange.y - _ShowRange.x));
                    if (t <= 0.0) continue;
                    float a = 1.0 - exp(-_Opacity * 0.004 * t * t * t * dkm);
                    acc.rgb += (1.0 - acc.a) * a * ramp(t);
                    acc.a += (1.0 - acc.a) * a;
                    if (acc.a > 0.97) break;
                }
                if (acc.a < 0.003) discard;
                return acc; // premultiplied alpha
            }
            ENDCG
        }
    }
}
