using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
using Ptr = System.IntPtr;
using Json = System.Collections.Generic.Dictionary<string, object>;

// D3D11.cs delegates HRESULT handling to the entry point's Probe.Check.
// This build provides the same hook without linking the offscreen executable's source.
internal static class Probe
{
    internal static void Check(int hr, string operation, string detail = null)
    {
        if (hr < 0)
            throw new PresentFailure(4, "runtime_error", operation, detail ?? operation + " failed.", hr);
    }
}

internal sealed unsafe class PresentGraphics : IDisposable
{
    internal const int Occluded = 0x087A0001;
    internal const int StatisticsDisjoint = unchecked((int)0x887A000B);
    internal const int StatisticsUnsupported = unchecked((int)0x887A0004);
    internal const int StatisticsNotAvailable = unchecked((int)0x887A0022);
    internal const int NotImplemented = unchecked((int)0x80004001);

    private static readonly Guid Factory2 = new Guid("50c83a1c-e072-4c48-87b0-3630fa36a6d0");
    private static readonly Guid SwapChain2 = new Guid("a8be2ac4-199f-4946-b331-79599fb98de7");
    private static readonly Guid Texture2D = new Guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c");

    [StructLayout(LayoutKind.Sequential)]
    private struct SwapChainDescription
    {
        internal uint Width, Height, Format, Stereo, SampleCount, SampleQuality;
        internal uint BufferUsage, BufferCount, Scaling, SwapEffect, AlphaMode, Flags;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct FrameStatistics
    {
        internal uint PresentCount, PresentRefreshCount, SyncRefreshCount;
        internal long SyncQpcTime, SyncGpuTime;
    }

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int QueryInterface(Ptr self, ref Guid iid, out Ptr result);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int MakeWindowAssociation(Ptr self, Ptr window, uint flags);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateSwapChainForHwnd(Ptr self, Ptr device, Ptr window,
        ref SwapChainDescription desc, Ptr fullscreenDesc, Ptr restrictToOutput, out Ptr swapChain);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetBuffer(Ptr self, uint index, ref Guid iid, out Ptr buffer);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int SetMaximumFrameLatency(Ptr self, uint maxLatency);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate Ptr GetFrameLatencyWaitableObject(Ptr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int PresentFrame(Ptr self, uint syncInterval, uint flags);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetLastPresentCount(Ptr self, out uint count);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetFrameStatistics(Ptr self, out FrameStatistics statistics);

    [DllImport("kernel32.dll", ExactSpelling = true, SetLastError = true)]
    private static extern uint WaitForSingleObject(SafeWaitHandle handle, uint milliseconds);

    private readonly D3D11.ComScope scope = new D3D11.ComScope();
    private readonly SafeWaitHandle latency;
    private readonly Ptr chain, constants, target;
    private readonly D3D11.Context commands;
    private readonly PresentFrame present;
    private readonly GetLastPresentCount lastPresentCount;
    private readonly GetFrameStatistics statistics;

    internal PresentGraphics(Ptr window, int width, int height, uint? vendor, Json report)
    {
        try
        {
            Ptr factory = D3D11.Factory(scope);
            Ptr device, context;
            SelectAdapter(factory, vendor, report, out device, out context);
            commands = new D3D11.Context(context);

            Ptr factory2 = Query(factory, Factory2);
            var desc = new SwapChainDescription
            {
                Width = (uint)width, Height = (uint)height, Format = 28, // R8G8B8A8_UNORM
                SampleCount = 1, BufferUsage = D3D11.BindRenderTarget, BufferCount = 2,
                Scaling = 1, SwapEffect = 3, Flags = 0x40 // NONE, FLIP_SEQUENTIAL, FRAME_LATENCY_WAITABLE_OBJECT
            };
            Ptr swapChain;
            Probe.Check(D3D11.Bind<CreateSwapChainForHwnd>(factory2, 15)(factory2, device, window,
                ref desc, Ptr.Zero, Ptr.Zero, out swapChain), "IDXGIFactory2.CreateSwapChainForHwnd");
            scope.Own(swapChain);
            chain = Query(swapChain, SwapChain2);
            Probe.Check(D3D11.Bind<MakeWindowAssociation>(factory, 8)(factory, window, 2),
                "IDXGIFactory.MakeWindowAssociation (NO_ALT_ENTER)");
            Probe.Check(D3D11.Bind<SetMaximumFrameLatency>(chain, 31)(chain, 1),
                "IDXGISwapChain2.SetMaximumFrameLatency");
            latency = new SafeWaitHandle(D3D11.Bind<GetFrameLatencyWaitableObject>(chain, 33)(chain), true);
            if (latency.IsInvalid)
                throw new PresentFailure(4, "runtime_error", "IDXGISwapChain2.GetFrameLatencyWaitableObject",
                    "The swap chain did not return a frame-latency handle.");

            present = D3D11.Bind<PresentFrame>(chain, 8);
            lastPresentCount = D3D11.Bind<GetLastPresentCount>(chain, 17);
            statistics = D3D11.Bind<GetFrameStatistics>(chain, 16);

            byte[] shader;
            using (Stream source = Assembly.GetExecutingAssembly().GetManifestResourceStream("Present.hlsl"))
            using (var buffer = new MemoryStream())
            {
                if (source == null)
                    throw new PresentFailure(4, "runtime_error", "shader_resource", "Present.hlsl is missing.");
                source.CopyTo(buffer);
                shader = buffer.ToArray();
            }
            commands.SetVertexShader(context, D3D11.Shader(device, scope, shader, true), Ptr.Zero, 0);
            commands.SetPixelShader(context, D3D11.Shader(device, scope, shader, false), Ptr.Zero, 0);
            commands.SetTopology(context, D3D11.TopologyTriangleList);
            var viewport = new D3D11.Viewport { Width = width, Height = height, MaxDepth = 1 };
            commands.SetViewports(context, 1, ref viewport);
            constants = D3D11.ConstantBuffer(device, scope, 16);
            Ptr shaderConstants = constants;
            commands.SetPixelConstants(context, 0, 1, &shaderConstants);

            Ptr backBuffer;
            Guid iid = Texture2D;
            Probe.Check(D3D11.Bind<GetBuffer>(chain, 9)(chain, 0, ref iid, out backBuffer),
                "IDXGISwapChain.GetBuffer");
            target = D3D11.View(device, scope, scope.Own(backBuffer), true);
        }
        catch
        {
            Dispose();
            throw;
        }
    }

    private Ptr Query(Ptr instance, Guid iid)
    {
        Ptr result;
        Probe.Check(D3D11.Bind<QueryInterface>(instance, 0)(instance, ref iid, out result), "QueryInterface " + iid);
        return scope.Own(result);
    }

    private void SelectAdapter(Ptr factory, uint? vendor, Json report, out Ptr device, out Ptr context)
    {
        var candidates = new List<Json>();
        report["adapter_candidates"] = candidates;
        var enumerate = D3D11.Bind<D3D11.EnumAdapters1>(factory, 12);
        for (uint index = 0; ; ++index)
        {
            using (var attempt = new D3D11.ComScope())
            {
                Ptr adapter;
                int hr = enumerate(factory, index, out adapter);
                if (hr == D3D11.NotFound)
                    break;
                Probe.Check(hr, "IDXGIFactory1.EnumAdapters1");
                attempt.Own(adapter);
                D3D11.AdapterDescription desc = D3D11.Describe(adapter);
                var candidate = new Json
                {
                    { "name", desc.Description }, { "vendor_id", PresentBenchmark.Hex(desc.VendorId, 4) },
                    { "device_id", PresentBenchmark.Hex(desc.DeviceId, 4) }, { "luid", desc.Luid },
                    { "software", desc.Software }, { "remote", (desc.Flags & 1) != 0 }
                };
                candidates.Add(candidate);
                if (desc.Software || (vendor.HasValue && desc.VendorId != vendor.Value))
                    continue;

                uint level;
                hr = D3D11.TryCreateDevice(adapter, out device, out level, out context);
                attempt.Own(device);
                attempt.Own(context);
                if (hr < 0)
                {
                    candidate["create_device_hresult"] = PresentBenchmark.Hex(unchecked((uint)hr), 8);
                    continue;
                }

                D3D11.AdapterDescription actual = D3D11.DescribeActualAdapter(device);
                if (actual.Software || actual.VendorId != desc.VendorId || actual.Luid != desc.Luid)
                    throw new PresentFailure(3, "no_hardware_adapter", "adapter_identity",
                        "The D3D11 device did not report the selected hardware adapter.");
                attempt.Transfer(device, scope);
                attempt.Transfer(context, scope);
                candidate["feature_level"] = level == 0xB100 ? "11_1" : "11_0";
                report["adapter"] = candidate;
                return;
            }
        }
        throw new PresentFailure(3, "no_hardware_adapter", "adapter_selection",
            "No matching hardware adapter could create a D3D11 feature level 11 device.");
    }

    internal bool WaitForFrame()
    {
        uint result = WaitForSingleObject(latency, 10);
        if (result == 0)
            return true;
        if (result == 258) // WAIT_TIMEOUT
            return false;
        throw new PresentFailure(4, "runtime_error", "WaitForSingleObject",
            "The frame-latency wait failed with Win32 error " + Marshal.GetLastWin32Error() + ".");
    }

    internal void Draw(float seconds, float aspectRatio)
    {
        float* data = stackalloc float[4];
        data[0] = seconds;
        data[1] = aspectRatio;
        data[2] = data[3] = 0;
        commands.UpdateSubresource(commands.Ptr, constants, 0, Ptr.Zero, data, 0, 0);
        // A successful flip unbinds the back buffer from the output merger.
        Ptr backBufferTarget = target;
        commands.SetRenderTargets(commands.Ptr, 1, &backBufferTarget, Ptr.Zero);
        commands.Draw(commands.Ptr, 3, 0);
    }

    internal int Present()
    {
        return present(chain, 1, 8); // One vblank minimum, DXGI_PRESENT_DO_NOT_WAIT
    }

    internal uint LastPresentId()
    {
        uint id;
        Probe.Check(lastPresentCount(chain, out id), "IDXGISwapChain.GetLastPresentCount");
        return id;
    }

    internal int ReadStatistics(out FrameStatistics result)
    {
        return statistics(chain, out result);
    }

    public void Dispose()
    {
        if (latency != null)
            latency.Dispose();
        scope.Dispose();
    }
}
