using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Ptr = System.IntPtr;
using Json = System.Collections.Generic.Dictionary<string, object>;

internal static unsafe class Probe
{
    private const int UsageError = 2;
    private const int AdapterError = 3;
    private const int RuntimeError = 4;
    private const int CorrectnessError = 5;
    private const int TimeoutSeconds = 15;
    private const int MaxDiscardedTimings = 3;

    private sealed class Failure : Exception
    {
        internal readonly int ExitCode;
        internal readonly string Operation;
        internal readonly int? Result;

        internal Failure(int exitCode, string operation, string message, int? result = null) : base(message)
        {
            ExitCode = exitCode;
            Operation = operation;
            Result = result;
        }
    }

    private sealed class Options
    {
        internal string Environment = "unspecified";
        internal uint? Vendor;
        internal int Samples = 7;
        internal int Warmup = 3;
        internal bool Help;
        internal bool ListAdapters;
    }

    private sealed class Workload
    {
        internal readonly string Name;
        internal readonly int Width, Height, Draws, Rounds;
        internal readonly uint Seed;

        internal Workload(string name, int width, int height, int draws, int rounds, uint seed)
        {
            Name = name;
            Width = width;
            Height = height;
            Draws = draws;
            Rounds = rounds;
            Seed = seed;
        }
    }

    private static readonly Workload[] Workloads =
    {
        new Workload("small", 320, 180, 24, 6, 0xBD24CF10),
        new Workload("medium", 960, 540, 16, 12, 0x36FA179B),
        new Workload("large", 1280, 720, 12, 24, 0xE405D3AB)
    };

    private static int Main(string[] args)
    {
        var report = new Json
        {
            { "schema_version", 1 },
            { "probe", "d3d11-guest" },
            { "started_utc", DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) },
            { "machine", Environment.MachineName },
            { "process_architecture", Environment.Is64BitProcess ? "x64" : "x86" }
        };

        int exitCode = 0;
        try
        {
            Options options = Parse(args);
            report["environment"] = options.Environment;
            report["expected_vendor_id"] = options.Vendor.HasValue ? Hex(options.Vendor.Value, 4) : null;
            if (options.Help)
            {
                report["status"] = "help";
                report["usage"] = "d3d11-probe.exe [--environment native|vm] [--vendor PCI_ID] " +
                    "[--samples 3..30] [--warmup 1..20] [--list-adapters] [--help]";
            }
            else
            {
                Run(options, report);
                report["status"] = "pass";
            }
        }
        catch (Failure error)
        {
            exitCode = error.ExitCode;
            report["status"] = "fail";
            var details = new Json { { "operation", error.Operation }, { "message", error.Message } };
            if (error.Result.HasValue)
                details["hresult"] = Hex(unchecked((uint)error.Result.Value), 8);
            report["error"] = details;
        }
        catch (Exception error)
        {
            exitCode = RuntimeError;
            report["status"] = "fail";
            report["error"] = new Json { { "operation", error.GetType().Name }, { "message", error.Message } };
        }

