# Windows guest under VMware Workstation on a Windows host

A disposable Windows 11 24H2 guest ran the project's D3D11 executables under VMware Workstation 17.5.1 on a Windows 11 host with an AMD Radeon RX 7900 XTX. The guest had no network adapter, and the VM ran on the Windows Hypervisor Platform (`Monitor Mode: ULM`) because Hyper-V was active on the host. The same VM was cold-booted once with `mks.enable3d = "FALSE"` and once with `"TRUE"`. Nothing else in the configuration changed.

| | `mks.enable3d = FALSE` | `mks.enable3d = TRUE` |
| --- | --- | --- |
| Host renderer (vmware.log) | `Found Full Renderer: MKSBasicOps`, `svga.supports3D bool 0` | `Found Full Renderer: ISBRenderer (DX11Renderer)`, `svga.supports3D bool 1` |
| Host sandbox (mksSandbox.log) | Not written during this boot | DX12 renderer failed to start. DX11Renderer started on `AMD Radeon RX 7900 XTX` vendor=0x1002 device=0x744c |
| Guest SVGA driver | `FL11_0 (SM5) support is off` | `FL11_0 (SM5) support is on` |
| Guest PnP device | VMware SVGA 3D, `PCI\VEN_15AD&DEV_0405`, driver 9.17.6.5 | Same |
| Guest dxdiag D3D device | Microsoft Basic Render Driver 0x1414:0x008C (WARP), 0 MB dedicated | VMware SVGA 3D 0x15AD:0x0405, WDDM 1.2, DDI 11.1, FL 11_0 |
| `d3d11-probe --vendor 0x15ad` | Exit 3: no eligible hardware adapter. Only software adapters were listed, and they were rejected | **Exit 0 (pass):** three workloads, 1,497,600 fully verified pixels, zero mismatches |
| `d3d11-present --vendor 0x15ad` | Exit 3 (`no_hardware_adapter`) | Exit 8 (`display_statistics_unavailable`). All presents succeeded, but the driver supplied no usable display statistics (see below) |

## Offscreen render timings (enabled)

The guest ran `d3d11-probe.exe --environment vm --vendor 0x15ad --samples 30 --warmup 20`. Medians and p95 are in milliseconds per batch. The native row is the existing [host result](../../guest/evidence/native-radeon.json) with 7 samples.

| Workload | Guest GPU p50 / p95 | Guest CPU-observed p50 / p95 | Native GPU p50 | Native CPU-observed p50 |
| --- | ---: | ---: | ---: | ---: |
| Small 320×180 | 0.087 / 0.088 | 0.551 / 0.666 | 0.099 | 0.200 |
| Medium 960×540 | 0.249 / 0.251 | 0.619 / 0.903 | 0.250 | 0.350 |
| Large 1280×720 | 0.492 / 0.494 | 0.847 / 0.924 | 0.495 | 0.586 |

The guest's GPU timestamp intervals match native to within measurement noise. The guest's CPU-observed batch time adds about 0.26–0.35 ms per batch at the median. That cost is the submit, flush and completion round trip through the SVGA command path. A 7-sample run gave the same picture ([enabled-probe-vm.json](evidence/enabled-probe-vm.json)).

## Host GPU attribution

The renderer lines in the logs show what was configured. A separate check confirmed which physical GPU did the work. The host's `\GPU Engine(*)\Running Time` counters for the mksSandbox process were sampled twice:

| Window | mksSandbox 3D engine busy time on LUID 0x0000EA1A |
| --- | ---: |
| 8 s, guest idle | 0 |
| 16.1 s, guest running a 600-frame present test plus a 30-sample probe | 0.127 s (and 0.004 s on the copy engine) |

LUID 0xEA1A is decimal 59930. mksSandbox.log lists `AdapterLuid = 059930` for the AMD Radeon RX 7900 XTX. The duty cycle is small because the workloads are light. The point of the check is that the engine time appears only while the guest renders, and only on the Radeon.

