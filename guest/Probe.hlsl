cbuffer Workload : register(b0)
{
    uint Seed;
    uint Rounds;
    uint2 Padding;
};

Texture2D<uint> Previous : register(t0);

float4 Vertex(uint vertex : SV_VertexID) : SV_Position
{
    float2 corner = float2((vertex << 1) & 2, vertex & 2);
    return float4(corner * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

uint Pixel(float4 position : SV_Position) : SV_Target
{
    uint2 pixel = uint2(position.xy);
    uint value = Previous.Load(int3(pixel, 0)) ^ Seed;
    value ^= pixel.x * 0x9E3779B9u;
    value ^= pixel.y * 0x85EBCA6Bu;

    [loop]
    for (uint round = 0; round < Rounds; ++round)
    {
        value ^= value >> 16;
        value *= 0x7FEB352Du;
        value ^= value >> 15;
        value = value * 0x846CA68Bu + (round + 1u);
    }
    return value ^ (value >> 16);
}
