using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using Ptr = System.IntPtr;

// The vtable slots and native layouts below are from dxgi.h, d3d11.h and d3dcommon.h.
// Calls use the original COM interface pointers and the Windows x64 ABI.
internal static unsafe class D3D11
{
    internal const int NotFound = unchecked((int)0x887A0002);
    internal const int StillDrawing = unchecked((int)0x887A000A);
    internal const uint FormatR32UInt = 42;
    internal const uint RequiredFormatSupport = 0x20 | 0x100 | 0x4000; // Texture2D, shader load, render target
    internal const uint BindConstantBuffer = 0x4;
    internal const uint BindShaderResource = 0x8;
    internal const uint BindRenderTarget = 0x20;
    internal const uint CpuAccessRead = 0x20000;
    internal const uint UsageStaging = 3;
    internal const uint QueryEvent = 0;
    internal const uint QueryTimestamp = 2;
    internal const uint QueryTimestampDisjoint = 3;
    internal const uint GetDataDoNotFlush = 1;
    internal const uint MapRead = 1;
    internal const uint MapDoNotWait = 0x100000;
    internal const uint TopologyTriangleList = 4;

    private static readonly Guid Factory1 = new Guid("770aae78-f26f-4dba-a829-253c83d1b387");
    private static readonly Guid Adapter1 = new Guid("29038f61-3839-4626-91fd-086879011a05");
    private static readonly Guid DxgiDevice = new Guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c");

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    internal struct AdapterDescription
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        internal string Description;
        internal uint VendorId, DeviceId, SubsystemId, Revision;
        internal UIntPtr DedicatedVideoMemory, DedicatedSystemMemory, SharedSystemMemory;
        internal uint LuidLow;
        internal int LuidHigh;
        internal uint Flags;

        internal bool Software
        {
            get { return (Flags & 2) != 0 || (VendorId == 0x1414 && DeviceId == 0x008C); }
        }

