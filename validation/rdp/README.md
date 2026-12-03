# D3D11 GPU selection inside a Windows RDP session (VMware Workstation lab)

This was a diagnostic for a remote-desktop workflow. A disposable Windows 11 24H2 guest ran under VMware Workstation 17.5.1 on a Windows 11 host with an AMD Radeon RX 7900 XTX (WHP, `Monitor Mode: ULM`, `mks.enable3d = "TRUE"`). It is the same VM as [windows-host](../windows-host/README.md). A headless FreeRDP 3 client (`xfreerdp3` under Xvfb, 1280×800) authenticated with NLA from a disposable Ubuntu 24.04 VM on a private host-only segment. The project's D3D11 executables then ran **inside that RDP session**.

Windows applications could select an accelerated D3D11 adapter inside this authenticated FreeRDP session. The Linux KVM console used a different host and guest graphics stack. FreeRDP on Dockur/Yttrium remains untested. [Linux KVM measurements](../kvm-linux/README.md)

## Result

| Run (in-session process) | Session | `bEnumerateHWBeforeSW` | Adapters listed | Probe (`--vendor 0x15ad`) | Present (300 frames) |
| --- | --- | --- | --- | --- | --- |
| RDP, default policy | `rdp-tcp#0`, ID 1, `SM_REMOTESESSION=1` | not set | 2 × VMware SVGA 3D (0x15AD:0x0405), WARP rejected | **exit 0**, 1,497,600 full-check pixels, 0 mismatches | exit 8 `display_refresh_counter_stalled`, 32.0 Hz |
| RDP, policy enabled, fresh logon | `rdp-tcp#0`, ID 4 | 1 | same | **exit 0**, 0 mismatches | exit 8, 32.0 Hz |
| RDP, policy disabled, fresh logon | `rdp-tcp#0`, ID 5 | 0 | same | **exit 0**, 0 mismatches | exit 8, 32.0 Hz |
| Console (comparison, after reboot) | `console`, ID 1, `SM_REMOTESESSION=0` | not set | 1 × VMware SVGA 3D, WARP rejected | **exit 0**, 0 mismatches | exit 8 `display_refresh_counter_stalled`, 62.2 Hz |

- In every run, the probe and the present benchmark created their device on `VMware SVGA 3D`, vendor `0x15AD`, FL 11_0. They verified the device LUID and vendor. `remote` (the DXGI remote flag) was false. Microsoft Basic Render Driver was enumerated, and the probe rejected it as software.
- The session evidence is in `*-session.json`. It records `ProcessIdToSessionId` for the process, `SM_REMOTESESSION`, `qwinsta`, the policy value and the NLA setting. In the first RDP run, the RDP logon took over the auto-logon user's session 1, so `console` became the separate idle session 3. The policy runs used fresh RDP logons, sessions 4 and 5. No probe ran in session 0.
- **The RDP hardware-adapter policy made no observable difference.** Enumeration, selection and pixel results were the same for not set, 1 and 0. This guest is a Windows 11 client SKU. The policy might still change what DWM uses to compose the remote desktop. That was not measured.
- Inside RDP, DXGI listed a second `VMware SVGA 3D` entry. Its LUID changed with each RDP session (0x16DC62, 0x280AA4, 0x322D96), while the first entry stayed 0x7B48. The console listed one. The probe picks the first eligible entry. This observation was not investigated further.

### Link to the host GPU

`vmware.log` shows `Found Full Renderer: ISBRenderer (DX11Renderer)` and `svga.supports3D bool 1`. `mksSandbox.log` shows DX11Renderer using `AMD Radeon RX 7900 XTX`, `AdapterLuid = 059930` (0xEA1A). While the RDP session ran a 30-sample probe and a 600-frame present, the host's `\GPU Engine(pid_<mksSandbox>_*)\Running Time` for this VM rose by 0.196 s on the 3D engine and 0.002 s on the copy engine of LUID 0xEA1A. During an idle window with the session connected it rose by 0.0003 s. No other engine of the process moved. See [host-and-network-evidence.txt](evidence/host-and-network-evidence.txt).

### Offscreen timings (ms per batch, p50)

| Workload | RDP GPU (30 samples) | RDP CPU-observed | Console GPU (7 samples) | Console CPU-observed |
| --- | ---: | ---: | ---: | ---: |
| Small 320×180 | 0.087 | 0.542 | 0.088 | 0.581 |
| Medium 960×540 | 0.249 | 0.627 | 0.251 | 0.659 |
| Large 1280×720 | 0.492 | 0.874 | 0.497 | 0.914 |

Median offscreen batch times were similar in this RDP session and the single console run. The first 7-sample RDP run had a medium-workload median of 0.378 ms.

### Presentation benchmark (current build, counter diagnostics)

| Session | Measured presents | Submission p50 / p95 / p99 / max (ms) | Rate | Present IDs observed | Refresh count first→last | Unchanged-refresh intervals | Status |
| --- | ---: | --- | ---: | ---: | --- | ---: | --- |
| RDP (3 runs, 960×540 window on a 1280×800 desktop) | 300 | 31.25 / 31.8–32.0 / 32.1 / 32.2–33.0 | 32.0 Hz | 299 | 0 → 0 | 298 | exit 8 `display_refresh_counter_stalled` |
| Console (1024×768 desktop) | 300 | 15.72 / 16.90 / 31.63 / 33.59 | 62.2 Hz | 262 | 0 → 0 | 224 | exit 8 `display_refresh_counter_stalled` |

