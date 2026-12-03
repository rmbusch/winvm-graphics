# Windows x64 D3D11 presentation benchmark

Build on Windows 10 or 11 x64 with .NET Framework 4.8 or later. Run the executable from an unlocked Windows desktop and keep its window visible until it closes. The animated shader draws into a windowed D3D11 flip-model swap chain. The benchmark leaves the desktop display mode alone.

Run these commands from `guest` in PowerShell.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-present.ps1
.\build\d3d11-present.exe --vendor 0x1002
```

Run these commands from `guest` to cross-compile the Windows executable with Mono on Linux.

```sh
mkdir -p build
mcs -warnaserror+ -optimize+ -unsafe+ -platform:x64 -target:exe \
  -out:build/d3d11-present.exe -resource:Present.hlsl,Present.hlsl \
  -r:System.Drawing.dll -r:System.Windows.Forms.dll -r:System.Web.Extensions.dll \
  D3D11.cs PresentGraphics.cs PresentWindow.cs Present.cs
```

`--vendor` accepts a decimal or `0x`-prefixed PCI vendor ID. Omit it to select the first enumerated hardware adapter that can create a D3D11 feature level 11 device. The executable verifies the device's adapter LUID and vendor ID. It depends on Windows DXGI, D3D11, and `d3dcompiler_47.dll` at runtime. The offscreen probe has its own executable and build.

| Option | Default | Range |
| --- | ---: | ---: |
| `--width` | 960 | 320–3840 pixels |
| `--height` | 540 | 240–2160 pixels |
| `--warmup` | 30 | 0–120 successful presents |
| `--frames` | 300 | 2–600 successful measured presents |

The client area must fit the primary display's work area. The benchmark starts centered and can try two corners before sampling if a desktop window obscures it. It checks nine points in its client area during the run, alongside minimized, cloaked, and input-desktop checks. Small or transient overlays can fall between these checks. The polling loop has a 20-second minimum deadline. Longer samples allow five seconds for setup and display statistics plus one second per 24 requested presents, including warmup, rounded up. The JSON records `timeout_seconds`. A watchdog ends stalled native calls two seconds later.

## Reading the JSON

Each invocation writes one JSON object to stdout. At 60 Hz the default measured presents span about five seconds. `target_hz` is a 60 Hz reference and `target_frame_interval_ms` is its 16.67 ms interval. `Present` uses sync interval 1, so timing follows the existing desktop presentation cadence. Keep the desktop refresh setting comparable across runs.

| Field | Measurement |
| --- | --- |
| `submission_interval_ms` | Monotonic QPC intervals between successful `Present` returns. The first measured return establishes the baseline. Pacing, rendering, and retry delays can contribute to these intervals. |
| `display_refresh_interval_vblanks` | Steps in DXGI `PresentRefreshCount` for consecutive observed measured present IDs. A value of 2 represents two refreshes between those images. |
| `display_sync_interval_ms` | DXGI `SyncQPCTime` intervals for consecutive observed measured present IDs with strictly increasing timestamps and equal sync and present refresh steps. DXGI timestamps approximate the display sync cadence. |
| `display_unobserved_present_ids` | Successful measured submissions absent from the statistics snapshots. A skipped snapshot and a dropped present can both produce an unobserved ID. |
| `display_sync_interval_coverage` | Number of usable display sync intervals divided by the number of measured submission intervals. |

Interval summaries report count, minimum, mean, median (`p50`), nearest-rank `p95` and `p99`, and maximum. Millisecond summaries also report `interval_rate_hz`, calculated as 1,000 divided by the mean interval. Each display summary excludes missing IDs and disjoint spans. Use its coverage and refresh interval counts alongside the percentiles. Display statistics come from the Windows desktop presentation path and do not measure panel scanout, frame latency, or remote client delivery.

| Exit | JSON status | Meaning |
| ---: | --- | --- |
| 0 | `pass` or `help` | Completed the requested sample with at least 90% display sync interval coverage, or printed help. Compare measured timings to your performance requirements. |
| 2 | `invalid_arguments` | Invalid option or value. |
| 3 | `no_hardware_adapter` | No matching hardware adapter could create a suitable device, or device identity verification failed. |
| 4 | `runtime_error` | Windows, D3D11, DXGI, or timing error. |
| 5 | `noninteractive` or `window_unavailable` | The session cannot access an active desktop, or the requested window cannot fit. |
| 6 | `occluded` | The visibility check or DXGI found an obscured, hidden, or minimized benchmark window. |
| 7 | `timeout` | The run or its watchdog reached the deadline. |
| 8 | `display_statistics_unavailable` | Submission completed with insufficient usable display statistics. The report retains submission timing and any observed display evidence. |
| 8 | `display_refresh_counter_stalled` | DXGI returned consecutive present IDs with an unchanged refresh counter and no usable refresh increments. Use `submission_interval_ms` for the application's submission cadence. |
| 9 | `cancelled` | The user closed the benchmark window. |

The display interval calculations follow the DXGI flip-model distinction between [`PresentRefreshCount` and `SyncRefreshCount`](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/dxgi-flip-model#frame-synchronization-of-dxgi-flip-model-apps).
