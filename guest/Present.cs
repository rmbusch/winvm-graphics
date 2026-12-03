using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Json = System.Collections.Generic.Dictionary<string, object>;

internal sealed class PresentFailure : Exception
{
    internal readonly int ExitCode;
    internal readonly string Status, Operation;
    internal readonly int? Result;

    internal PresentFailure(int exitCode, string status, string operation, string message, int? result = null)
        : base(message)
    {
        ExitCode = exitCode;
        Status = status;
        Operation = operation;
        Result = result;
    }
}

internal static class PresentBenchmark
{
    private const int DisplayDrainMilliseconds = 750;
    private const double TargetHz = 60;
    private static readonly object ReportLock = new object();
    private static int? reportedExitCode;

    private sealed class Options
    {
        internal int Width = 960, Height = 540, Frames = 300, Warmup = 30;
        internal uint? Vendor;
        internal bool Help;

        // Allow a longer sample on remote desktops that submit at around 30 Hz.
        internal int TimeoutSeconds { get { return Math.Max(20, 5 + (Warmup + Frames + 23) / 24); } }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        var report = new Json
        {
            { "schema_version", 1 }, { "probe", "d3d11-present" },
            { "started_utc", DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) },
            { "machine", Environment.MachineName },
            { "process_architecture", Environment.Is64BitProcess ? "x64" : "x86" }
        };
        int exitCode = 0;
        System.Threading.Timer watchdog = null;
        try
        {
            Options options = Parse(args);
            if (options.Help)
            {
                report["status"] = "help";
                report["usage"] = "d3d11-present.exe [--vendor PCI_ID] [--width 320..3840] " +
                    "[--height 240..2160] [--warmup 0..120] [--frames 2..600] [--help]";
            }
            else
            {
                report["expected_vendor_id"] = options.Vendor.HasValue ? Hex(options.Vendor.Value, 4) : null;
                report["width"] = options.Width;
                report["height"] = options.Height;
                report["requested_frames"] = options.Frames;
                report["requested_warmup_frames"] = options.Warmup;
                report["timeout_seconds"] = options.TimeoutSeconds;
                report["target_hz"] = TargetHz;
                report["target_frame_interval_ms"] = 1000 / TargetHz;
                report["present_sync_interval"] = 1;

                // A driver call or a window message can stall beyond the in-loop deadline.
                // Publish an independent report if the render thread cannot return in time.
                var timeoutReport = new Json(report);
                watchdog = new System.Threading.Timer(delegate
                {
                    SetFailure(timeoutReport, new PresentFailure(7, "timeout", "watchdog",
                        "The render thread did not return before the hard deadline."));
                    if (WriteReport(timeoutReport, 7) == 7)
                        Environment.Exit(7);
                }, null, (options.TimeoutSeconds + 2) * 1000, Timeout.Infinite);
                Run(options, report);
                report["status"] = "pass";
            }
        }
        catch (PresentFailure error)
        {
            exitCode = error.ExitCode;
            SetFailure(report, error);
        }
        catch (Exception error)
        {
            exitCode = 4;
            SetFailure(report, new PresentFailure(exitCode, "runtime_error", error.GetType().Name, error.Message));
        }
        finally
        {
            exitCode = WriteReport(report, exitCode);
            if (watchdog != null)
                watchdog.Dispose();
        }
        return exitCode;
    }

    private static void SetFailure(Json report, PresentFailure failure)
    {
        report["status"] = failure.Status;
        var details = new Json { { "operation", failure.Operation }, { "message", failure.Message } };
        if (failure.Result.HasValue)
            details["hresult"] = Hex(unchecked((uint)failure.Result.Value), 8);
        report["error"] = details;
    }

    private static int WriteReport(Json report, int exitCode)
    {
        lock (ReportLock)
        {
            if (reportedExitCode.HasValue)
                return reportedExitCode.Value;
            report["exit_code"] = exitCode;
            Console.OutputEncoding = new UTF8Encoding(false);
            Console.WriteLine(new JavaScriptSerializer().Serialize(report));
            reportedExitCode = exitCode;
            return exitCode;
        }
    }

    private static Options Parse(string[] args)
    {
        var options = new Options();
        var seen = new HashSet<string>();
        for (int i = 0; i < args.Length; ++i)
        {
            string option = args[i];
            if (!seen.Add(option))
                throw ArgumentError("Repeated option " + option + ".");
            if (option == "--help" && args.Length == 1)
            {
                options.Help = true;
                return options;
            }
            if (++i >= args.Length || args[i].StartsWith("--", StringComparison.Ordinal))
                throw ArgumentError("Expected a value for " + option + ".");

            string value = args[i];
            switch (option)
            {
                case "--width": options.Width = ParseInteger(option, value, 320, 3840); break;
                case "--height": options.Height = ParseInteger(option, value, 240, 2160); break;
                case "--warmup": options.Warmup = ParseInteger(option, value, 0, 120); break;
                case "--frames": options.Frames = ParseInteger(option, value, 2, 600); break;
                case "--vendor":
                    bool hex = value.StartsWith("0x", StringComparison.OrdinalIgnoreCase);
                    uint vendor;
                    if (!uint.TryParse(hex ? value.Substring(2) : value,
                        hex ? NumberStyles.AllowHexSpecifier : NumberStyles.None, CultureInfo.InvariantCulture,
                        out vendor) || vendor == 0 || vendor > ushort.MaxValue)
                        throw ArgumentError("--vendor expects a decimal or 0x-prefixed PCI vendor ID.");
                    options.Vendor = vendor;
                    break;
                default: throw ArgumentError("Unknown option " + option + ".");
            }
        }
        return options;
    }

    private static int ParseInteger(string option, string value, int min, int max)
    {
        int parsed;
        if (!int.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out parsed) ||
            parsed < min || parsed > max)
            throw ArgumentError(string.Format(CultureInfo.InvariantCulture, "{0} expects {1}..{2}.", option, min, max));
        return parsed;
    }

    private static PresentFailure ArgumentError(string message)
    {
        return new PresentFailure(2, "invalid_arguments", "arguments", message);
    }

    internal static string Hex(uint value, int digits)
    {
        return "0x" + value.ToString("X" + digits, CultureInfo.InvariantCulture);
    }

    private static void Run(Options options, Json report)
    {
        if (!Environment.Is64BitProcess || !Stopwatch.IsHighResolution)
            throw new PresentFailure(4, "runtime_error", "platform", "The benchmark requires x64 and QPC.");
        var clock = Stopwatch.StartNew();
        PresentWindow.RequireInteractiveDesktop();
        PresentWindow.SetProcessDPIAware();
        Screen monitor = Screen.PrimaryScreen;
        if (monitor == null)
            throw new PresentFailure(5, "window_unavailable", "display_selection", "No primary display was found.");
        report["display"] = new Json
        {
            { "name", monitor.DeviceName }, { "width", monitor.Bounds.Width }, { "height", monitor.Bounds.Height },
            { "remote_session", SystemInformation.TerminalServerSession }
        };

        var measurement = new Measurement(options.Frames);
        try
        {
            using (var window = new PresentWindow(options.Width, options.Height, monitor))
            using (var graphics = new PresentGraphics(window.Handle, options.Width, options.Height, options.Vendor, report))
            {
                window.ShowForPresentation();
                var run = new FrameRun(clock, window, monitor, options, graphics, measurement);
                run.WaitForVisibility();
                report["window_location"] = new Json { { "x", window.Left }, { "y", window.Top } };
                run.PollStatistics(false);
                for (int i = 0; i < options.Warmup; ++i)
                    run.Frame(false);
                for (int i = 0; i < options.Frames; ++i)
                    run.Frame(true);
                run.DrainStatistics();
                if (measurement.RefreshCounterStalled)
                    throw new PresentFailure(8, "display_refresh_counter_stalled", "IDXGISwapChain.GetFrameStatistics",
                        "Presentation completed, but the DXGI present refresh counter stayed constant. See submission_interval_ms for application pacing.");
                if (!measurement.HasDisplayCoverage)
                    throw new PresentFailure(8, "display_statistics_unavailable", "IDXGISwapChain.GetFrameStatistics",
                        "DXGI did not provide comparable sync timestamps for at least 90% of measured frame intervals.",
                        measurement.StatisticsUnavailableResult);
            }
        }
        finally
        {
            measurement.AddReport(report);
            report["elapsed_ms"] = clock.Elapsed.TotalMilliseconds;
        }
    }

    private sealed class FrameRun
    {
        private readonly Stopwatch clock;
        private readonly PresentWindow window;
        private readonly Screen monitor;
        private readonly Options options;
        private readonly PresentGraphics graphics;
        private readonly Measurement measurement;
        private long nextVisibilityCheck;

        internal FrameRun(Stopwatch clock, PresentWindow window, Screen monitor, Options options,
            PresentGraphics graphics, Measurement measurement)
        {
            this.clock = clock;
            this.window = window;
            this.monitor = monitor;
            this.options = options;
            this.graphics = graphics;
            this.measurement = measurement;
        }

        private void Pump()
        {
            Application.DoEvents();
            if (window.IsDisposed)
                throw new PresentFailure(9, "cancelled", "window_closed", "The benchmark window was closed.");
            if (clock.ElapsedMilliseconds >= options.TimeoutSeconds * 1000)
                throw new PresentFailure(7, "timeout", "frame_progress",
                    "The run exceeded the " + options.TimeoutSeconds + "-second deadline.");
        }

        internal void WaitForVisibility()
        {
            string problem = WaitForClearWindow(250);
            if (problem == null)
                return;
            PresentWindow.RequireInteractiveDesktop();
            Rectangle area = monitor.WorkingArea;
            var alternateLocations = new[]
            {
                new Point(area.Right - window.Width, area.Top),
                new Point(area.Left, area.Bottom - window.Height)
            };
            // A topmost desktop dialog can cover the centered window at launch.
            foreach (Point location in alternateLocations)
            {
                if (window.Location == location)
                    continue;
                window.Location = location;
                problem = WaitForClearWindow(250);
                if (problem == null)
                    return;
            }
            throw new PresentFailure(6, "occluded", "window_visibility", problem);
        }

        private string WaitForClearWindow(int milliseconds)
        {
            long limit = clock.ElapsedMilliseconds + milliseconds;
            while (true)
            {
                Pump();
                string problem = window.VisibilityProblem(monitor, options.Width, options.Height);
                if (problem == null || clock.ElapsedMilliseconds >= limit)
                    return problem;
                Thread.Sleep(10);
            }
        }

        private void CheckProgress()
        {
            Pump();
            long elapsed = clock.ElapsedMilliseconds;
            if (elapsed < nextVisibilityCheck)
                return;
            nextVisibilityCheck = elapsed + 100;
            PresentWindow.RequireInteractiveDesktop();
            string problem = window.VisibilityProblem(monitor, options.Width, options.Height);
            if (problem != null)
                throw new PresentFailure(6, "occluded", "window_visibility", problem);
        }

        internal void Frame(bool measured)
        {
            do
            {
                CheckProgress();
                PollStatistics(measured);
            } while (!graphics.WaitForFrame());
            PollStatistics(measured);
            graphics.Draw((float)clock.Elapsed.TotalSeconds, (float)options.Width / options.Height);

            while (true)
            {
                int hr = graphics.Present();
                long submitted = Stopwatch.GetTimestamp();
                if (hr == 0)
                {
                    if (measured)
                        measurement.RecordSubmission(graphics.LastPresentId(), submitted);
                    else
                        measurement.WarmupFrames++;
                    return;
                }
                if (hr == PresentGraphics.Occluded)
                    throw new PresentFailure(6, "occluded", "IDXGISwapChain.Present", "DXGI reports occlusion.", hr);
                if (hr != D3D11.StillDrawing)
                    throw new PresentFailure(4, "runtime_error", "IDXGISwapChain.Present",
                        "Present did not accept the frame.", hr);
                if (measured)
                    measurement.PresentRetries++;
                CheckProgress();
                PollStatistics(measured);
                Thread.Sleep(1);
            }
        }

        internal void PollStatistics(bool measured)
        {
            if (measurement.StatisticsUnsupported)
                return;
            PresentGraphics.FrameStatistics stats;
            int hr = graphics.ReadStatistics(out stats);
            switch (hr)
            {
                case 0:
                    if (measured)
                        measurement.Observe(stats);
                    break;
                case PresentGraphics.StatisticsDisjoint:
                    if (measured)
                        measurement.Disjoint();
                    break;
                case PresentGraphics.StatisticsNotAvailable:
                    measurement.StatisticsUnavailableResult = hr;
                    break;
                case PresentGraphics.StatisticsUnsupported:
                case PresentGraphics.NotImplemented:
                    measurement.StatisticsUnavailableResult = hr;
                    measurement.StatisticsUnsupported = true;
                    break;
                default:
                    throw new PresentFailure(4, "runtime_error", "IDXGISwapChain.GetFrameStatistics",
                        "Unable to read the swap-chain frame statistics.", hr);
            }
        }

        internal void DrainStatistics()
        {
            long limit = clock.ElapsedMilliseconds + DisplayDrainMilliseconds;
            CheckProgress();
            while (!measurement.StatisticsUnsupported && !measurement.LastSubmissionObserved)
            {
                PollStatistics(true);
                if (measurement.LastSubmissionObserved || clock.ElapsedMilliseconds >= limit)
                    return;
                Thread.Sleep(2);
                CheckProgress();
            }
        }
    }

    private sealed class Measurement
    {
        private readonly int frames;
        private readonly HashSet<uint> submitted = new HashSet<uint>();
        private readonly HashSet<uint> observed = new HashSet<uint>();
        private readonly List<double> submittedIntervals = new List<double>();
        private readonly List<double> syncIntervals = new List<double>();
        private readonly List<double> refreshIntervals = new List<double>();
        private PresentGraphics.FrameStatistics? previousDisplay;
        private uint? firstRefreshCount, lastRefreshCount;
        private int unchangedRefreshIntervals;
        private long lastSubmissionTime;
        private uint lastSubmissionId;
        private int disjointCount, incomparableSyncCount;

        internal int WarmupFrames, PresentRetries;
        internal int? StatisticsUnavailableResult;
        internal bool StatisticsUnsupported;

        internal Measurement(int frames)
        {
            this.frames = frames;
        }

        internal bool LastSubmissionObserved { get { return observed.Contains(lastSubmissionId); } }
        internal bool HasDisplayCoverage { get { return syncIntervals.Count * 10 >= (frames - 1) * 9; } }
        internal bool RefreshCounterStalled { get { return unchangedRefreshIntervals > 0 && refreshIntervals.Count == 0; } }

        internal void RecordSubmission(uint id, long qpc)
        {
            if ((submitted.Count > 0 && qpc <= lastSubmissionTime) || !submitted.Add(id))
                throw new PresentFailure(4, "runtime_error", "submission_timing",
                    "A successful Present returned a duplicate ID or nonincreasing QPC timestamp.");
            if (submitted.Count > 1)
                submittedIntervals.Add(Milliseconds(qpc - lastSubmissionTime));
            lastSubmissionTime = qpc;
            lastSubmissionId = id;
        }

        internal void Disjoint()
        {
            disjointCount++;
            previousDisplay = null;
        }

        internal void Observe(PresentGraphics.FrameStatistics stats)
        {
            if (!submitted.Contains(stats.PresentCount) || !observed.Add(stats.PresentCount))
                return;
            if (!firstRefreshCount.HasValue)
                firstRefreshCount = stats.PresentRefreshCount;
            lastRefreshCount = stats.PresentRefreshCount;
            if (previousDisplay.HasValue && unchecked(stats.PresentCount - previousDisplay.Value.PresentCount) == 1)
            {
                PresentGraphics.FrameStatistics previous = previousDisplay.Value;
                uint refreshes = unchecked(stats.PresentRefreshCount - previous.PresentRefreshCount);
                if (refreshes == 0)
                    unchangedRefreshIntervals++;
                if (refreshes > 0 && refreshes <= int.MaxValue)
                {
                    refreshIntervals.Add(refreshes);
                    // SyncQpcTime timestamps SyncRefreshCount. Its delta is comparable to the
                    // displayed interval only if the sync-to-present refresh offset is unchanged.
                    if (previous.SyncQpcTime > 0 && stats.SyncQpcTime > previous.SyncQpcTime &&
                        unchecked(stats.SyncRefreshCount - previous.SyncRefreshCount) == refreshes)
                        syncIntervals.Add(Milliseconds(stats.SyncQpcTime - previous.SyncQpcTime));
                    else
                        incomparableSyncCount++;
                }
            }
            previousDisplay = stats;
        }

        internal void AddReport(Json report)
        {
            report["first_present_refresh_count"] = firstRefreshCount;
            report["last_present_refresh_count"] = lastRefreshCount;
            report["unchanged_present_refresh_intervals"] = unchangedRefreshIntervals;
            report["warmup_successful_presents"] = WarmupFrames;
            report["measured_successful_presents"] = submitted.Count;
            report["measured_present_retries"] = PresentRetries;
            report["submission_interval_ms"] = Summarize(submittedIntervals, true);
            report["display_sync_interval_ms"] = Summarize(syncIntervals, true);
            report["display_refresh_interval_vblanks"] = Summarize(refreshIntervals, false);
            report["display_observed_present_ids"] = observed.Count;
            report["display_unobserved_present_ids"] = submitted.Count - observed.Count;
            report["display_statistics_disjoints"] = disjointCount;
            report["display_incomparable_sync_intervals"] = incomparableSyncCount;
            report["display_sync_interval_coverage"] = submitted.Count < 2 ? (double?)null :
                (double)syncIntervals.Count / (submitted.Count - 1);
        }

        private static double Milliseconds(long ticks)
        {
            return ticks * 1000.0 / Stopwatch.Frequency;
        }

        private static Json Summarize(List<double> values, bool milliseconds)
        {
            int count = values.Count;
            var result = new Json { { "count", count } };
            if (count == 0)
                return result;
            values.Sort();
            double sum = 0;
            foreach (double value in values)
                sum += value;
            double mean = sum / count;
            result["min"] = values[0];
            result["mean"] = mean;
            result["p50"] = (values[(count - 1) / 2] + values[count / 2]) / 2;
            result["p95"] = values[(int)Math.Ceiling(count * 0.95) - 1];
            result["p99"] = values[(int)Math.Ceiling(count * 0.99) - 1];
            result["max"] = values[count - 1];
            if (milliseconds)
                result["interval_rate_hz"] = 1000 / mean;
            return result;
        }
    }
}
