#line 1 "Present.hlsl"
cbuffer Animation : register(b0)
{
    float Seconds;
    float AspectRatio;
    float2 Padding;
};

struct VertexOut
{
    float4 position : SV_Position;
    float2 uv : TEXCOORD0;
};

VertexOut Vertex(uint id : SV_VertexID)
{
    VertexOut output;
    output.uv = float2((id << 1) & 2, id & 2);
    output.position = float4(output.uv * float2(2, -2) + float2(-1, 1), 0, 1);
    return output;
}

float4 Pixel(VertexOut input) : SV_Target
{
    float2 p = input.uv;
    float wave = 0.5 + 0.5 * sin(p.x * 30 + p.y * 9 + Seconds * 5);
    float3 color = lerp(float3(0.03, 0.07, 0.21), float3(0.07, 0.55, 0.68), wave);
    float2 center = 0.5 + float2(0.36 * sin(Seconds * 2.1), 0.24 * cos(Seconds * 2.1));
    float radius = length((p - center) * float2(AspectRatio, 1));
    float disc = 1 - smoothstep(0.081, 0.086, radius);
    return float4(lerp(color, float3(1, 0.78, 0.24), disc), 1);
}
