// Plain globe for the Unity WebGL prototype (issue C4): ocean colour, day/night shading with the
// sub-solar point at longitude 0 (the day side of the benchmark volume) and a 30-degree graticule.
Shader "Ionolander/Earth"
{
    SubShader
    {
        Tags { "Queue" = "Geometry" "RenderType" = "Opaque" }
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            struct v2f
            {
                float4 pos : SV_POSITION;
                float3 n : TEXCOORD0;
            };

            v2f vert(appdata_base v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.n = normalize(mul((float3x3)unity_ObjectToWorld, v.vertex.xyz));
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                float3 n = normalize(i.n);
                float lat = degrees(asin(clamp(n.y, -1.0, 1.0)));
                float lon = degrees(atan2(n.z, n.x));
                float day = saturate(dot(n, float3(1, 0, 0)) * 0.8 + 0.25);
                float3 col = lerp(float3(0.015, 0.03, 0.07), float3(0.06, 0.16, 0.30), day);
                float2 g = abs(frac(float2(lat, lon) / 30.0 + 0.5) - 0.5) * 30.0;
                float graticule = 1.0 - saturate(min(g.x, g.y) / 0.35);
                col += graticule * 0.06;
                return fixed4(col, 1);
            }
            ENDCG
        }
    }
}