- All presents succeeded, with no retries. The visibility checks passed in both session types, so the benchmark window was unoccluded on the RDP desktop.
- With the VMware WDDM driver, DXGI `PresentRefreshCount` stayed at 0 in both RDP and console. The benchmark now reports this as its own status, so only `submission_interval_ms` describes pacing in this guest.
- In RDP, submission paced at about 32 Hz, roughly half the console rate. That fits the Windows RDP default desktop frame-rate limit, but this was inferred, not tested. Neither the client codec nor `DWMFRAMEINTERVAL` was changed or recorded.
- The 600-frame RDP run reached the tested build’s fixed 20-second deadline. The subsequent benchmark uses a 32-second deadline for 600 frames with the default warmup. [Recorded RDP timeout](evidence/rdp-load-present-600frames.json)

## Method

1. Both lab VMs were powered off and snapshotted. Each `.vmx` was backed up.
2. The Windows guest got one e1000e NIC on the existing VMware host-only network (VMnet1) and a DHCP address on that segment. It had no other NIC. The Ubuntu VM got a second NIC on VMnet1 with a static address outside the DHCP pool. Its existing NAT NIC was used only to install `freerdp3-x11` and `xvfb`. Host adapters and VMware network settings were not changed.
3. The Windows guest accepted NLA with TLS. Its built-in broad Remote Desktop firewall rules stayed disabled. Temporary TCP and UDP 3389 rules allowed only the host-only client address. The port was reachable from that client.
4. A headless FreeRDP client connected with NLA at 1280×800. A temporary mode-0600 argument file held the generated lab credentials.
5. An interactive scheduled task in the active RDP session ran the guest probes. It captured session identity, a D3D11 adapter inventory, pixel verification and the optional presentation benchmark. The results were copied out using VMware guest operations.
6. Between trials the lab applied or removed the Windows RDP hardware-adapter policy and used a fresh logon. After the last policy test, Windows rebooted for the console comparison.
7. Cleanup: the client and both VMs were shut down. Both VMs were reverted to their snapshots, and the snapshots were deleted. Both `.vmx` files were restored byte-identical to their backups, with no NIC on the Windows guest and the Ubuntu guest on its original single NAT NIC. Afterwards the host could not reach the guest's port 3389.

The executables came from `guest/build` at trial time: `d3d11-probe.exe` SHA-256 `8397B978228710F0DDEF76C2113101D14C96D47E3BD086C75215D171A1678100` and `d3d11-present.exe` SHA-256 `24B0CB6360C7B9BE9EE95BF739E98886B364B52B91256E9A201A5429051E2125`. Both were built with `build.ps1` and `build-present.ps1`, and this present build reports `display_refresh_counter_stalled`. `guest/build/d3d11-probe.exe` was rebuilt after the trial, and its current hash differs.

## Limitations

- This used a VMware SVGA 3D virtual GPU with the host's DX11 renderer. It says nothing about the Dockur, QEMU or KVM display stacks, virtio-gpu, or GPU passthrough.
- There was one guest, one host GPU and one RDP client, a FreeRDP 3 build under Xvfb. The negotiated RDP graphics mode and codec, client decode or display, and end-to-end latency were not measured. The present statistics stop at the guest's DXGI presentation path.
- The DXGI frame statistics carry no usable vblank counter on this driver. Pacing figures are submission intervals.
- RDP timings come from three runs, and the console figures come from a single run.
- The host-only addresses are lab-private. The guest name `WINVMGFXLAB` belongs to the disposable VM, and the lab account name is replaced with `lab-user` in the evidence.

## Repeat the guest measurement

Place both exported executables beside `in-session.ps1` in a writable Windows directory. From the authenticated RDP desktop, run `powershell.exe -NoProfile -File .\in-session.ps1 -Tag rdp1 -Vendor 0x15ad`. Use `0x1af4` for Yttrium. A new folder named after the tag holds the session identity, adapter inventory, pixel results and separate presentation result. Use a fresh tag for each run. Review the session and account identifiers before sharing those files. [In-session script](repro/in-session.ps1)

## Evidence

- RDP, default policy: [session](evidence/rdp-default-session.json), [adapters](evidence/rdp-default-probe-list.json), [probe](evidence/rdp-default-probe-vm.json), [present](evidence/rdp-default-present-vm.json), [video controllers](evidence/rdp-default-video.json), [30-sample probe](evidence/rdp-load-probe-vm-30samples.json), [600-frame present](evidence/rdp-load-present-600frames.json)
- RDP, policy 1: [session](evidence/rdp-policy-enabled-session.json), [adapters](evidence/rdp-policy-enabled-probe-list.json), [probe](evidence/rdp-policy-enabled-probe-vm.json), [present](evidence/rdp-policy-enabled-present-vm.json)
- RDP, policy 0: [session](evidence/rdp-policy-disabled-session.json), [adapters](evidence/rdp-policy-disabled-probe-list.json), [probe](evidence/rdp-policy-disabled-probe-vm.json), [present](evidence/rdp-policy-disabled-present-vm.json)
- Console: [session](evidence/console-session.json), [adapters](evidence/console-probe-list.json), [probe](evidence/console-probe-vm.json), [present](evidence/console-present-vm.json)
- [Host logs, attributable GPU-engine counters, and guest RDP and firewall state](evidence/host-and-network-evidence.txt)
