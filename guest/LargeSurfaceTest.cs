using System;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;

class D3D11LargeSurfaceTest {
    const uint DXGI_ADAPTER_FLAG_SOFTWARE = 2;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DXGI_ADAPTER_DESC1 {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Description;
        public uint VendorId, DeviceId, SubSysId, Revision;
        public UIntPtr DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
        public uint LuidLow; public int LuidHigh;
        public uint Flags;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_TEXTURE2D_DESC {
        public uint Width, Height, MipLevels, ArraySize, Format;
        public uint SampleCount, SampleQuality;
        public uint Usage, BindFlags, CPUAccessFlags, MiscFlags;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct D3D11_MAPPED_SUBRESOURCE {
        public IntPtr pData;
        public uint RowPitch, DepthPitch;
    }

    [DllImport("dxgi.dll")] static extern int CreateDXGIFactory1(ref Guid riid, out IntPtr ppFactory);
    [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(
        IntPtr pAdapter, uint DriverType, IntPtr Software, uint Flags,
        uint[] pFeatureLevels, uint FeatureLevels, uint SDKVersion,
        out IntPtr ppDevice, out uint pFeatureLevel, out IntPtr ppImmediateContext);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int EnumAdapters1Del(IntPtr self, uint i, out IntPtr a);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int GetDesc1Del(IntPtr self, out DXGI_ADAPTER_DESC1 d);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateTex2DDel(IntPtr dev, ref D3D11_TEXTURE2D_DESC desc, IntPtr init, out IntPtr tex);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int CreateRTVDel(IntPtr dev, IntPtr res, IntPtr desc, out IntPtr rtv);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void ClearRTVDel(IntPtr ctx, IntPtr rtv, float[] rgba);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void CopyResDel(IntPtr ctx, IntPtr dst, IntPtr src);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int MapDel(IntPtr ctx, IntPtr res, uint sub, uint mapType, uint mapFlags, out D3D11_MAPPED_SUBRESOURCE mapped);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UnmapDel(IntPtr ctx, IntPtr res, uint sub);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void ReleaseDel(IntPtr self);

    static T VT<T>(IntPtr obj, int slot) where T : class {
        IntPtr vt = Marshal.ReadIntPtr(obj);
        IntPtr fn = Marshal.ReadIntPtr(vt, slot * IntPtr.Size);
        return Marshal.GetDelegateForFunctionPointer(fn, typeof(T)) as T;
    }

    static void Rel(IntPtr p) { if (p != IntPtr.Zero) VT<ReleaseDel>(p, 2)(p); }

    static uint ParseUint(string raw) {
        if (raw.StartsWith("0x", StringComparison.OrdinalIgnoreCase))
            return uint.Parse(raw.Substring(2), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
        return uint.Parse(raw, CultureInfo.InvariantCulture);
    }

    static string EscapeJson(string s) {
        if (s == null) return "";
        return s.Replace("\\", "\\\\").Replace("\"", "\\\"");
    }

    static int Main(string[] args) {
        uint width = 5120;
        uint height = 2120;
        int iters = 20;
        uint? vendor = null;

        for (int i = 0; i < args.Length; i++) {
            string arg = args[i];
            if (arg == "--help" || arg == "-h") {
                Console.WriteLine("Usage: d3d11-large-surface.exe [--vendor 0x15ad] [--width 5120] [--height 2120] [--iterations 20]");
                return 0;
            } else if (arg == "--vendor" && i + 1 < args.Length) {
                vendor = ParseUint(args[++i]);
            } else if (arg == "--width" && i + 1 < args.Length) {
                width = ParseUint(args[++i]);
            } else if (arg == "--height" && i + 1 < args.Length) {
                height = ParseUint(args[++i]);
            } else if ((arg == "--iterations" || arg == "--iters") && i + 1 < args.Length) {
                iters = int.Parse(args[++i], CultureInfo.InvariantCulture);
            } else {
                Console.Error.WriteLine("Unknown or incomplete argument: " + arg);
                return 2;
            }
        }

        if (width == 0 || height == 0 || iters < 1) {
            Console.Error.WriteLine("width, height and iterations must be positive.");
            return 2;
        }

        Guid g = new Guid("770aae78-f26f-4dba-a829-253c83d1b387");
        IntPtr fac;
        if (CreateDXGIFactory1(ref g, out fac) < 0) return 10;
        var enumA = VT<EnumAdapters1Del>(fac, 12);
        IntPtr chosen = IntPtr.Zero;
        DXGI_ADAPTER_DESC1 chosenDesc = new DXGI_ADAPTER_DESC1();
        for (uint i = 0; ; i++) {
            IntPtr a;
            if (enumA(fac, i, out a) < 0) break;
            DXGI_ADAPTER_DESC1 d;
            VT<GetDesc1Del>(a, 10)(a, out d);
            bool isSoftware = (d.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) != 0;
            if (!isSoftware && (!vendor.HasValue || d.VendorId == vendor.Value)) {
                chosen = a;
                chosenDesc = d;
                break;
            }
            Rel(a);
        }
        if (chosen == IntPtr.Zero) {
            Rel(fac);
            Console.WriteLine("{\"status\":\"no_eligible_adapter\"}");
            return 3;
        }

        IntPtr dev, ctx; uint fl;
        int hr = D3D11CreateDevice(chosen, 0, IntPtr.Zero, 0, new uint[] { 0xB000 }, 1, 7, out dev, out fl, out ctx);
        if (hr < 0) {
            Rel(chosen); Rel(fac);
            Console.WriteLine("{\"status\":\"create_failed\",\"hr\":\"0x" + hr.ToString("X8") + "\"}");
            return 4;
        }

        var rtDesc = new D3D11_TEXTURE2D_DESC {
            Width = width, Height = height, MipLevels = 1, ArraySize = 1, Format = 87,
            SampleCount = 1, SampleQuality = 0, Usage = 0, BindFlags = 0x20 | 0x08, CPUAccessFlags = 0, MiscFlags = 0
        };
        var stgDesc = new D3D11_TEXTURE2D_DESC {
            Width = width, Height = height, MipLevels = 1, ArraySize = 1, Format = 87,
            SampleCount = 1, SampleQuality = 0, Usage = 3, BindFlags = 0, CPUAccessFlags = 0x20000, MiscFlags = 0
        };
        IntPtr rt, stg, rtv;
        hr = VT<CreateTex2DDel>(dev, 5)(dev, ref rtDesc, IntPtr.Zero, out rt);
        if (hr < 0) { Console.WriteLine("{\"status\":\"rt_alloc_failed\",\"hr\":\"0x" + hr.ToString("X8") + "\"}"); return 5; }
        hr = VT<CreateTex2DDel>(dev, 5)(dev, ref stgDesc, IntPtr.Zero, out stg);
        if (hr < 0) { Console.WriteLine("{\"status\":\"stg_alloc_failed\",\"hr\":\"0x" + hr.ToString("X8") + "\"}"); return 6; }
        hr = VT<CreateRTVDel>(dev, 9)(dev, rt, IntPtr.Zero, out rtv);
        if (hr < 0) { Console.WriteLine("{\"status\":\"rtv_failed\",\"hr\":\"0x" + hr.ToString("X8") + "\"}"); return 7; }

        var clearRTV = VT<ClearRTVDel>(ctx, 50);
        var copyRes = VT<CopyResDel>(ctx, 47);
        var map = VT<MapDel>(ctx, 14);
        var unmap = VT<UnmapDel>(ctx, 15);

        int mismatches = 0;
        var sw = Stopwatch.StartNew();
        for (int k = 0; k < iters; k++) {
            float r = ((k * 37) % 256) / 255.0f;
            float gr = ((k * 73 + 50) % 256) / 255.0f;
            float b = ((k * 19 + 100) % 256) / 255.0f;
            clearRTV(ctx, rtv, new float[] { r, gr, b, 1.0f });
            copyRes(ctx, stg, rt);
            D3D11_MAPPED_SUBRESOURCE m;
            hr = map(ctx, stg, 0, 1, 0, out m);
            if (hr < 0) { Console.WriteLine("{\"status\":\"map_failed\",\"hr\":\"0x" + hr.ToString("X8") + "\"}"); return 8; }
            byte eb = (byte)Math.Round(b * 255.0f);
            byte eg = (byte)Math.Round(gr * 255.0f);
            byte er = (byte)Math.Round(r * 255.0f);
            // Sample corners plus columns 4095 & 4096 (past the FL 9_3 4096px texture ceiling).
            uint[,] pts = new uint[,] { {0, 0}, {width - 1, 0}, {0, height - 1}, {width - 1, height - 1}, {4096, height / 2}, {4095, height / 2} };
            for (int p = 0; p < pts.GetLength(0); p++) {
                uint px = pts[p, 0], py = pts[p, 1];
                if (px >= width || py >= height) continue;
                IntPtr ptr = IntPtr.Add(m.pData, (int)(py * m.RowPitch + px * 4));
                byte ab = Marshal.ReadByte(ptr, 0);
                byte ag = Marshal.ReadByte(ptr, 1);
                byte ar = Marshal.ReadByte(ptr, 2);
                if (Math.Abs(ab - eb) > 1 || Math.Abs(ag - eg) > 1 || Math.Abs(ar - er) > 1) mismatches++;
            }
            unmap(ctx, stg, 0);
        }
        sw.Stop();
        Rel(rtv); Rel(stg); Rel(rt); Rel(ctx); Rel(dev); Rel(chosen); Rel(fac);

        double avgMs = sw.Elapsed.TotalMilliseconds / iters;
        Console.WriteLine(string.Format(
            CultureInfo.InvariantCulture,
            "{{\"status\":\"{0}\",\"adapter\":\"{1}\",\"vendor_id\":\"0x{2:X4}\",\"feature_level\":\"0x{3:X}\",\"width\":{4},\"height\":{5},\"iterations\":{6},\"mismatches\":{7},\"avg_readback_ms\":{8:F2}}}",
            mismatches == 0 ? "pass" : "fail", EscapeJson(chosenDesc.Description), chosenDesc.VendorId, fl, width, height, iters, mismatches, avgMs));
        return mismatches == 0 ? 0 : 9;
    }
}
