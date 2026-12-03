using System;
using System.Collections.Generic;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

class D3D11FmtTest {
    const uint DXGI_FORMAT_R32G32B32A32_FLOAT = 2;
    const uint DXGI_FORMAT_R32G32B32A32_UINT  = 3;
    const uint DXGI_FORMAT_R32G32B32A32_SINT  = 4;
    const uint DXGI_FORMAT_R32G32B32_TYPELESS = 5;
    const uint DXGI_FORMAT_R32G32B32_FLOAT    = 6;
    const uint DXGI_FORMAT_R32G32B32_UINT     = 7;
    const uint DXGI_FORMAT_R32G32B32_SINT     = 8;
    const uint DXGI_FORMAT_R8G8B8A8_UNORM     = 28;
    const uint DXGI_FORMAT_R8G8_B8G8_UNORM    = 68;
    const uint DXGI_FORMAT_G8R8_G8B8_UNORM    = 69;

    const uint D3D11_USAGE_DEFAULT = 0;
    const uint D3D11_USAGE_STAGING = 3;
    const uint D3D11_BIND_VERTEX_BUFFER = 0x1;
    const uint D3D11_BIND_SHADER_RESOURCE = 0x8;
    const uint D3D11_BIND_RENDER_TARGET = 0x20;
    const uint D3D11_CPU_ACCESS_READ = 0x20000;
    const uint D3D11_RESOURCE_MISC_TEXTURECUBE = 0x4;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DXGI_ADAPTER_DESC1 {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Description;
        public uint VendorId, DeviceId, SubSysId, Revision;
        public UIntPtr DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
        public uint LuidLow; public int LuidHigh;
        public uint Flags;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_BUFFER_DESC {
        public uint ByteWidth, Usage, BindFlags, CPUAccessFlags, MiscFlags, StructureByteStride;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_TEXTURE1D_DESC {
        public uint Width, MipLevels, ArraySize, Format, Usage, BindFlags, CPUAccessFlags, MiscFlags;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_TEXTURE2D_DESC {
        public uint Width, Height, MipLevels, ArraySize, Format, SampleCount, SampleQuality, Usage, BindFlags, CPUAccessFlags, MiscFlags;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_TEXTURE3D_DESC {
        public uint Width, Height, Depth, MipLevels, Format, Usage, BindFlags, CPUAccessFlags, MiscFlags;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_SUBRESOURCE_DATA {
        public IntPtr pSysMem;
        public uint SysMemPitch, SysMemSlicePitch;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_MAPPED_SUBRESOURCE {
        public IntPtr pData;
        public uint RowPitch, DepthPitch;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_BOX {
        public uint left, top, front, right, bottom, back;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_VIEWPORT {
        public float TopLeftX, TopLeftY, Width, Height, MinDepth, MaxDepth;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_SRV_DESC {
        public uint Format, ViewDimension;
        public uint P0, P1, P2, P3;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_SAMPLER_DESC {
        public uint Filter, AddressU, AddressV, AddressW;
        public float MipLODBias;
        public uint MaxAnisotropy, ComparisonFunc;
        public float B0, B1, B2, B3;
        public float MinLOD, MaxLOD;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_INPUT_ELEMENT_DESC {
        public IntPtr SemanticName;
        public uint SemanticIndex, Format, InputSlot, AlignedByteOffset, InputSlotClass, InstanceDataStepRate;
    }

    [DllImport("dxgi.dll")] static extern int CreateDXGIFactory1(ref Guid riid, out IntPtr ppFactory);
    [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(
        IntPtr pAdapter, uint DriverType, IntPtr Software, uint Flags,
        uint[] pFeatureLevels, uint FeatureLevels, uint SDKVersion,
        out IntPtr ppDevice, out uint pFeatureLevel, out IntPtr ppImmediateContext);
    [DllImport("d3dcompiler_47.dll", CallingConvention = CallingConvention.StdCall)]
    static extern int D3DCompile(
        byte[] pSrcData, UIntPtr SrcDataSize, string pSourceName,
        IntPtr pDefines, IntPtr pInclude, string pEntrypoint, string pTarget,
        uint Flags1, uint Flags2, out IntPtr ppCode, out IntPtr ppErrorMsgs);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void ReleaseDel(IntPtr s);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate IntPtr GetBufPtrDel(IntPtr s);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate UIntPtr GetBufSizeDel(IntPtr s);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int EnumAdapters1Del(IntPtr s, uint i, out IntPtr a);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int GetDesc1Del(IntPtr s, out DXGI_ADAPTER_DESC1 d);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateBufferDel(IntPtr d, ref D3D11_BUFFER_DESC desc, IntPtr init, out IntPtr res);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateTex1DDel(IntPtr d, ref D3D11_TEXTURE1D_DESC desc, IntPtr init, out IntPtr res);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateTex2DDel(IntPtr d, ref D3D11_TEXTURE2D_DESC desc, IntPtr init, out IntPtr res);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateTex3DDel(IntPtr d, ref D3D11_TEXTURE3D_DESC desc, IntPtr init, out IntPtr res);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateSRVDel(IntPtr d, IntPtr res, IntPtr desc, out IntPtr srv);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateRTVDel(IntPtr d, IntPtr res, IntPtr desc, out IntPtr rtv);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateInputLayoutDel(IntPtr d, D3D11_INPUT_ELEMENT_DESC[] elems, uint n, IntPtr bc, UIntPtr len, out IntPtr il);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateVSDel(IntPtr d, IntPtr bc, UIntPtr len, IntPtr cl, out IntPtr vs);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreatePSDel(IntPtr d, IntPtr bc, UIntPtr len, IntPtr cl, out IntPtr ps);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateSamplerDel(IntPtr d, ref D3D11_SAMPLER_DESC desc, out IntPtr samp);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CheckFmtSupportDel(IntPtr d, uint fmt, out uint sup);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void PSSetSRVDel(IntPtr c, uint slot, uint num, IntPtr[] srvs);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void PSSetShaderDel(IntPtr c, IntPtr ps, IntPtr ci, uint n);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void PSSetSamplersDel(IntPtr c, uint slot, uint num, IntPtr[] samps);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void VSSetShaderDel(IntPtr c, IntPtr vs, IntPtr ci, uint n);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void DrawDel(IntPtr c, uint vc, uint start);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int MapDel(IntPtr c, IntPtr res, uint sub, uint type, uint flags, out D3D11_MAPPED_SUBRESOURCE m);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UnmapDel(IntPtr c, IntPtr res, uint sub);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void IASetILDel(IntPtr c, IntPtr il);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void IASetVBDel(IntPtr c, uint slot, uint n, IntPtr[] bufs, uint[] strides, uint[] offsets);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void IASetTopoDel(IntPtr c, uint topo);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void OMSetRTVDel(IntPtr c, uint n, IntPtr[] rtvs, IntPtr dsv);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void RSSetVPDel(IntPtr c, uint n, ref D3D11_VIEWPORT vp);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void CopySubRegDel(IntPtr c, IntPtr dst, uint dstSub, uint dx, uint dy, uint dz, IntPtr src, uint srcSub, ref D3D11_BOX box);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void CopyResDel(IntPtr c, IntPtr dst, IntPtr src);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UpdateSubDel(IntPtr c, IntPtr dst, uint sub, IntPtr box, IntPtr data, uint rowPitch, uint depthPitch);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void ClearRTVDel(IntPtr c, IntPtr rtv, float[] rgba);

    static T VT<T>(IntPtr obj, int slot) where T : class {
        IntPtr vt = Marshal.ReadIntPtr(obj);
        IntPtr fn = Marshal.ReadIntPtr(vt, slot * IntPtr.Size);
        return Marshal.GetDelegateForFunctionPointer(fn, typeof(T)) as T;
    }
    static void Rel(IntPtr p) { if (p != IntPtr.Zero) VT<ReleaseDel>(p, 2)(p); }

    static IntPtr CompileShader(string src, string entry, string target) {
        byte[] bytes = Encoding.ASCII.GetBytes(src);
        IntPtr code, err;
        int hr = D3DCompile(bytes, (UIntPtr)bytes.Length, "t.hlsl", IntPtr.Zero, IntPtr.Zero, entry, target, 0, 0, out code, out err);
        if (hr < 0) {
            string msg = err != IntPtr.Zero ? Marshal.PtrToStringAnsi(VT<GetBufPtrDel>(err, 3)(err)) : ("hr=0x" + hr.ToString("X8"));
            Rel(err);
            throw new Exception("Shader compile failed (" + entry + "): " + msg);
        }
        Rel(err);
        return code;
    }

    static byte[] RenderAndReadback(IntPtr dev, IntPtr ctx, IntPtr vs, string psHlsl, IntPtr srv, IntPtr samp, uint outW, uint outH, uint rtFmt, uint bpp) {
        IntPtr psBlob = CompileShader(psHlsl, "main", "ps_4_0");
        IntPtr ps;
        int hr = VT<CreatePSDel>(dev, 15)(dev, VT<GetBufPtrDel>(psBlob, 3)(psBlob), VT<GetBufSizeDel>(psBlob, 4)(psBlob), IntPtr.Zero, out ps);
        Rel(psBlob);
        if (hr < 0) throw new Exception("CreatePS failed 0x" + hr.ToString("X8"));

        var rtDesc = new D3D11_TEXTURE2D_DESC { Width = outW, Height = outH, MipLevels = 1, ArraySize = 1, Format = rtFmt, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_RENDER_TARGET };
        var stDesc = new D3D11_TEXTURE2D_DESC { Width = outW, Height = outH, MipLevels = 1, ArraySize = 1, Format = rtFmt, SampleCount = 1, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
        IntPtr rt, st, rtv;
        hr = VT<CreateTex2DDel>(dev, 5)(dev, ref rtDesc, IntPtr.Zero, out rt);
        if (hr < 0) throw new Exception("CreateTex2D RT failed 0x" + hr.ToString("X8"));
        hr = VT<CreateTex2DDel>(dev, 5)(dev, ref stDesc, IntPtr.Zero, out st);
        if (hr < 0) throw new Exception("CreateTex2D ST failed 0x" + hr.ToString("X8"));
        hr = VT<CreateRTVDel>(dev, 9)(dev, rt, IntPtr.Zero, out rtv);
        if (hr < 0) throw new Exception("CreateRTV failed 0x" + hr.ToString("X8"));

        var vp = new D3D11_VIEWPORT { Width = outW, Height = outH, MaxDepth = 1.0f };
        VT<OMSetRTVDel>(ctx, 33)(ctx, 1, new IntPtr[] { rtv }, IntPtr.Zero);
        VT<RSSetVPDel>(ctx, 44)(ctx, 1, ref vp);
        VT<IASetTopoDel>(ctx, 24)(ctx, 4); // TRIANGLELIST
        VT<IASetILDel>(ctx, 17)(ctx, IntPtr.Zero);
        VT<VSSetShaderDel>(ctx, 11)(ctx, vs, IntPtr.Zero, 0);
        VT<PSSetShaderDel>(ctx, 9)(ctx, ps, IntPtr.Zero, 0);
        VT<PSSetSRVDel>(ctx, 8)(ctx, 0, 1, new IntPtr[] { srv });
        if (samp != IntPtr.Zero) VT<PSSetSamplersDel>(ctx, 10)(ctx, 0, 1, new IntPtr[] { samp });
        VT<DrawDel>(ctx, 13)(ctx, 3, 0);
        VT<PSSetSRVDel>(ctx, 8)(ctx, 0, 1, new IntPtr[] { IntPtr.Zero });
        VT<OMSetRTVDel>(ctx, 33)(ctx, 1, new IntPtr[] { IntPtr.Zero }, IntPtr.Zero);

        VT<CopyResDel>(ctx, 47)(ctx, st, rt);
        D3D11_MAPPED_SUBRESOURCE m;
        hr = VT<MapDel>(ctx, 14)(ctx, st, 0, 1, 0, out m);
        if (hr < 0) throw new Exception("Map RT staging failed 0x" + hr.ToString("X8"));
        byte[] result = new byte[outW * outH * bpp];
        for (uint y = 0; y < outH; y++) {
            Marshal.Copy(IntPtr.Add(m.pData, (int)(y * m.RowPitch)), result, (int)(y * outW * bpp), (int)(outW * bpp));
        }
        VT<UnmapDel>(ctx, 15)(ctx, st, 0);
        Rel(rtv); Rel(st); Rel(rt); Rel(ps);
        return result;
    }

    static byte[] StagingReadbackSub(IntPtr ctx, IntPtr stg, uint sub, uint rows, uint rowBytes, uint depth) {
        D3D11_MAPPED_SUBRESOURCE m;
        int hr = VT<MapDel>(ctx, 14)(ctx, stg, sub, 1, 0, out m);
        if (hr < 0) throw new Exception("Map staging failed 0x" + hr.ToString("X8"));
        byte[] outBuf = new byte[rows * rowBytes * depth];
        for (uint z = 0; z < depth; z++) {
            for (uint y = 0; y < rows; y++) {
                Marshal.Copy(IntPtr.Add(m.pData, (int)(z * m.DepthPitch + y * m.RowPitch)), outBuf, (int)((z * rows + y) * rowBytes), (int)rowBytes);
            }
        }
        VT<UnmapDel>(ctx, 15)(ctx, stg, sub);
        return outBuf;
    }

    static byte[] Make422Bytes(uint w, uint h, uint d, byte seed) {
        uint blocksX = (w + 1) / 2;
        byte[] b = new byte[blocksX * 4 * h * d];
        for (uint z = 0; z < d; z++)
        for (uint y = 0; y < h; y++)
        for (uint bx = 0; bx < blocksX; bx++) {
            int off = (int)(((z * h + y) * blocksX + bx) * 4);
            b[off + 0] = (byte)(0x10 + ((seed + bx * 17 + y * 31 + z * 7) & 0xDF));
            b[off + 1] = (byte)(0x20 + ((seed + bx * 29 + y * 13 + z * 11) & 0xCF));
            b[off + 2] = (byte)(0x30 + ((seed + bx * 43 + y * 19 + z * 23) & 0xBF));
            b[off + 3] = (byte)(0x40 + ((seed + bx * 59 + y * 37 + z * 29) & 0xAF));
        }
        return b;
    }

    static byte[] MakeRgb32FloatBytes(uint w, uint h, uint d, float seed) {
        byte[] b = new byte[w * h * d * 12];
        for (uint z = 0; z < d; z++)
        for (uint y = 0; y < h; y++)
        for (uint x = 0; x < w; x++) {
            int off = (int)(((z * h + y) * w + x) * 12);
            float r = (seed + x * 0.125f + y * 0.0625f + z * 0.25f) % 1.0f;
            float g = (seed * 2.0f + x * 0.05f + y * 0.2f + z * 0.15f) % 1.0f;
            float bl = (seed * 3.0f + x * 0.1f + y * 0.1f + z * 0.35f) % 1.0f;
            Buffer.BlockCopy(BitConverter.GetBytes(r), 0, b, off + 0, 4);
            Buffer.BlockCopy(BitConverter.GetBytes(g), 0, b, off + 4, 4);
            Buffer.BlockCopy(BitConverter.GetBytes(bl), 0, b, off + 8, 4);
        }
        return b;
    }

    static byte[] MakeRgb32UintBytes(uint w, uint h, uint d, uint seed) {
        byte[] b = new byte[w * h * d * 12];
        for (uint z = 0; z < d; z++)
        for (uint y = 0; y < h; y++)
        for (uint x = 0; x < w; x++) {
            int off = (int)(((z * h + y) * w + x) * 12);
            uint r = (seed + x * 101u + y * 1009u + z * 65537u);
            uint g = (seed * 3u + x * 211u + y * 2003u + z * 131071u);
            uint bl = (seed * 7u + x * 307u + y * 3001u + z * 262147u);
            Buffer.BlockCopy(BitConverter.GetBytes(r), 0, b, off + 0, 4);
            Buffer.BlockCopy(BitConverter.GetBytes(g), 0, b, off + 4, 4);
            Buffer.BlockCopy(BitConverter.GetBytes(bl), 0, b, off + 8, 4);
        }
        return b;
    }

    static Dictionary<string, byte[]> RunSuite(IntPtr dev, IntPtr ctx, string label, bool verbose) {
        var results = new Dictionary<string, byte[]>();
        string fsVs = @"
struct VSOut { float4 pos : SV_Position; };
VSOut main(uint id : SV_VertexID) {
    VSOut o;
    float2 p = float2((id == 1) ? 3.0 : -1.0, (id == 2) ? -3.0 : 1.0);
    o.pos = float4(p, 0.0, 1.0);
    return o;
}";
        IntPtr vsBlob = CompileShader(fsVs, "main", "vs_4_0");
        IntPtr vs;
        int hr = VT<CreateVSDel>(dev, 12)(dev, VT<GetBufPtrDel>(vsBlob, 3)(vsBlob), VT<GetBufSizeDel>(vsBlob, 4)(vsBlob), IntPtr.Zero, out vs);
        Rel(vsBlob);
        if (hr < 0) throw new Exception("CreateVS failed");

        var ptDesc = new D3D11_SAMPLER_DESC { Filter = 0, AddressU = 3, AddressV = 3, AddressW = 3, MaxAnisotropy = 1, MaxLOD = 1000.0f };
        var linDesc = new D3D11_SAMPLER_DESC { Filter = 0x15, AddressU = 3, AddressV = 3, AddressW = 3, MaxAnisotropy = 1, MaxLOD = 1000.0f };
        IntPtr sampPt, sampLin;
        VT<CreateSamplerDel>(dev, 23)(dev, ref ptDesc, out sampPt);
        VT<CreateSamplerDel>(dev, 23)(dev, ref linDesc, out sampLin);

        // CheckFormatSupport summary
        uint[] checkFmts = { 5, 6, 7, 8, 68, 69 };
        foreach (uint cf in checkFmts) {
            uint sup;
            VT<CheckFmtSupportDel>(dev, 29)(dev, cf, out sup);
            if (verbose) Console.WriteLine(string.Format("[{0}] CheckFormatSupport(fmt={1}) = 0x{2:X8}", label, cf, sup));
        }

        // ---- 1. 4:2:2 Exact byte-order probe + 2D mips (6x4 odd-width mips: 6x4, 3x2, 1x1) + UpdateSubresource + CopySubresourceRegion + Readback ----
        uint[] fmts422 = { DXGI_FORMAT_R8G8_B8G8_UNORM, DXGI_FORMAT_G8R8_G8B8_UNORM };
        foreach (uint fmt in fmts422) {
            string fname = fmt == 68 ? "R8G8_B8G8" : "G8R8_G8B8";
            // Exact 2x1 probe with bytes {0x11, 0x22, 0x33, 0x44}
            byte[] probeData = new byte[] { 0x11, 0x22, 0x33, 0x44 };
            GCHandle hProbe = GCHandle.Alloc(probeData, GCHandleType.Pinned);
            var initP = new D3D11_SUBRESOURCE_DATA { pSysMem = hProbe.AddrOfPinnedObject(), SysMemPitch = 4 };
            GCHandle hInitP = GCHandle.Alloc(initP, GCHandleType.Pinned);
            var dProbe = new D3D11_TEXTURE2D_DESC { Width = 2, Height = 1, MipLevels = 1, ArraySize = 1, Format = fmt, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            IntPtr tProbe, srvProbe;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref dProbe, hInitP.AddrOfPinnedObject(), out tProbe);
            hInitP.Free(); hProbe.Free();
            if (hr < 0) throw new Exception(fname + " 2x1 CreateTex2D failed 0x" + hr.ToString("X8"));
            hr = VT<CreateSRVDel>(dev, 7)(dev, tProbe, IntPtr.Zero, out srvProbe);
            if (hr < 0) throw new Exception(fname + " 2x1 CreateSRV failed 0x" + hr.ToString("X8"));
            byte[] pxLoad = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t : register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x, 0, 0)); }",
                srvProbe, IntPtr.Zero, 2, 1, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            results[fname + "_probe_load"] = pxLoad;
            if (verbose) Console.WriteLine(string.Format("[{0}] {1} {{11,22,33,44}} Load -> px0=({2:X2},{3:X2},{4:X2},{5:X2}) px1=({6:X2},{7:X2},{8:X2},{9:X2})",
                label, fname, pxLoad[0], pxLoad[1], pxLoad[2], pxLoad[3], pxLoad[4], pxLoad[5], pxLoad[6], pxLoad[7]));
            Rel(srvProbe); Rel(tProbe);

            // 6x4 with 3 mips (6x4 -> 3x2 -> 1x1) testing odd-width mip block rounding!
            byte[] m0 = Make422Bytes(6, 4, 1, (byte)(fmt + 1));
            byte[] m1 = Make422Bytes(3, 2, 1, (byte)(fmt + 2));
            byte[] m2 = Make422Bytes(1, 1, 1, (byte)(fmt + 3));
            GCHandle hm0 = GCHandle.Alloc(m0, GCHandleType.Pinned);
            GCHandle hm1 = GCHandle.Alloc(m1, GCHandleType.Pinned);
            GCHandle hm2 = GCHandle.Alloc(m2, GCHandleType.Pinned);
            var inits = new D3D11_SUBRESOURCE_DATA[] {
                new D3D11_SUBRESOURCE_DATA { pSysMem = hm0.AddrOfPinnedObject(), SysMemPitch = 12 },
                new D3D11_SUBRESOURCE_DATA { pSysMem = hm1.AddrOfPinnedObject(), SysMemPitch = 8 },
                new D3D11_SUBRESOURCE_DATA { pSysMem = hm2.AddrOfPinnedObject(), SysMemPitch = 4 },
            };
            GCHandle hInits = GCHandle.Alloc(inits, GCHandleType.Pinned);
            var d6 = new D3D11_TEXTURE2D_DESC { Width = 6, Height = 4, MipLevels = 3, ArraySize = 1, Format = fmt, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            var d6s = new D3D11_TEXTURE2D_DESC { Width = 6, Height = 4, MipLevels = 3, ArraySize = 1, Format = fmt, SampleCount = 1, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr t6, t6copy, t6stg, srv6;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref d6, hInits.AddrOfPinnedObject(), out t6);
            hInits.Free(); hm0.Free(); hm1.Free(); hm2.Free();
            if (hr < 0) throw new Exception(fname + " 6x4 CreateTex2D failed 0x" + hr.ToString("X8"));

            // Partial UpdateSubresource on mip 0 at x=2..6, y=1..3 (2-px aligned!)
            byte[] patch = Make422Bytes(4, 2, 1, 0x77);
            GCHandle hPatch = GCHandle.Alloc(patch, GCHandleType.Pinned);
            var ubox = new D3D11_BOX { left = 2, top = 1, front = 0, right = 6, bottom = 3, back = 1 };
            GCHandle hUbox = GCHandle.Alloc(ubox, GCHandleType.Pinned);
            VT<UpdateSubDel>(ctx, 48)(ctx, t6, 0, hUbox.AddrOfPinnedObject(), hPatch.AddrOfPinnedObject(), 8, 0);
            hUbox.Free(); hPatch.Free();

            // CopySubresourceRegion into second texture + full CopyResource
            VT<CreateTex2DDel>(dev, 5)(dev, ref d6, IntPtr.Zero, out t6copy);
            VT<CopyResDel>(ctx, 47)(ctx, t6copy, t6);
            var cbox = new D3D11_BOX { left = 0, top = 0, front = 0, right = 4, bottom = 2, back = 1 };
            VT<CopySubRegDel>(ctx, 46)(ctx, t6copy, 0, 2, 2, 0, t6, 0, ref cbox);

            VT<CreateSRVDel>(dev, 7)(dev, t6copy, IntPtr.Zero, out srv6);
            results[fname + "_6x4_m0_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x,(int)p.y,0)); }",
                srv6, IntPtr.Zero, 6, 4, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            results[fname + "_6x4_m1_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x,(int)p.y,1)); }",
                srv6, IntPtr.Zero, 3, 2, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            results[fname + "_6x4_m2_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3(0,0,2)); }",
                srv6, IntPtr.Zero, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            results[fname + "_6x4_pt_samp"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); SamplerState s:register(s0); float4 main(float4 p:SV_Position):SV_Target { return t.SampleLevel(s, p.xy/float2(6,4), 0); }",
                srv6, sampPt, 6, 4, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            results[fname + "_6x4_lin_samp"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); SamplerState s:register(s0); float4 main(float4 p:SV_Position):SV_Target { return t.SampleLevel(s, (p.xy+0.25)/float2(6,4), 0); }",
                srv6, sampLin, 6, 4, DXGI_FORMAT_R8G8B8A8_UNORM, 4);

            // Staging readback of all 3 mips!
            VT<CreateTex2DDel>(dev, 5)(dev, ref d6s, IntPtr.Zero, out t6stg);
            VT<CopyResDel>(ctx, 47)(ctx, t6stg, t6copy);
            results[fname + "_6x4_rb_m0"] = StagingReadbackSub(ctx, t6stg, 0, 4, 12, 1);
            results[fname + "_6x4_rb_m1"] = StagingReadbackSub(ctx, t6stg, 1, 2, 8, 1);
            results[fname + "_6x4_rb_m2"] = StagingReadbackSub(ctx, t6stg, 2, 1, 4, 1);
            Rel(srv6); Rel(t6stg); Rel(t6copy); Rel(t6);

            // 1D texture (8, mips=2)
            byte[] d1m0 = Make422Bytes(8, 1, 1, 0x31), d1m1 = Make422Bytes(4, 1, 1, 0x32);
            GCHandle h10 = GCHandle.Alloc(d1m0, GCHandleType.Pinned), h11 = GCHandle.Alloc(d1m1, GCHandleType.Pinned);
            var in1 = new D3D11_SUBRESOURCE_DATA[] {
                new D3D11_SUBRESOURCE_DATA { pSysMem = h10.AddrOfPinnedObject(), SysMemPitch = 16 },
                new D3D11_SUBRESOURCE_DATA { pSysMem = h11.AddrOfPinnedObject(), SysMemPitch = 8 },
            };
            GCHandle hin1 = GCHandle.Alloc(in1, GCHandleType.Pinned);
            var td1 = new D3D11_TEXTURE1D_DESC { Width = 8, MipLevels = 2, ArraySize = 1, Format = fmt, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            IntPtr t1, srv1;
            hr = VT<CreateTex1DDel>(dev, 4)(dev, ref td1, hin1.AddrOfPinnedObject(), out t1);
            hin1.Free(); h10.Free(); h11.Free();
            if (hr < 0) throw new Exception(fname + " 1D failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, t1, IntPtr.Zero, out srv1);
            results[fname + "_1d_m0"] = RenderAndReadback(dev, ctx, vs,
                "Texture1D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int2((int)p.x,0)); }",
                srv1, IntPtr.Zero, 8, 1, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            Rel(srv1); Rel(t1);

            // 2D Array (4x4, array=2, mips=2)
            var tdA = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 2, ArraySize = 2, Format = fmt, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            byte[][] arrB = { Make422Bytes(4,4,1,0x41), Make422Bytes(2,2,1,0x42), Make422Bytes(4,4,1,0x43), Make422Bytes(2,2,1,0x44) };
            GCHandle[] arrH = new GCHandle[4];
            var arrIn = new D3D11_SUBRESOURCE_DATA[4];
            for (int i = 0; i < 4; i++) { arrH[i] = GCHandle.Alloc(arrB[i], GCHandleType.Pinned); arrIn[i] = new D3D11_SUBRESOURCE_DATA { pSysMem = arrH[i].AddrOfPinnedObject(), SysMemPitch = (uint)((i%2==0)?8:4) }; }
            GCHandle hArrIn = GCHandle.Alloc(arrIn, GCHandleType.Pinned);
            IntPtr tA, srvA;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref tdA, hArrIn.AddrOfPinnedObject(), out tA);
            hArrIn.Free(); foreach (var h in arrH) h.Free();
            if (hr < 0) throw new Exception(fname + " 2DArray failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, tA, IntPtr.Zero, out srvA);
            results[fname + "_arr_s1m0"] = RenderAndReadback(dev, ctx, vs,
                "Texture2DArray<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int4((int)p.x,(int)p.y,1,0)); }",
                srvA, IntPtr.Zero, 4, 4, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            Rel(srvA); Rel(tA);

            // Cube (4x4, 6 faces, mips=1)
            var tdC = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 6, Format = fmt, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE, MiscFlags = D3D11_RESOURCE_MISC_TEXTURECUBE };
            GCHandle[] cH = new GCHandle[6];
            var cIn = new D3D11_SUBRESOURCE_DATA[6];
            for (int i = 0; i < 6; i++) { byte[] cb = Make422Bytes(4,4,1,(byte)(0x50+i)); cH[i] = GCHandle.Alloc(cb, GCHandleType.Pinned); cIn[i] = new D3D11_SUBRESOURCE_DATA { pSysMem = cH[i].AddrOfPinnedObject(), SysMemPitch = 8 }; }
            GCHandle hCIn = GCHandle.Alloc(cIn, GCHandleType.Pinned);
            IntPtr tC, srvC;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref tdC, hCIn.AddrOfPinnedObject(), out tC);
            hCIn.Free(); foreach (var h in cH) h.Free();
            if (hr < 0) throw new Exception(fname + " Cube failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, tC, IntPtr.Zero, out srvC);
            results[fname + "_cube"] = RenderAndReadback(dev, ctx, vs,
                "TextureCube<float4> t:register(t0); SamplerState s:register(s0); float4 main(float4 p:SV_Position):SV_Target { float2 u = p.xy/4.0*2-1; return t.SampleLevel(s, float3(1, u.y, u.x), 0); }",
                srvC, sampPt, 4, 4, DXGI_FORMAT_R8G8B8A8_UNORM, 4);
            Rel(srvC); Rel(tC);
        }

        // ---- 2. RGB32_FLOAT: 1D, 2D+mips+partialUpdate+CopySubReg+StagingRB, 2DArray, 3D+mips, Cube, AND VertexBuffer! ----
        {
            byte[] f2m0 = MakeRgb32FloatBytes(4, 4, 1, 0.11f), f2m1 = MakeRgb32FloatBytes(2, 2, 1, 0.22f);
            GCHandle h0 = GCHandle.Alloc(f2m0, GCHandleType.Pinned), h1 = GCHandle.Alloc(f2m1, GCHandleType.Pinned);
            var inF = new D3D11_SUBRESOURCE_DATA[] {
                new D3D11_SUBRESOURCE_DATA { pSysMem = h0.AddrOfPinnedObject(), SysMemPitch = 4*12 },
                new D3D11_SUBRESOURCE_DATA { pSysMem = h1.AddrOfPinnedObject(), SysMemPitch = 2*12 },
            };
            GCHandle hInF = GCHandle.Alloc(inF, GCHandleType.Pinned);
            var dF = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 2, ArraySize = 1, Format = DXGI_FORMAT_R32G32B32_FLOAT, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            var dFs = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 2, ArraySize = 1, Format = DXGI_FORMAT_R32G32B32_FLOAT, SampleCount = 1, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr tF, tFc, tFs, srvF;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref dF, hInF.AddrOfPinnedObject(), out tF);
            hInF.Free(); h0.Free(); h1.Free();
            if (hr < 0) throw new Exception("RGB32F 2D failed 0x" + hr.ToString("X8"));

            // Partial UpdateSubresource 2x2 at (1,1)
            byte[] fp = MakeRgb32FloatBytes(2, 2, 1, 0.77f);
            GCHandle hfp = GCHandle.Alloc(fp, GCHandleType.Pinned);
            var ub = new D3D11_BOX { left = 1, top = 1, front = 0, right = 3, bottom = 3, back = 1 };
            GCHandle hub = GCHandle.Alloc(ub, GCHandleType.Pinned);
            VT<UpdateSubDel>(ctx, 48)(ctx, tF, 0, hub.AddrOfPinnedObject(), hfp.AddrOfPinnedObject(), 2*12, 0);
            hub.Free(); hfp.Free();

            // Copy + CopySubresourceRegion
            VT<CreateTex2DDel>(dev, 5)(dev, ref dF, IntPtr.Zero, out tFc);
            VT<CopyResDel>(ctx, 47)(ctx, tFc, tF);
            var cb = new D3D11_BOX { left = 0, top = 0, front = 0, right = 2, bottom = 2, back = 1 };
            VT<CopySubRegDel>(ctx, 46)(ctx, tFc, 0, 2, 2, 0, tF, 0, ref cb);

            VT<CreateSRVDel>(dev, 7)(dev, tFc, IntPtr.Zero, out srvF);
            results["RGB32F_2d_m0_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x,(int)p.y,0)); }",
                srvF, IntPtr.Zero, 4, 4, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            results["RGB32F_2d_m1_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x,(int)p.y,1)); }",
                srvF, IntPtr.Zero, 2, 2, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            results["RGB32F_2d_lin_samp"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); SamplerState s:register(s0); float4 main(float4 p:SV_Position):SV_Target { return t.SampleLevel(s, (p.xy+0.25)/4.0, 0); }",
                srvF, sampLin, 4, 4, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);

            VT<CreateTex2DDel>(dev, 5)(dev, ref dFs, IntPtr.Zero, out tFs);
            VT<CopyResDel>(ctx, 47)(ctx, tFs, tFc);
            results["RGB32F_2d_rb_m0"] = StagingReadbackSub(ctx, tFs, 0, 4, 4*12, 1);
            results["RGB32F_2d_rb_m1"] = StagingReadbackSub(ctx, tFs, 1, 2, 2*12, 1);
            Rel(srvF); Rel(tFs); Rel(tFc); Rel(tF);

            // 3D Volume texture (4x4x2, mips=2) + Readback
            byte[] v0 = MakeRgb32FloatBytes(4, 4, 2, 0.33f), v1 = MakeRgb32FloatBytes(2, 2, 1, 0.44f);
            GCHandle hv0 = GCHandle.Alloc(v0, GCHandleType.Pinned), hv1 = GCHandle.Alloc(v1, GCHandleType.Pinned);
            var inV = new D3D11_SUBRESOURCE_DATA[] {
                new D3D11_SUBRESOURCE_DATA { pSysMem = hv0.AddrOfPinnedObject(), SysMemPitch = 4*12, SysMemSlicePitch = 4*4*12 },
                new D3D11_SUBRESOURCE_DATA { pSysMem = hv1.AddrOfPinnedObject(), SysMemPitch = 2*12, SysMemSlicePitch = 2*2*12 },
            };
            GCHandle hInV = GCHandle.Alloc(inV, GCHandleType.Pinned);
            var d3 = new D3D11_TEXTURE3D_DESC { Width = 4, Height = 4, Depth = 2, MipLevels = 2, Format = DXGI_FORMAT_R32G32B32_FLOAT, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            var d3s = new D3D11_TEXTURE3D_DESC { Width = 4, Height = 4, Depth = 2, MipLevels = 2, Format = DXGI_FORMAT_R32G32B32_FLOAT, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr t3, t3s, srv3;
            hr = VT<CreateTex3DDel>(dev, 6)(dev, ref d3, hInV.AddrOfPinnedObject(), out t3);
            hInV.Free(); hv0.Free(); hv1.Free();
            if (hr < 0) throw new Exception("RGB32F 3D failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, t3, IntPtr.Zero, out srv3);
            results["RGB32F_3d_z1_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture3D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int4((int)p.x,(int)p.y,1,0)); }",
                srv3, IntPtr.Zero, 4, 4, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            VT<CreateTex3DDel>(dev, 6)(dev, ref d3s, IntPtr.Zero, out t3s);
            VT<CopyResDel>(ctx, 47)(ctx, t3s, t3);
            results["RGB32F_3d_rb_m0"] = StagingReadbackSub(ctx, t3s, 0, 4, 4*12, 2);
            Rel(srv3); Rel(t3s); Rel(t3);

            // 1D texture
            byte[] f1 = MakeRgb32FloatBytes(8, 1, 1, 0.51f);
            GCHandle hf1 = GCHandle.Alloc(f1, GCHandleType.Pinned);
            var in1 = new D3D11_SUBRESOURCE_DATA { pSysMem = hf1.AddrOfPinnedObject(), SysMemPitch = 8*12 };
            GCHandle hin1 = GCHandle.Alloc(in1, GCHandleType.Pinned);
            var td1 = new D3D11_TEXTURE1D_DESC { Width = 8, MipLevels = 1, ArraySize = 1, Format = DXGI_FORMAT_R32G32B32_FLOAT, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            IntPtr t1, srv1;
            hr = VT<CreateTex1DDel>(dev, 4)(dev, ref td1, hin1.AddrOfPinnedObject(), out t1);
            hin1.Free(); hf1.Free();
            if (hr < 0) throw new Exception("RGB32F 1D failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, t1, IntPtr.Zero, out srv1);
            results["RGB32F_1d_load"] = RenderAndReadback(dev, ctx, vs,
                "Texture1D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int2((int)p.x,0)); }",
                srv1, IntPtr.Zero, 8, 1, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            Rel(srv1); Rel(t1);

            // Cube (4x4, 6 faces)
            var tdC = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 6, Format = DXGI_FORMAT_R32G32B32_FLOAT, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE, MiscFlags = D3D11_RESOURCE_MISC_TEXTURECUBE };
            GCHandle[] cH = new GCHandle[6];
            var cIn = new D3D11_SUBRESOURCE_DATA[6];
            for (int i = 0; i < 6; i++) { byte[] cbd = MakeRgb32FloatBytes(4,4,1,0.1f+i*0.13f); cH[i] = GCHandle.Alloc(cbd, GCHandleType.Pinned); cIn[i] = new D3D11_SUBRESOURCE_DATA { pSysMem = cH[i].AddrOfPinnedObject(), SysMemPitch = 4*12 }; }
            GCHandle hCIn = GCHandle.Alloc(cIn, GCHandleType.Pinned);
            IntPtr tC, srvC;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref tdC, hCIn.AddrOfPinnedObject(), out tC);
            hCIn.Free(); foreach (var h in cH) h.Free();
            if (hr < 0) throw new Exception("RGB32F Cube failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, tC, IntPtr.Zero, out srvC);
            results["RGB32F_cube"] = RenderAndReadback(dev, ctx, vs,
                "TextureCube<float4> t:register(t0); SamplerState s:register(s0); float4 main(float4 p:SV_Position):SV_Target { float2 u = p.xy/4.0*2-1; return t.SampleLevel(s, float3(1, u.y, u.x), 0); }",
                srvC, sampPt, 4, 4, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            Rel(srvC); Rel(tC);

            // R32G32B32_FLOAT Vertex Buffer (must stay native!)
            float[] verts = { -1f, -1f, 0.5f,  -1f, 3f, 0.5f,  3f, -1f, 0.5f };
            GCHandle hv = GCHandle.Alloc(verts, GCHandleType.Pinned);
            var vbInit = new D3D11_SUBRESOURCE_DATA { pSysMem = hv.AddrOfPinnedObject() };
            GCHandle hvi = GCHandle.Alloc(vbInit, GCHandleType.Pinned);
            var vbDesc = new D3D11_BUFFER_DESC { ByteWidth = (uint)(verts.Length * 4), Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_VERTEX_BUFFER };
            IntPtr vb;
            hr = VT<CreateBufferDel>(dev, 3)(dev, ref vbDesc, hvi.AddrOfPinnedObject(), out vb);
            hvi.Free(); hv.Free();
            if (hr < 0) throw new Exception("RGB32F VB CreateBuffer failed 0x" + hr.ToString("X8"));

            IntPtr vbVsBlob = CompileShader("float4 main(float3 pos : POSITION) : SV_Position { return float4(pos.xy, 0, 1); }", "main", "vs_4_0");
            IntPtr vbPsBlob = CompileShader("float4 main(float4 p : SV_Position) : SV_Target { return float4(0.25, 0.5, 0.75, 1.0); }", "main", "ps_4_0");
            IntPtr vbVs, vbPs, il;
            VT<CreateVSDel>(dev, 12)(dev, VT<GetBufPtrDel>(vbVsBlob, 3)(vbVsBlob), VT<GetBufSizeDel>(vbVsBlob, 4)(vbVsBlob), IntPtr.Zero, out vbVs);
            VT<CreatePSDel>(dev, 15)(dev, VT<GetBufPtrDel>(vbPsBlob, 3)(vbPsBlob), VT<GetBufSizeDel>(vbPsBlob, 4)(vbPsBlob), IntPtr.Zero, out vbPs);
            IntPtr semPtr = Marshal.StringToHGlobalAnsi("POSITION");
            var elems = new D3D11_INPUT_ELEMENT_DESC[] { new D3D11_INPUT_ELEMENT_DESC { SemanticName = semPtr, Format = DXGI_FORMAT_R32G32B32_FLOAT } };
            hr = VT<CreateInputLayoutDel>(dev, 11)(dev, elems, 1, VT<GetBufPtrDel>(vbVsBlob, 3)(vbVsBlob), VT<GetBufSizeDel>(vbVsBlob, 4)(vbVsBlob), out il);
            Marshal.FreeHGlobal(semPtr); Rel(vbVsBlob); Rel(vbPsBlob);
            if (hr < 0) throw new Exception("RGB32F CreateInputLayout failed 0x" + hr.ToString("X8"));

            var rtD = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 1, Format = DXGI_FORMAT_R8G8B8A8_UNORM, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_RENDER_TARGET };
            var stD = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 1, Format = DXGI_FORMAT_R8G8B8A8_UNORM, SampleCount = 1, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr vbrt, vbst, vbrtv;
            VT<CreateTex2DDel>(dev, 5)(dev, ref rtD, IntPtr.Zero, out vbrt);
            VT<CreateTex2DDel>(dev, 5)(dev, ref stD, IntPtr.Zero, out vbst);
            VT<CreateRTVDel>(dev, 9)(dev, vbrt, IntPtr.Zero, out vbrtv);
            var vp = new D3D11_VIEWPORT { Width = 4, Height = 4, MaxDepth = 1f };
            VT<OMSetRTVDel>(ctx, 33)(ctx, 1, new IntPtr[] { vbrtv }, IntPtr.Zero);
            VT<RSSetVPDel>(ctx, 44)(ctx, 1, ref vp);
            VT<IASetILDel>(ctx, 17)(ctx, il);
            VT<IASetVBDel>(ctx, 18)(ctx, 0, 1, new IntPtr[] { vb }, new uint[] { 12 }, new uint[] { 0 });
            VT<IASetTopoDel>(ctx, 24)(ctx, 4);
            VT<VSSetShaderDel>(ctx, 11)(ctx, vbVs, IntPtr.Zero, 0);
            VT<PSSetShaderDel>(ctx, 9)(ctx, vbPs, IntPtr.Zero, 0);
            VT<DrawDel>(ctx, 13)(ctx, 3, 0);
            VT<OMSetRTVDel>(ctx, 33)(ctx, 1, new IntPtr[] { IntPtr.Zero }, IntPtr.Zero);
            VT<CopyResDel>(ctx, 47)(ctx, vbst, vbrt);
            results["RGB32F_vb_draw"] = StagingReadbackSub(ctx, vbst, 0, 4, 16, 1);
            Rel(vbrtv); Rel(vbst); Rel(vbrt); Rel(il); Rel(vbPs); Rel(vbVs); Rel(vb);
        }

        // ---- 3. RGB32_UINT, RGB32_SINT, RGB32_TYPELESS (2D + 3D + staging readback) ----
        uint[] intFmts = { DXGI_FORMAT_R32G32B32_UINT, DXGI_FORMAT_R32G32B32_SINT };
        foreach (uint fmt in intFmts) {
            string fname = fmt == 7 ? "RGB32U" : "RGB32S";
            byte[] u0 = MakeRgb32UintBytes(4, 4, 2, fmt == 7 ? 123u : 0x80000123u);
            GCHandle hu = GCHandle.Alloc(u0, GCHandleType.Pinned);
            var inU = new D3D11_SUBRESOURCE_DATA { pSysMem = hu.AddrOfPinnedObject(), SysMemPitch = 4*12, SysMemSlicePitch = 4*4*12 };
            GCHandle hInU = GCHandle.Alloc(inU, GCHandleType.Pinned);
            var d3 = new D3D11_TEXTURE3D_DESC { Width = 4, Height = 4, Depth = 2, MipLevels = 1, Format = fmt, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            var d3s = new D3D11_TEXTURE3D_DESC { Width = 4, Height = 4, Depth = 2, MipLevels = 1, Format = fmt, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr t3, t3s, srv3;
            hr = VT<CreateTex3DDel>(dev, 6)(dev, ref d3, hInU.AddrOfPinnedObject(), out t3);
            hInU.Free(); hu.Free();
            if (hr < 0) throw new Exception(fname + " 3D failed 0x" + hr.ToString("X8"));
            VT<CreateSRVDel>(dev, 7)(dev, t3, IntPtr.Zero, out srv3);
            string hlsl = fmt == 7
                ? "Texture3D<uint4> t:register(t0); uint4 main(float4 p:SV_Position):SV_Target { return t.Load(int4((int)p.x,(int)p.y,1,0)); }"
                : "Texture3D<int4> t:register(t0); int4 main(float4 p:SV_Position):SV_Target { return t.Load(int4((int)p.x,(int)p.y,1,0)); }";
            results[fname + "_3d_load"] = RenderAndReadback(dev, ctx, vs, hlsl, srv3, IntPtr.Zero, 4, 4,
                fmt == 7 ? DXGI_FORMAT_R32G32B32A32_UINT : DXGI_FORMAT_R32G32B32A32_SINT, 16);
            VT<CreateTex3DDel>(dev, 6)(dev, ref d3s, IntPtr.Zero, out t3s);
            VT<CopyResDel>(ctx, 47)(ctx, t3s, t3);
            results[fname + "_3d_rb"] = StagingReadbackSub(ctx, t3s, 0, 4, 4*12, 2);
            Rel(srv3); Rel(t3s); Rel(t3);
        }

        // RGB32_TYPELESS viewed as FLOAT (check .xyzw) and as UINT (check .xyz)
        {
            byte[] tf = MakeRgb32FloatBytes(4, 4, 1, 0.27f);
            GCHandle htf = GCHandle.Alloc(tf, GCHandleType.Pinned);
            var inT = new D3D11_SUBRESOURCE_DATA { pSysMem = htf.AddrOfPinnedObject(), SysMemPitch = 4*12 };
            GCHandle hInT = GCHandle.Alloc(inT, GCHandleType.Pinned);
            var dT = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 1, Format = DXGI_FORMAT_R32G32B32_TYPELESS, SampleCount = 1, Usage = D3D11_USAGE_DEFAULT, BindFlags = D3D11_BIND_SHADER_RESOURCE };
            var dTs = new D3D11_TEXTURE2D_DESC { Width = 4, Height = 4, MipLevels = 1, ArraySize = 1, Format = DXGI_FORMAT_R32G32B32_TYPELESS, SampleCount = 1, Usage = D3D11_USAGE_STAGING, CPUAccessFlags = D3D11_CPU_ACCESS_READ };
            IntPtr tT, tTs, srvTf, srvTu;
            hr = VT<CreateTex2DDel>(dev, 5)(dev, ref dT, hInT.AddrOfPinnedObject(), out tT);
            hInT.Free(); htf.Free();
            if (hr < 0) throw new Exception("RGB32_TYPELESS 2D failed 0x" + hr.ToString("X8"));

            var sdF = new D3D11_SRV_DESC { Format = DXGI_FORMAT_R32G32B32_FLOAT, ViewDimension = 4, P0 = 0, P1 = 1 };
            var sdU = new D3D11_SRV_DESC { Format = DXGI_FORMAT_R32G32B32_UINT, ViewDimension = 4, P0 = 0, P1 = 1 };
            GCHandle hsdF = GCHandle.Alloc(sdF, GCHandleType.Pinned), hsdU = GCHandle.Alloc(sdU, GCHandleType.Pinned);
            hr = VT<CreateSRVDel>(dev, 7)(dev, tT, hsdF.AddrOfPinnedObject(), out srvTf);
            int hr2 = VT<CreateSRVDel>(dev, 7)(dev, tT, hsdU.AddrOfPinnedObject(), out srvTu);
            hsdF.Free(); hsdU.Free();
            if (hr < 0 || hr2 < 0) throw new Exception("RGB32_TYPELESS SRV failed");

            results["RGB32T_as_float"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<float4> t:register(t0); float4 main(float4 p:SV_Position):SV_Target { return t.Load(int3((int)p.x,(int)p.y,0)); }",
                srvTf, IntPtr.Zero, 4, 4, DXGI_FORMAT_R32G32B32A32_FLOAT, 16);
            results["RGB32T_as_uint_xyz"] = RenderAndReadback(dev, ctx, vs,
                "Texture2D<uint4> t:register(t0); uint4 main(float4 p:SV_Position):SV_Target { uint4 v = t.Load(int3((int)p.x,(int)p.y,0)); return uint4(v.xyz, 0); }",
                srvTu, IntPtr.Zero, 4, 4, DXGI_FORMAT_R32G32B32A32_UINT, 16);
            VT<CreateTex2DDel>(dev, 5)(dev, ref dTs, IntPtr.Zero, out tTs);
            VT<CopyResDel>(ctx, 47)(ctx, tTs, tT);
            results["RGB32T_rb"] = StagingReadbackSub(ctx, tTs, 0, 4, 4*12, 1);
            Rel(srvTf); Rel(srvTu); Rel(tTs); Rel(tT);
        }

        Rel(sampPt); Rel(sampLin); Rel(vs);
        return results;
    }

    static bool BytesEqual(string name, byte[] a, byte[] b, out string diffMsg) {
        diffMsg = "";
        if (a.Length != b.Length) { diffMsg = "len " + a.Length + " != " + b.Length; return false; }
        bool isFloatLinear = name.EndsWith("_lin_samp");
        bool isFloat = name.StartsWith("RGB32F_") || name.StartsWith("RGB32T_as_float");
        if (isFloatLinear && isFloat) {
            for (int i = 0; i < a.Length; i += 4) {
                float fa = BitConverter.ToSingle(a, i), fb = BitConverter.ToSingle(b, i);
                if (Math.Abs(fa - fb) > 1e-4f) { diffMsg = string.Format("float@{0}: warp={1} vm={2}", i/4, fa, fb); return false; }
            }
            return true;
        }
        if (isFloatLinear) {
            // Allow +-1 LSB for linear interpolation rounding between WARP and RADV
            for (int i = 0; i < a.Length; i++) {
                if (Math.Abs((int)a[i] - (int)b[i]) > 1) { diffMsg = string.Format("byte@{0}: warp=0x{1:X2} vm=0x{2:X2}", i, a[i], b[i]); return false; }
            }
            return true;
        }
        // For odd-width 4:2:2 mips (3x2, 1x1), the final 4-byte block's odd-pixel green byte
        // (byte 3 for R8G8_B8G8, byte 2 for G8R8_G8B8) lies past the mip width and is unaddressable.
        int skipRowStride = 0, skipRowByte = -1;
        if (name == "R8G8_B8G8_6x4_rb_m1") { skipRowStride = 8; skipRowByte = 7; }
        else if (name == "R8G8_B8G8_6x4_rb_m2") { skipRowStride = 4; skipRowByte = 3; }
        else if (name == "G8R8_G8B8_6x4_rb_m1") { skipRowStride = 8; skipRowByte = 6; }
        else if (name == "G8R8_G8B8_6x4_rb_m2") { skipRowStride = 4; skipRowByte = 2; }
        for (int i = 0; i < a.Length; i++) {
            if (skipRowStride > 0 && (i % skipRowStride) == skipRowByte) continue;
            if (a[i] != b[i]) { diffMsg = string.Format("byte@{0}: warp=0x{1:X2} vm=0x{2:X2}", i, a[i], b[i]); return false; }
        }
        return true;
    }

    static uint ParseUint(string raw) {
        if (raw.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return uint.Parse(raw.Substring(2), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
        return uint.Parse(raw, CultureInfo.InvariantCulture);
    }

    static int Main(string[] args) {
        try { return RunMain(args); }
        catch (Exception ex) { Console.WriteLine("EXCEPTION: " + ex); return 99; }
    }
    static int RunMain(string[] args) {
        bool warpOnly = false;
        bool verbose = true;
        uint? vendor = 0x15ad;
        for (int i = 0; i < args.Length; i++) {
            string arg = args[i];
            if (arg == "--help" || arg == "-h") {
                Console.WriteLine("Usage: d3d11-format-test.exe [--vendor 0x15ad|any] [--warp-only] [--quiet]");
                return 0;
            } else if (arg == "--warp-only") {
                warpOnly = true;
            } else if (arg == "--quiet") {
                verbose = false;
            } else if (arg == "--vendor" && i + 1 < args.Length) {
                string val = args[++i];
                vendor = string.Equals(val, "any", StringComparison.OrdinalIgnoreCase) ? (uint?)null : ParseUint(val);
            } else {
                Console.Error.WriteLine("Unknown or incomplete argument: " + arg);
                return 2;
            }
        }

        IntPtr wDev, wCtx; uint wFl;
        int hr = D3D11CreateDevice(IntPtr.Zero, 5 /* WARP */, IntPtr.Zero, 0, new uint[] { 0xB000 }, 1, 7, out wDev, out wFl, out wCtx);
        if (hr < 0) { Console.WriteLine("WARP create failed 0x" + hr.ToString("X8")); return 2; }
        var warpRes = RunSuite(wDev, wCtx, "WARP", verbose);
        Rel(wCtx); Rel(wDev);
        if (warpOnly) {
            Console.WriteLine("WARP-only completed: " + warpRes.Count + " cases.");
            return 0;
        }

        Guid g = new Guid("770aae78-f26f-4dba-a829-253c83d1b387");
        IntPtr fac; CreateDXGIFactory1(ref g, out fac);
        var enumA = VT<EnumAdapters1Del>(fac, 12);
        IntPtr chosen = IntPtr.Zero;
        DXGI_ADAPTER_DESC1 chosenDesc = new DXGI_ADAPTER_DESC1();
        for (uint i = 0; ; i++) {
            IntPtr a;
            if (enumA(fac, i, out a) < 0) break;
            DXGI_ADAPTER_DESC1 d; VT<GetDesc1Del>(a, 10)(a, out d);
            bool isSoftware = (d.Flags & 2u) != 0;
            if (!isSoftware && (!vendor.HasValue || d.VendorId == vendor.Value)) {
                chosen = a; chosenDesc = d; break;
            }
            Rel(a);
        }
        if (chosen == IntPtr.Zero) {
            Rel(fac);
            Console.WriteLine("Eligible hardware adapter not found");
            return 3;
        }

        IntPtr vDev, vCtx; uint vFl;
        hr = D3D11CreateDevice(chosen, 0, IntPtr.Zero, 0, new uint[] { 0xB000 }, 1, 7, out vDev, out vFl, out vCtx);
        if (hr < 0) {
            Rel(chosen); Rel(fac);
            Console.WriteLine("Adapter D3D11CreateDevice FL 11_0 failed 0x" + hr.ToString("X8"));
            return 4;
        }
        var vmRes = RunSuite(vDev, vCtx, chosenDesc.Description.Trim(), verbose);
        Rel(vCtx); Rel(vDev); Rel(chosen); Rel(fac);

        int fails = 0;
        foreach (var kv in warpRes) {
            string diff;
            if (!BytesEqual(kv.Key, kv.Value, vmRes[kv.Key], out diff)) {
                Console.WriteLine("FAIL " + kv.Key + ": " + diff);
                fails++;
            } else {
                Console.WriteLine("PASS " + kv.Key + " (" + kv.Value.Length + " bytes)");
            }
        }
        Console.WriteLine(string.Format("SUMMARY: {0}/{1} passed, {2} failed", warpRes.Count - fails, warpRes.Count, fails));
        return fails == 0 ? 0 : 1;
    }
}