        report["exit_code"] = exitCode;
        Console.OutputEncoding = new UTF8Encoding(false);
        Console.WriteLine(new JavaScriptSerializer().Serialize(report));
        return exitCode;
    }

    private static Options Parse(string[] args)
    {
        var options = new Options();
        var seen = new HashSet<string>();
        for (int i = 0; i < args.Length; i++)
        {
            string option = args[i];
            if (!seen.Add(option))
                throw new Failure(UsageError, "arguments", "Repeated option " + option);

            switch (option)
            {
                case "--help":
                    options.Help = true;
                    break;
                case "--list-adapters":
                    options.ListAdapters = true;
                    break;
                case "--environment":
                    options.Environment = Value(args, ref i);
                    if (options.Environment != "native" && options.Environment != "vm")
                        throw new Failure(UsageError, "arguments", "--environment expects native or vm.");
                    break;
                case "--vendor":
                    string vendor = Value(args, ref i);
                    bool isHex = vendor.StartsWith("0x", StringComparison.OrdinalIgnoreCase);
                    uint id;
                    if (!uint.TryParse(isHex ? vendor.Substring(2) : vendor,
                        isHex ? NumberStyles.AllowHexSpecifier : NumberStyles.None, CultureInfo.InvariantCulture, out id)
                        || id == 0 || id > 0xFFFF)
                        throw new Failure(UsageError, "arguments", "--vendor expects a PCI vendor ID in 0x hex or decimal.");
                    options.Vendor = id;
                    break;
                case "--samples":
                    options.Samples = BoundedInteger(args, ref i, 3, 30);
                    break;
                case "--warmup":
                    options.Warmup = BoundedInteger(args, ref i, 1, 20);
                    break;
                default:
                    throw new Failure(UsageError, "arguments", "Unknown option " + option);
            }
        }
        return options;
    }

    private static string Value(string[] args, ref int index)
    {
        string name = args[index];
        if (++index >= args.Length || args[index].StartsWith("--", StringComparison.Ordinal))
            throw new Failure(UsageError, "arguments", "Missing value for " + name);
        return args[index];
    }

    private static int BoundedInteger(string[] args, ref int index, int min, int max)
    {
        string name = args[index];
        int value;
        if (!int.TryParse(Value(args, ref index), NumberStyles.None, CultureInfo.InvariantCulture, out value)
            || value < min || value > max)
            throw new Failure(UsageError, "arguments", name + " expects an integer from " + min + " to " + max + ".");
        return value;
    }

    private static void Run(Options options, Json report)
    {
        report["mode"] = options.ListAdapters ? "list_adapters" : "render";
        var candidates = new List<Json>();
        report["adapters"] = candidates;
        using (var selected = new D3D11.ComScope())
        {
            Ptr device = Ptr.Zero, context = Ptr.Zero;
            uint featureLevel = 0;
            using (var enumeration = new D3D11.ComScope())
            {
                Ptr factory = D3D11.Factory(enumeration);
                var nextAdapter = D3D11.Bind<D3D11.EnumAdapters1>(factory, 12);
                for (uint index = 0; ; ++index)
                {
                    Ptr adapter;
                    int hr = nextAdapter(factory, index, out adapter);
                    if (hr == D3D11.NotFound)
                        break;
                    Check(hr, "IDXGIFactory1.EnumAdapters1");
                    enumeration.Own(adapter);

                    var description = D3D11.Describe(adapter);
                    var candidate = AdapterJson(description);
                    candidates.Add(candidate);
                    candidate["index"] = index;
                    if (description.Software)
                        candidate["selection"] = "software_rejected";
                    else if (options.Vendor.HasValue && description.VendorId != options.Vendor.Value)
                        candidate["selection"] = "vendor_mismatch";
                    else if (options.ListAdapters || device != Ptr.Zero)
                        candidate["selection"] = "eligible";
                    else
                        candidate["selection"] = TrySelect(adapter, description, candidate, selected, report,
                            ref device, ref context, ref featureLevel);
                }
            }

            if (options.ListAdapters)
                return;
            if (device == Ptr.Zero)
                throw new Failure(AdapterError, "adapter_selection",
                    "No eligible D3D11 hardware adapter provided feature level 11_0 or higher and the required R32_UINT support.");

            report["feature_level"] = featureLevel == 0xB100 ? "11_1" : "11_0";
            report["render_target_format"] = "DXGI_FORMAT_R32_UINT";
            report["requested_samples_per_workload"] = options.Samples;
            report["warmup_batches_per_workload"] = options.Warmup;
            var workloads = new List<Json>();
            report["workloads"] = workloads;

            var commands = new D3D11.Context(context);
            byte[] shader;
            using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Probe.hlsl"))
            using (var bytes = new MemoryStream())
            {
                stream.CopyTo(bytes);
                shader = bytes.ToArray();
            }
            Ptr vertex = D3D11.Shader(device, selected, shader, true);
            Ptr pixel = D3D11.Shader(device, selected, shader, false);
            Ptr constants = D3D11.ConstantBuffer(device, selected, 16);
            commands.SetTopology(context, D3D11.TopologyTriangleList);
            commands.SetVertexShader(context, vertex, Ptr.Zero, 0);
            commands.SetPixelShader(context, pixel, Ptr.Zero, 0);
            commands.SetPixelConstants(context, 0, 1, &constants);

            foreach (Workload workload in Workloads)
            {
                var result = new Json
                {
                    { "name", workload.Name }, { "width", workload.Width }, { "height", workload.Height },
                    { "draws_per_batch", workload.Draws }, { "shader_rounds_per_draw", workload.Rounds }
                };
                workloads.Add(result);
                using (var resources = new D3D11.ComScope())
                {
                    var run = new Batch(device, commands, constants, workload, resources);
                    RunWorkload(run, workload, options, result);
                }
            }
            ClassifyGpuTimings(workloads, report);
        }
    }

    private static void ClassifyGpuTimings(List<Json> workloads, Json report)
    {
        var ranges = workloads.Select(workload => (Json)workload["gpu_batch_ms"]);
        bool constant = ranges.Min(range => (double)range["min"]) == ranges.Max(range => (double)range["max"]);
        report["gpu_timing_observation"] = constant ? "constant_across_all_workloads" : "varying";
        if (constant)
        {
            foreach (Json workload in workloads)
            {
                workload["median_gpu_ms_per_draw"] = null;
                workload["median_gpu_million_pixels_per_second"] = null;
            }
        }
    }

    private static string TrySelect(Ptr adapter, D3D11.AdapterDescription description, Json candidate,
        D3D11.ComScope selected, Json report, ref Ptr device, ref Ptr context, ref uint featureLevel)
    {
        using (var attempt = new D3D11.ComScope())
        {
            Ptr newDevice, newContext;
            uint level;
            int hr = D3D11.TryCreateDevice(adapter, out newDevice, out level, out newContext);
            attempt.Own(newDevice);
            attempt.Own(newContext);
            if (hr < 0)
            {
                candidate["hresult"] = Hex(unchecked((uint)hr), 8);
                return "device_creation_failed";
            }

            var actual = D3D11.DescribeActualAdapter(newDevice);
            if (actual.Software || actual.Luid != description.Luid || actual.VendorId != description.VendorId)
                throw new Failure(AdapterError, "adapter_identity",
                    "The D3D11 device reported a software adapter or a different adapter identity.");

            uint formatSupport;
            hr = D3D11.Bind<D3D11.CheckFormatSupport>(newDevice, 29)(
                newDevice, D3D11.FormatR32UInt, out formatSupport);
            if (hr < 0 || (formatSupport & D3D11.RequiredFormatSupport) != D3D11.RequiredFormatSupport)
            {
                if (hr < 0)
                    candidate["hresult"] = Hex(unchecked((uint)hr), 8);
                return "required_format_unsupported";
            }

            device = attempt.Transfer(newDevice, selected);
            context = attempt.Transfer(newContext, selected);
            featureLevel = level;
            report["adapter"] = AdapterJson(actual);
            return "selected";
        }
    }

    private static Json AdapterJson(D3D11.AdapterDescription desc)
    {
        return new Json
        {
            { "description", desc.Description }, { "vendor_id", Hex(desc.VendorId, 4) },
            { "device_id", Hex(desc.DeviceId, 4) }, { "subsystem_id", Hex(desc.SubsystemId, 8) },
            { "revision", desc.Revision }, { "luid", desc.Luid },
            { "dxgi_flags", Hex(desc.Flags, 8) }, { "software", desc.Software },
            { "remote", (desc.Flags & 1) != 0 },
            { "dedicated_video_memory_bytes", desc.DedicatedVideoMemory.ToUInt64() },
            { "shared_system_memory_bytes", desc.SharedSystemMemory.ToUInt64() }
        };
    }

    private static void RunWorkload(Batch run, Workload workload, Options options, Json result)
    {
        uint seed = workload.Seed;
        run.Draw(seed, false);
        result["full_verification"] = run.ReadBack(seed, true);
        Confirm((Json)result["full_verification"], workload.Name + " full verification");

        var warmups = new List<Json>();
        var samples = new List<Json>();
        var discarded = new List<Json>();
        result["warmup"] = warmups;
        result["samples"] = samples;
        result["discarded_timings"] = discarded;
        run.PrepareTiming();
        for (int i = 0; i < options.Warmup; ++i)
        {
            seed = NextSeed(seed);
            run.Draw(seed, true);
            Json verification = run.ReadBack(seed, false);
            warmups.Add(verification);
            Confirm(verification, workload.Name + " warmup " + (i + 1));
        }

        while (samples.Count < options.Samples)
        {
            seed = NextSeed(seed);
            Timing timing = run.Draw(seed, true);
            Json verification = run.ReadBack(seed, false);
            var sample = new Json
            {
                { "attempt", samples.Count + discarded.Count + 1 },
                { "verification", verification },
                { "gpu_batch_ms", timing.GpuMilliseconds },
                { "cpu_observed_batch_ms", timing.CpuMilliseconds },
                { "gpu_timestamp_frequency_hz", timing.Frequency },
                { "gpu_timestamp_ticks", timing.ElapsedTicks }
            };
            if (timing.InvalidReason == null)
                samples.Add(sample);
            else
            {
                sample["reason"] = timing.InvalidReason;
                discarded.Add(sample);
            }
            Confirm(verification, workload.Name + " measured batch " + sample["attempt"]);
            if (discarded.Count > MaxDiscardedTimings)
                throw new Failure(RuntimeError, "gpu_timing", workload.Name + " exceeded the timestamp retry limit.");
        }

        double[] gpuTimes = samples.Select(sample => (double)sample["gpu_batch_ms"]).ToArray();
        double[] cpuTimes = samples.Select(sample => (double)sample["cpu_observed_batch_ms"]).ToArray();
        double median;
        result["gpu_batch_ms"] = Statistics(gpuTimes, out median);
        result["median_gpu_ms_per_draw"] = median / workload.Draws;
        result["median_gpu_million_pixels_per_second"] =
            (double)workload.Width * workload.Height * workload.Draws / (1000 * median);
        result["cpu_observed_batch_ms"] = Statistics(cpuTimes, out median);
    }

    private static Json Statistics(double[] values, out double median)
    {
        Array.Sort(values);
        median = (values[(values.Length - 1) / 2] + values[values.Length / 2]) / 2;
        int p95Index = (int)Math.Ceiling(values.Length * 0.95) - 1;
        return new Json
        {
            { "min", values[0] }, { "median", median }, { "p95", values[p95Index] },
            { "max", values[values.Length - 1] }
        };
    }

    private sealed class Timing
    {
        internal double? GpuMilliseconds;
        internal double CpuMilliseconds;
        internal ulong Frequency;
        internal ulong? ElapsedTicks;
        internal string InvalidReason;
    }

    private sealed class Batch
    {
        private readonly Ptr device, constants, staging;
        private readonly D3D11.Context commands;
        private readonly Workload workload;
        private readonly D3D11.ComScope scope;
        private readonly Ptr[] textures = new Ptr[2];
        private readonly Ptr[] targets = new Ptr[2];
        private readonly Ptr[] views = new Ptr[2];
        private Ptr disjointQuery, firstQuery, lastQuery, completionQuery;
        private int finalTexture;

        internal Batch(Ptr device, D3D11.Context commands, Ptr constants, Workload workload, D3D11.ComScope scope)
        {
            this.device = device;
            this.commands = commands;
            this.constants = constants;
            this.workload = workload;
            this.scope = scope;
            var desc = new D3D11.TextureDescription
            {
                Width = (uint)workload.Width, Height = (uint)workload.Height, MipLevels = 1, ArraySize = 1,
                Format = D3D11.FormatR32UInt, SampleCount = 1,
                BindFlags = D3D11.BindRenderTarget | D3D11.BindShaderResource
            };
            for (int i = 0; i < textures.Length; ++i)
            {
                textures[i] = D3D11.Texture(device, scope, desc);
                targets[i] = D3D11.View(device, scope, textures[i], true);
                views[i] = D3D11.View(device, scope, textures[i], false);
            }
            desc.Usage = D3D11.UsageStaging;
            desc.BindFlags = 0;
            desc.CpuAccessFlags = D3D11.CpuAccessRead;
            staging = D3D11.Texture(device, scope, desc);
            var viewport = new D3D11.Viewport { Width = workload.Width, Height = workload.Height, MaxDepth = 1 };
            commands.SetViewports(commands.Ptr, 1, ref viewport);
        }

        internal void PrepareTiming()
        {
            disjointQuery = D3D11.NewQuery(device, scope, D3D11.QueryTimestampDisjoint);
            firstQuery = D3D11.NewQuery(device, scope, D3D11.QueryTimestamp);
            lastQuery = D3D11.NewQuery(device, scope, D3D11.QueryTimestamp);
            completionQuery = D3D11.NewQuery(device, scope, D3D11.QueryEvent);
        }

        internal Timing Draw(uint seed, bool timed)
        {
            Ptr ctx = commands.Ptr;
            uint* data = stackalloc uint[4];
            data[0] = seed;
            data[1] = (uint)workload.Rounds;
            data[2] = data[3] = 0;
            float* clear = stackalloc float[4];
            clear[0] = clear[1] = clear[2] = clear[3] = 0;

            long started = timed ? Stopwatch.GetTimestamp() : 0;
            commands.UpdateSubresource(ctx, constants, 0, Ptr.Zero, data, 0, 0);
            commands.ClearRenderTarget(ctx, targets[0], clear);
            if (timed)
            {
                commands.Begin(ctx, disjointQuery);
                commands.End(ctx, firstQuery);
            }
            Ptr empty = Ptr.Zero;
            int source = 0;
            for (int pass = 0; pass < workload.Draws; ++pass)
            {
                int destination = 1 - source;
                Ptr target = targets[destination];
                Ptr view = views[source];
                commands.SetRenderTargets(ctx, 1, &target, Ptr.Zero);
                commands.SetPixelResources(ctx, 0, 1, &view);
                commands.Draw(ctx, 3, 0);
                commands.SetPixelResources(ctx, 0, 1, &empty);
                source = destination;
            }
            finalTexture = source;
            if (timed)
            {
                commands.End(ctx, lastQuery);
                commands.End(ctx, disjointQuery);
            }
            commands.SetRenderTargets(ctx, 0, null, Ptr.Zero);
            if (!timed)
                return null;

            commands.End(ctx, completionQuery);
            commands.Flush(ctx);
            int complete;
            WaitForQuery(completionQuery, &complete, sizeof(int));
            if (complete == 0)
                throw new Failure(RuntimeError, "GPU completion event", "The completion event returned false.");
            var timing = new Timing
            {
                CpuMilliseconds = (Stopwatch.GetTimestamp() - started) * 1000.0 / Stopwatch.Frequency
            };
            D3D11.TimestampDisjoint disjoint;
            WaitForQuery(disjointQuery, &disjoint, (uint)sizeof(D3D11.TimestampDisjoint));
            timing.Frequency = disjoint.Frequency;
            ulong first, last;
            WaitForQuery(firstQuery, &first, sizeof(ulong));
            WaitForQuery(lastQuery, &last, sizeof(ulong));
            if (disjoint.Disjoint != 0)
                timing.InvalidReason = "disjoint_timestamp";
            else if (disjoint.Frequency == 0 || last <= first)
                timing.InvalidReason = "invalid_timestamp_interval";
            else
            {
                timing.ElapsedTicks = last - first;
                timing.GpuMilliseconds = timing.ElapsedTicks.Value * 1000.0 / disjoint.Frequency;
            }
            return timing;
        }

        private void WaitForQuery(Ptr query, void* data, uint size)
        {
            long deadline = Stopwatch.GetTimestamp() + TimeoutSeconds * Stopwatch.Frequency;
            while (true)
            {
                int hr = commands.GetData(commands.Ptr, query, data, size, D3D11.GetDataDoNotFlush);
                Check(hr, "ID3D11DeviceContext.GetData");
                if (hr == 0)
                    return;
                AwaitProgress(deadline, "GPU timestamp query");
            }
        }

        internal Json ReadBack(uint seed, bool full)
        {
            Ptr ctx = commands.Ptr;
            commands.CopyResource(ctx, staging, textures[finalTexture]);
            commands.Flush(ctx);
            long deadline = Stopwatch.GetTimestamp() + TimeoutSeconds * Stopwatch.Frequency;
            D3D11.MappedResource mapped;
            while (true)
            {
                int hr = commands.Map(ctx, staging, 0, D3D11.MapRead, D3D11.MapDoNotWait, out mapped);
                if (hr != D3D11.StillDrawing)
                {
                    Check(hr, "ID3D11DeviceContext.Map");
                    break;
                }
                AwaitProgress(deadline, "staging texture readback");
            }
            try
            {
                if (mapped.Data == Ptr.Zero || mapped.RowPitch < workload.Width * sizeof(uint)
                    || mapped.RowPitch % sizeof(uint) != 0)
                    throw new Failure(RuntimeError, "staging texture readback", "Invalid pointer or row pitch.");
                return VerifyPixels(mapped, workload, seed, full);
            }
            finally
            {
                commands.Unmap(ctx, staging, 0);
            }
        }

        private void AwaitProgress(long deadline, string operation)
        {
            if (Stopwatch.GetTimestamp() >= deadline)
            {
                int hr = D3D11.Bind<D3D11.GetDeviceRemovedReason>(device, 39)(device);
                Check(hr, operation);
                throw new Failure(RuntimeError, operation, "Timed out after " + TimeoutSeconds + " seconds.");
            }
            Thread.Yield();
        }
    }

    private static Json VerifyPixels(D3D11.MappedResource mapped, Workload workload, uint seed, bool full)
    {
        int[] points = full ? null : SamplePoints(workload.Width, workload.Height, seed);
        int count = full ? workload.Width * workload.Height : points.Length;
        int mismatchCount = 0;
        Json firstMismatch = null;
        ulong hash = 14695981039346656037UL;
        for (int i = 0; i < count; i++)
        {
            int index = full ? i : points[i];
            int x = index % workload.Width;
            int y = index / workload.Width;
            uint* row = (uint*)((byte*)mapped.Data + y * (long)mapped.RowPitch);
            uint value = row[x];
            uint expected = ExpectedPixel(x, y, workload, seed);
            hash = unchecked((hash ^ value) * 1099511628211UL);
            if (value != expected)
            {
                mismatchCount++;
                if (firstMismatch == null)
                    firstMismatch = new Json
                    {
                        { "x", x }, { "y", y }, { "actual", Hex(value, 8) }, { "expected", Hex(expected, 8) }
                    };
            }
        }
        return new Json
        {
            { "seed", Hex(seed, 8) }, { "pixels_checked", count }, { "mismatches", mismatchCount },
            { "first_mismatch", firstMismatch }, { "readback_hash", "0x" + hash.ToString("X16") }
        };
    }

    private static int[] SamplePoints(int width, int height, uint seed)
    {
        var points = new HashSet<int>();
        for (int y = 0; y <= 6; ++y)
            for (int x = 0; x <= 10; ++x)
                points.Add((y * (height - 1) / 6) * width + x * (width - 1) / 10);
        while (points.Count < 109)
        {
            seed = NextSeed(seed);
            points.Add((int)(seed % (uint)(width * height)));
        }
        int[] sorted = points.ToArray();
        Array.Sort(sorted);
        return sorted;
    }

    private static uint NextSeed(uint seed)
    {
        return unchecked(seed * 1664525u + 1013904223u);
    }

    private static uint ExpectedPixel(int x, int y, Workload workload, uint seed)
    {
        unchecked
        {
            uint key = seed ^ ((uint)x * 0x9E3779B9u) ^ ((uint)y * 0x85EBCA6Bu);
            uint value = 0;
            for (int pass = 0; pass < workload.Draws; pass++)
            {
                value ^= key;
                for (uint round = 1; round <= workload.Rounds; round++)
                {
                    value = (value ^ (value >> 16)) * 0x7FEB352Du;
                    value = (value ^ (value >> 15)) * 0x846CA68Bu + round;
                }
                value ^= value >> 16;
            }
            return value;
        }
    }

    private static void Confirm(Json verification, string name)
    {
        if ((int)verification["mismatches"] != 0)
            throw new Failure(CorrectnessError, "pixel_verification", name + " produced unexpected pixels.");
    }

    internal static void Check(int hr, string operation, string detail = null)
    {
        if (hr < 0)
            throw new Failure(RuntimeError, operation, detail ?? (operation + " failed."), hr);
    }

    private static string Hex(uint value, int width)
    {
        return "0x" + value.ToString("X" + width, CultureInfo.InvariantCulture);
    }
}