        internal string Luid
        {
            get { return unchecked((uint)LuidHigh).ToString("X8") + ":" + LuidLow.ToString("X8"); }
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct TextureDescription
    {
        internal uint Width, Height, MipLevels, ArraySize, Format, SampleCount, SampleQuality;
        internal uint Usage, BindFlags, CpuAccessFlags, MiscFlags;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct BufferDescription
    {
        internal uint ByteWidth, Usage, BindFlags, CpuAccessFlags, MiscFlags, StructureByteStride;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct QueryDescription
    {
        internal uint Query, MiscFlags;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct TimestampDisjoint
    {
        internal ulong Frequency;
        internal int Disjoint;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct MappedResource
    {
        internal Ptr Data;
        internal uint RowPitch, DepthPitch;
    }

    [StructLayout(LayoutKind.Sequential)]
    internal struct Viewport
    {
        internal float TopLeftX, TopLeftY, Width, Height, MinDepth, MaxDepth;
    }

    [DllImport("dxgi.dll", ExactSpelling = true)]
    private static extern int CreateDXGIFactory1(ref Guid iid, out Ptr factory);

    [DllImport("d3d11.dll", ExactSpelling = true)]
    private static extern int D3D11CreateDevice(Ptr adapter, uint driverType, Ptr software,
        uint flags, uint* levels, uint levelCount, uint sdkVersion,
        out Ptr device, out uint chosenLevel, out Ptr context);

    [DllImport("d3dcompiler_47.dll", ExactSpelling = true, CharSet = CharSet.Ansi)]
    private static extern int D3DCompile(byte* source, UIntPtr size, string sourceName, Ptr defines,
        Ptr include, string entryPoint, string profile, uint flags, uint effectFlags,
        out Ptr bytecode, out Ptr diagnostics);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int QueryInterface(Ptr self, ref Guid iid, out Ptr result);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate uint Release(Ptr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate int EnumAdapters1(Ptr self, uint index, out Ptr adapter);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetDesc1(Ptr self, out AdapterDescription desc);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int GetAdapter(Ptr self, out Ptr adapter);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate Ptr GetBufferPointer(Ptr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate UIntPtr GetBufferSize(Ptr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateShader(Ptr self, Ptr bytecode, UIntPtr size, Ptr linkage, out Ptr shader);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateTexture2D(Ptr self, ref TextureDescription desc, Ptr data, out Ptr texture);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateBuffer(Ptr self, ref BufferDescription desc, Ptr data, out Ptr buffer);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateView(Ptr self, Ptr resource, Ptr desc, out Ptr view);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateQuery(Ptr self, ref QueryDescription desc, out Ptr query);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate int CheckFormatSupport(Ptr self, uint format, out uint support);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate int GetDeviceRemovedReason(Ptr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void SetSlots(Ptr self, uint start, uint count, Ptr* objects);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void SetShader(Ptr self, Ptr shader, Ptr classInstances, uint classCount);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void Draw(Ptr self, uint vertexCount, uint startVertex);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate int Map(Ptr self, Ptr resource, uint subresource, uint type, uint flags,
        out MappedResource mapped);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void Unmap(Ptr self, Ptr resource, uint subresource);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void SetTopology(Ptr self, uint topology);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void QueryMarker(Ptr self, Ptr query);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate int GetData(Ptr self, Ptr query, void* data, uint size, uint flags);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void SetRenderTargets(Ptr self, uint count, Ptr* targets, Ptr depthStencil);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void SetViewports(Ptr self, uint count, ref Viewport viewport);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void CopyResource(Ptr self, Ptr destination, Ptr source);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void UpdateSubresource(Ptr self, Ptr destination, uint subresource, Ptr box,
        void* data, uint rowPitch, uint depthPitch);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void ClearRenderTarget(Ptr self, Ptr target, float* color);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    internal delegate void Flush(Ptr self);

    internal sealed class Context
    {
        internal readonly Ptr Ptr;
        internal readonly SetSlots SetPixelResources, SetPixelConstants;
        internal readonly SetShader SetPixelShader, SetVertexShader;
        internal readonly Draw Draw;
        internal readonly Map Map;
        internal readonly Unmap Unmap;
        internal readonly SetTopology SetTopology;
        internal readonly QueryMarker Begin, End;
        internal readonly GetData GetData;
        internal readonly SetRenderTargets SetRenderTargets;
        internal readonly SetViewports SetViewports;
        internal readonly CopyResource CopyResource;
        internal readonly UpdateSubresource UpdateSubresource;
        internal readonly ClearRenderTarget ClearRenderTarget;
        internal readonly Flush Flush;

        internal Context(Ptr pointer)
        {
            Ptr = pointer;
            SetPixelResources = Bind<SetSlots>(Ptr, 8);
            SetPixelShader = Bind<SetShader>(Ptr, 9);
            SetVertexShader = Bind<SetShader>(Ptr, 11);
            Draw = Bind<Draw>(Ptr, 13);
            Map = Bind<Map>(Ptr, 14);
            Unmap = Bind<Unmap>(Ptr, 15);
            SetPixelConstants = Bind<SetSlots>(Ptr, 16);
            SetTopology = Bind<SetTopology>(Ptr, 24);
            Begin = Bind<QueryMarker>(Ptr, 27);
            End = Bind<QueryMarker>(Ptr, 28);
            GetData = Bind<GetData>(Ptr, 29);
            SetRenderTargets = Bind<SetRenderTargets>(Ptr, 33);
            SetViewports = Bind<SetViewports>(Ptr, 44);
            CopyResource = Bind<CopyResource>(Ptr, 47);
            UpdateSubresource = Bind<UpdateSubresource>(Ptr, 48);
            ClearRenderTarget = Bind<ClearRenderTarget>(Ptr, 50);
            Flush = Bind<Flush>(Ptr, 111);
        }
    }

    internal sealed class ComScope : IDisposable
    {
        private readonly List<Ptr> references = new List<Ptr>();

        internal Ptr Own(Ptr pointer)
        {
            if (pointer != Ptr.Zero)
                references.Add(pointer);
            return pointer;
        }

        internal Ptr Transfer(Ptr pointer, ComScope destination)
        {
            destination.Own(pointer);
            references.Remove(pointer);
            return pointer;
        }

        public void Dispose()
        {
            for (int i = references.Count - 1; i >= 0; --i)
            {
                Ptr pointer = references[i];
                Bind<Release>(pointer, 2)(pointer);
            }
            references.Clear();
        }
    }

    internal static T Bind<T>(Ptr instance, int slot) where T : class
    {
        Ptr vtable = Marshal.ReadIntPtr(instance);
        Ptr method = Marshal.ReadIntPtr(vtable, slot * Ptr.Size);
        return (T)(object)Marshal.GetDelegateForFunctionPointer(method, typeof(T));
    }

    internal static Ptr Factory(ComScope scope)
    {
        Guid iid = Factory1;
        Ptr factory;
        Probe.Check(CreateDXGIFactory1(ref iid, out factory), "CreateDXGIFactory1");
        return scope.Own(factory);
    }

    internal static AdapterDescription Describe(Ptr adapter)
    {
        AdapterDescription result;
        Probe.Check(Bind<GetDesc1>(adapter, 10)(adapter, out result), "IDXGIAdapter1.GetDesc1");
        return result;
    }

    internal static AdapterDescription DescribeActualAdapter(Ptr device)
    {
        using (var scope = new ComScope())
        {
            Ptr dxgiDevice = Query(device, DxgiDevice, scope);
            Ptr adapter;
            Probe.Check(Bind<GetAdapter>(dxgiDevice, 7)(dxgiDevice, out adapter), "IDXGIDevice.GetAdapter");
            scope.Own(adapter);
            return Describe(Query(adapter, Adapter1, scope));
        }
    }

    private static Ptr Query(Ptr instance, Guid iid, ComScope scope)
    {
        Ptr result;
        Probe.Check(Bind<QueryInterface>(instance, 0)(instance, ref iid, out result), "QueryInterface " + iid);
        return scope.Own(result);
    }

    internal static int TryCreateDevice(Ptr adapter, out Ptr device, out uint level, out Ptr context)
    {
        // An explicit adapter requires D3D_DRIVER_TYPE_UNKNOWN. There is no fallback driver.
        uint* levels = stackalloc uint[2];
        levels[0] = 0xB100;
        levels[1] = 0xB000;
        return D3D11CreateDevice(adapter, 0, Ptr.Zero, 0, levels, 2, 7, out device, out level, out context);
    }

    internal static Ptr Shader(Ptr device, ComScope scope, byte[] source, bool vertexShader)
    {
        string entry = vertexShader ? "Vertex" : "Pixel";
        string profile = vertexShader ? "vs_5_0" : "ps_5_0";
        using (var compilation = new ComScope())
        {
            Ptr shaderCode, diagnostics;
            int hr;
            fixed (byte* bytes = source)
            {
                const uint strictnessAndOptimization3 = (1u << 11) | (1u << 15);
                hr = D3DCompile(bytes, (UIntPtr)source.Length, "Probe.hlsl", Ptr.Zero, Ptr.Zero,
                    entry, profile, strictnessAndOptimization3, 0, out shaderCode, out diagnostics);
            }
            compilation.Own(shaderCode);
            compilation.Own(diagnostics);
            if (hr < 0)
            {
                string message = diagnostics == Ptr.Zero ? null :
                    Marshal.PtrToStringAnsi(Bind<GetBufferPointer>(diagnostics, 3)(diagnostics));
                Probe.Check(hr, "D3DCompile " + entry, message);
            }

            Ptr code = Bind<GetBufferPointer>(shaderCode, 3)(shaderCode);
            UIntPtr size = Bind<GetBufferSize>(shaderCode, 4)(shaderCode);
            Ptr shader;
            Probe.Check(Bind<CreateShader>(device, vertexShader ? 12 : 15)(
                device, code, size, Ptr.Zero, out shader), "CreateShader " + entry);
            return scope.Own(shader);
        }
    }

    internal static Ptr Texture(Ptr device, ComScope scope, TextureDescription desc)
    {
        Ptr texture;
        Probe.Check(Bind<CreateTexture2D>(device, 5)(device, ref desc, Ptr.Zero, out texture), "CreateTexture2D");
        return scope.Own(texture);
    }

    internal static Ptr ConstantBuffer(Ptr device, ComScope scope, uint size)
    {
        var desc = new BufferDescription { ByteWidth = size, BindFlags = BindConstantBuffer };
        Ptr buffer;
        Probe.Check(Bind<CreateBuffer>(device, 3)(device, ref desc, Ptr.Zero, out buffer), "CreateBuffer");
        return scope.Own(buffer);
    }

    internal static Ptr View(Ptr device, ComScope scope, Ptr texture, bool renderTarget)
    {
        Ptr view;
        Probe.Check(Bind<CreateView>(device, renderTarget ? 9 : 7)(device, texture, Ptr.Zero, out view),
            renderTarget ? "CreateRenderTargetView" : "CreateShaderResourceView");
        return scope.Own(view);
    }

    internal static Ptr NewQuery(Ptr device, ComScope scope, uint queryType)
    {
        Ptr query;
        var desc = new QueryDescription { Query = queryType };
        Probe.Check(Bind<CreateQuery>(device, 24)(device, ref desc, out query),
            "CreateQuery " + queryType);
        return scope.Own(query);
    }
}