## Presentation benchmark

`d3d11-present.exe --vendor 0x15ad --width 960 --height 540` fits the guest's 1024×768 desktop. It completed 300 measured presents in one run and 600 in another, with no retries. Submission intervals were steady near the 60 Hz reference:

| Run | Presents | Interval p50 | p95 | p99 | max | Mean rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default | 300 | 15.70 ms | 16.35 ms | 31.45 ms | 32.73 ms | 62.4 Hz |
| `--frames 600` | 600 | 15.69 ms | 16.39 ms | 31.47 ms | 32.31 ms | 62.1 Hz |

Both runs exited 8. `GetFrameStatistics` returned 293 of 300 (and 569 of 600) present IDs, but `display_refresh_interval_vblanks.count` and `display_incomparable_sync_intervals` were both 0. In `Present.cs`, that combination means `PresentRefreshCount` never advanced between consecutive observed presents. The likely cause is that the VMware WDDM 1.2 SVGA driver does not report a virtual vblank count through DXGI frame statistics. That is an inference; the raw counter values were not captured. The VM ran without an attached Workstation console window, and attaching one was not tested. The verifier now records the first and last present refresh counts and the number of consecutive IDs with unchanged counts. In that case it returns exit 8 with status display_refresh_counter_stalled. The submission percentiles remain available separately.

## Method

The [repro](repro/) folder recreates the lab from a user-supplied Windows 11 ISO and the `windows.iso` that ships with Workstation. Nothing is downloaded. [build-lab.ps1](repro/build-lab.ps1) builds a VM with BIOS firmware, an NVMe disk, no network adapter and no host integration channels. It uses an unattended install with the TPM, Secure Boot, RAM and CPU checks bypassed and Microsoft's generic non-activating Windows 11 Pro key. The guest password is random and stays in the lab folder. A first-logon script installs VMware Tools silently and reboots.

[run-3d-case.ps1](repro/run-3d-case.ps1) `-Mode disabled|enabled -GuestBuild <guest\build>` does the following:

1. Edits only `mks.enable3d` and cold-boots the VM headless with `vmrun -T ws`.
2. Waits for VMware Tools and the auto-logon desktop.
3. Runs dxdiag and the two executables in the interactive session through `vmrun runProgramInGuest -interactive`, wrapping each in `cmd /v:on /c` so that stdout, stderr and the exit code come back as files.
4. Copies back the host logs, including mksSandbox.log, but only if that file was rewritten during this boot.

Operational notes:

- When launched directly through `vmrun runProgramInGuest`, `powershell.exe -Command "..."` exited 1 because of quoting. `dxdiag.exe /x` exited 127 without writing its file. Both worked through `cmd /c` (dxdiag needed `start "" /wait`).
- Guest programs run with the auto-logon user's filtered, medium-integrity token. The D3D11 executables need nothing more.
- `vmrun checkToolsState` may report `installed` rather than `running` on a ready guest. The driver treats either as ready, then waits for `explorer.exe`.

## Evidence

- Guest JSON, each saved unchanged: [disabled probe list](evidence/disabled-probe-list.json), [disabled probe](evidence/disabled-probe-vm.json), [disabled present](evidence/disabled-present-vm.json), [enabled probe list](evidence/enabled-probe-list.json), [enabled probe](evidence/enabled-probe-vm.json), [enabled probe, 30 samples](evidence/enabled-probe-vm-30samples.json), [enabled present](evidence/enabled-present-vm.json), [enabled present, 600 frames](evidence/enabled-present-vm-600frames.json)
- [Guest adapter inventory](evidence/guest-adapter-inventory.json): dxdiag and PnP data for both boots
- [Host log excerpts](evidence/host-log-excerpts.txt): vmware.log and mksSandbox.log lines for both boots

The guest computer name `WINVMGFXLAB` belongs to the disposable lab VM. The published files contain no host name, host paths or credentials, and no OS or VMware Tools files.
