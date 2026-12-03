# Omarchy Windows VM graphics (Patched VMVGA and Venus)

**Status as of 2026-12-03, x86-64.** Omarchy's stock Windows VM runs `dockurr/windows` with a 2D VirtIO adapter and connects over FreeRDP (`xfreerdp3`). Two 3D shared-GPU paths exist on `dockurr/windows:6.06`:

1. **Patched VMVGA (`vgpu=11` → DXVK → Vulkan/RADV) + WHQL VMware SVGA 3D — Verified on Omarchy.** Tested on an AMD Radeon 890M (`1002:150e`, Mesa RADV) with Windows 11 25H2 over FreeRDP 3 at both `1920×1168` (`/gfx:AVC444`) and `5120×2120` 5K2K (`/gfx:RFX`). Delivers full **WDDM 2.0** and **Direct3D 11 Feature Level `11_0` (Shader Model 5.0)** with the official Microsoft WHQL `VMware SVGA 3D` (`9.17.11.4`) driver, **zero Windows test signing**, **zero devcap spoofing**, **41/41 WARP differential format checks passing**, and **zero `CB COMMAND_ERROR`s**. [VMVGA setup guide](vmvga.md) · [VMVGA/RADV validation](../validation/vmvga-radv/README.md)
2. **Dockur built-in VirtIO-GPU Venus + experimental Yttrium driver — Unverified over FreeRDP.** `dockurr/windows:6.06` ships an opt-in Venus renderer, but the experimental test-signed Yttrium guest driver requires Windows test signing and remains unverified inside an Omarchy Windows 11 FreeRDP session. [Omarchy v4.5.0](https://github.com/omacom/omarchy/releases/tag/v4.5.0) · [Omarchy v4.6.0-rc3](https://github.com/omacom/omarchy/releases/tag/v4.6.0-rc3) · [Dockur v6.06](https://github.com/dockur/windows/releases/tag/v6.06)

## Recommended Omarchy setup: Patched VMVGA (WDDM 2.0, WHQL)

This keeps Omarchy's existing `/var/lib/omarchy/windows/docker-compose.yml` structure, `PROTECT: "Y"` safety flag, `0640` permissions, and pinned per-user bind mounts (`~/.windows` → `/storage`, `~/Windows` → `/shared`).

1. **Enable host KVM VMware backdoor:**

   ```sh
   echo 'options kvm enable_vmware_backdoor=1' | sudo tee /etc/modprobe.d/kvm-vmware-backdoor.conf
   # Stop any running VM first, then reload kvm (use kvm_intel on Intel CPUs) or reboot:
   sudo modprobe -r kvm_amd kvm && sudo modprobe kvm enable_vmware_backdoor=1 && sudo modprobe kvm_amd
   ```

2. **Build the local patched Dockur image** from this repository:

   ```sh
   DOCKER_BUILDKIT=1 docker build -t dockurr-windows-vmvga:local vmvga/
   ```

3. **Back up `~/.windows` while the VM is stopped**, then preview and apply the Compose update with `winvm-graphics dockur`:

   ```sh
   sudo docker-compose -f /var/lib/omarchy/windows/docker-compose.yml down
   cp -a --reflink=auto --sparse=always ~/.windows ~/.windows.pre-gpu-backup

   sudo winvm-graphics dockur configure /var/lib/omarchy/windows/docker-compose.yml --gpu vmvga
   sudo winvm-graphics dockur configure /var/lib/omarchy/windows/docker-compose.yml --gpu vmvga --apply
   ```

   Start the VM using Omarchy's normal launcher (or `sudo PKEXEC_UID="$(id -u)" /usr/bin/omarchy-windows-vm __priv up`) so Omarchy validates the per-user bind mounts.

4. **Install the official WHQL `VMware SVGA 3D` display driver** inside Windows using `guest/install-vmware-svga3d.ps1 -InstallerPath ... -EnableRdpHardwareGpu -Restart`, then verify inside the FreeRDP session with `d3d11-probe.exe --environment vm --vendor 0x15ad`. See [docs/vmvga.md](vmvga.md) for Chromium/Edge `ignore-gpu-blocklist` and host `winvm-graphics sample` verification.

To roll back to Omarchy's stock 2D VirtIO configuration at any time:

```sh
sudo docker-compose -f /var/lib/omarchy/windows/docker-compose.yml down
sudo winvm-graphics dockur restore /var/lib/omarchy/windows/docker-compose.yml --apply
```

## What Omarchy launches

- The v4.5.0 stable and v4.6.0-rc3 launchers generate a single root-owned `/var/lib/omarchy/windows/docker-compose.yml` for the `windows` service and `omarchy-windows` container. It requests `dockurr/windows` without a tag, Windows 11, and a raw QEMU `-rtc` argument. Docker gets `/dev/kvm`, `/dev/net/tun` and `NET_ADMIN`. There is no render-node mapping or GPU opt-in. Dockur normally uses an internal TAP/NAT network with a VirtIO NIC, with a user-mode fallback. Omarchy publishes TCP 8006 for the protected web console and TCP/UDP 3389 for RDP, all on loopback. The launcher connects with `xfreerdp3` to `127.0.0.1:3389` with `/gfx:AVC444`. [Omarchy Compose writer](https://github.com/omacom/omarchy/blob/v4.5.0/bin/omarchy-windows-vm#L708-L737) · [FreeRDP launch](https://github.com/omacom/omarchy/blob/v4.6.0-rc3/bin/omarchy-windows-vm#L1476-L1506) · [Dockur base networking](https://github.com/qemus/qemu/blob/v7.50/src/network.sh)
- Docker sees protected per-user bind anchors for `~/.windows` as `/storage` and `~/Windows` as `/shared`. Dockur serves the latter to the guest over SMB. The standard modern guest uses a raw VirtIO-SCSI disk and 4 MiB OVMF code/vars under `/storage`. Plain `windows` mode uses the non-Secure-Boot firmware pair. Dockur can persist `windows_secure` for a manual or aborted Windows 11 installation, with Microsoft-keyed OVMF and an emulated TPM. Keep the disk, firmware variables and any TPM state together when copying a guest for testing. [Omarchy manual](https://github.com/omacom/omarchy/blob/v4.6.0-rc3/manual/28-windows-vm.md) · [Dockur storage settings](https://github.com/dockur/windows/blob/v6.06/docs/environment.md#storage) · [Boot mode selection](https://github.com/dockur/windows/blob/v6.06/src/install.sh#L425-L450) · [OVMF and TPM](https://github.com/qemus/qemu/blob/v7.50/src/boot.sh)

## Dockur builds and the renderer

| Docker Hub release | amd64 QEMU and display |
| --- | --- |
| `6.06` (2026-10-05) | Based on `qemux/qemu:7.50`, with the system executable replaced by `qemux/qemu-windows:11.2.23` (Helios QEMU **11.1.1**, OpenGL and virglrenderer enabled). Default `GPU=N`, `VGA=virtio` and `DISPLAY=web` produce `-device virtio-vga` and `-display vnc=:0,websocket=unix:…`. With `GPU=Y`, the Windows display script produces `-display egl-headless,rendernode=…` and `-device virtio-vga-gl` with `blob=true`, `venus=true` and a 4 GiB default aperture. The web console then uses an additional `-vnc` argument. [Dockerfile](https://github.com/dockur/windows/blob/v6.06/Dockerfile) · [QEMU build](https://github.com/qemus/qemu-windows/blob/v11.2.23/Dockerfile) · [Display script](https://github.com/dockur/windows/blob/v6.06/src/display.sh) |
| `6.05` (2026-08-21) | Inherits Debian QEMU **11.1.0** (`1:11.1.0+ds-2`) from `qemux/qemu:7.48`. The inherited default emits `-vga virtio` and the web VNC display. Its experimental GPU switch can select `virtio-vga-gl` and EGL headless. The published image lacks Vulkan ICD manifests, and its display script omits blob, aperture and Venus properties. [Dockerfile](https://github.com/dockur/windows/blob/v6.05/Dockerfile) · [Base build](https://github.com/qemus/qemu/blob/v7.48/Dockerfile) · [Base display script](https://github.com/qemus/qemu/blob/v7.48/src/display.sh) |

Docker Hub resolved `latest` and `6.06` to the same amd64 manifest, `sha256:59f8bed19cfd49cf1701debe34f9df6311e61a4e2ae68aa9f41206e2184e31cc`, on the assessment date. The published image contains the QEMU build above and the standard WHQL `viogpudo` display-only driver. A running Omarchy install can still be using an older locally cached image. The v6.06 base provides OVMF `2026.05-2` and `qemu-render` 1.2.0 with Mesa 26.1.6 and a Venus-enabled virglrenderer 1.3.0 build. [Docker Hub tags](https://hub.docker.com/r/dockurr/windows/tags) · [Base Dockerfile](https://github.com/qemus/qemu/blob/v7.50/Dockerfile) · [Renderer Dockerfile](https://github.com/qemus/qemu-render/blob/v1.2.0/Dockerfile) · [Guest driver selection](https://github.com/dockur/windows/blob/v6.06/src/install.sh#L1431-L1480)

## Compatibility and integration

- **Host and guest prerequisites.** Dockur needs read/write access to the selected DRM render node and working EGL/GBM and Vulkan userspace inside the container. The image supplies AMD RADV and Intel Vulkan ICDs. Dockur checks the selected device and Vulkan external-memory support, requires Linux 6.13+ for host blobs, and applies an additional Linux 6.16+/KVM guest-PAT check on certain Intel CPU/GPU combinations. For NVIDIA, Dockur expects matching proprietary userspace via NVIDIA Container Toolkit. Yttrium's November alpha requires its matching Flatpak on NVIDIA and lists EGL headless as unsupported with that build, so Dockur's NVIDIA checks do not establish Yttrium compatibility. The alpha requires Secure Boot off, Windows test signing and the Yttrium driver in the guest. Its upstream qualification target is Windows 10 x64 on Intel Arc A580. [Dockur host checks](https://github.com/dockur/windows/blob/v6.06/src/display.sh#L667-L1074) · [Yttrium November alpha](https://github.com/arehnman/yttrium-virtio-gpu/tree/yttrium-experimental-2026-11-02)
- **An explicit Compose merge is viable for a disposable Intel or AMD test.** Pin the v6.06 amd64 image and assess Dockur's own `GPU`, `RENDERNODE` and `RAM_BACKEND=memfd` settings with the required device mapping. The shared memfd matches Yttrium's host memory requirement. Omarchy calls `docker-compose -f "$COMPOSE_FILE"` for its lifecycle, so a neighboring override file has no effect on that launcher. A managed integration would need a root-owned Compose edit or an explicit root-owned second file used consistently by the lifecycle commands. Use a disposable guest or a copy made after shutdown. FreeRDP can use the same loopback endpoint on an isolated test host. [Dockur environment options](https://github.com/dockur/windows/blob/v6.06/docs/environment.md) · [Shared memory arguments](https://github.com/qemus/qemu/blob/v7.50/src/config.sh#L42-L61) · [Omarchy Compose invocation](https://github.com/omacom/omarchy/blob/v4.6.0-rc3/bin/omarchy-windows-vm#L90-L120) · [Docker Compose merge](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/)
- **A renderer patch is feasible if testing identifies a defect.** Dockur sources `/run/display.sh`, so a derived image or a root-owned, read-only bind at that path can supply a version-matched script patch. `ARGUMENTS` appends flags to the generated command line and can introduce competing GPU or display definitions. A change to compiled renderer behavior calls for a matched QEMU/virglrenderer build in the image. The current binary links to the runtime virglrenderer and Dockur uses Helios-specific device properties. Start with the shipped v6.06 backend. [Dockur entry point](https://github.com/dockur/windows/blob/v6.06/src/entry.sh) · [QEMU argument assembly](https://github.com/qemus/qemu/blob/v7.50/src/config.sh#L352-L359) · [QEMU build verification](https://github.com/qemus/qemu-windows/blob/v11.2.23/Dockerfile)

## Measure laptop battery use

The Linux guest test used a headless workstation and a discrete Radeon. It establishes that guest D3D11 rendering reached that GPU. Laptop energy use, video-engine acceleration and FreeRDP efficiency need separate measurements. [Linux guest results](../validation/kvm-linux/README.md)

1. **Isolate the change.** Use the same Windows build, content, display brightness, resolution, refresh rate, power profile and CPU affinity on battery. Start with the existing Omarchy VM and `sdl-freerdp3`. Then enable guest 3D on a disposable copy and repeat with the same RDP client, codec settings and window size. A local QEMU console can be a third comparison. Record a VM-off host idle measurement as a reference.
2. **Measure useful work and idle separately.** After warmup, run a static document, the same document with the viewer hidden, repeatable scrolling, and the same local video at the same resolution and cadence. Record dropped frames or visible stalls along with energy. Use 10–15 minute intervals, alternate configurations and repeat each at least three times. Hold updates, screen dimming and unrelated workloads consistent. Close the D3D11 and presentation benchmarks during battery measurements.
3. **Read total battery energy.** Inspect `/sys/class/power_supply/BAT*/status` and `energy_now` while discharging. Record start/end energy and elapsed time. Mean watts = (start µWh − end µWh) × 3600 / (1,000,000 × elapsed seconds). Sum the energy deltas for multiple discharging packs. If only `power_now` is available, average regularly spaced readings in µW and divide by 1,000,000. Charge-only counters use µAh and require voltage for conversion. Compare the differences against the run-to-run spread. [Linux power supply units](https://docs.kernel.org/power/power_supply_class.html)
4. **Attribute differences.** Inside the actual RDP session, check the rendering adapter. For video, record the active decoder from `edge://media-internals` when using Edge. For AVC remote encoding, inspect the current connection's `RemoteDesktopServices-RdpCoreTS/Operational` log for event 170 identifying hardware encoding. Identify how the FreeRDP client decodes its stream separately. On the host, graphics and video-engine activity can corroborate a path. Package power and `gpu_busy_percent` cover only parts of the laptop. GFXOFF refers to the AMD graphics engine and its telemetry varies by ASIC. [Microsoft video decoder diagnostics](https://learn.microsoft.com/en-us/troubleshoot/microsoft-edge/development/video-playback-issues) · [Microsoft RDP encoding diagnostics](https://learn.microsoft.com/en-us/azure/virtual-desktop/graphics-enable-gpu-acceleration) · [AMDGPU power telemetry](https://docs.kernel.org/gpu/amdgpu/thermal.html)

A local viewer can avoid RDP encoding and decoding. Host-visible Venus memory alone does not establish zero-copy presentation or direct scanout by the Wayland compositor. A viewer should avoid redundant redraws when idle or hidden while allowing guest rendering, fences and background work to progress. The matching Yttrium QEMU build includes a fix for guests stalling when a window is hidden. [QEMU DMA-BUF display interface](https://www.qemu.org/docs/master/interop/dbus-display.html) · [Yttrium display behavior](https://github.com/arehnman/yttrium-virtio-gpu/tree/yttrium-experimental-2026-11-02#linux-host-setup)

## Check an existing RDP session

For the verified patched VMVGA stack on Omarchy, run inside the open Windows FreeRDP session:

```powershell
Get-PnpDevice -Class Display -PresentOnly | Select-Object Status,FriendlyName,InstanceId
.\d3d11-probe.exe --list-adapters --environment vm
.\d3d11-probe.exe --environment vm --vendor 0x15ad
```

Look for `VMware SVGA 3D` (`VEN_15AD&DEV_0405`), `feature_level: 11_0`, and `0` pixel mismatches.

If testing the experimental VirtIO-GPU Venus / Yttrium path instead, replace `--vendor 0x15ad` with `--vendor 0x1af4` (`VEN_1AF4&DEV_1050`) and check `vulkaninfo --summary` for a `Virtio-GPU Venus (...)` device naming the intended host GPU. Confirm the running image digest, QEMU command line and selected render node on the host before attributing a pass to hardware acceleration. AVC444 describes RDP transport encoding. If the probe sees only a software adapter inside an RDP session, confirm the Windows Terminal Services hardware GPU policy (`bEnumerateHWBeforeSW = 1`) is set and compare with a guest console test. [VMVGA/RADV validation](../validation/vmvga-radv/README.md) · [FreeRDP guest evidence](../validation/rdp/README.md) · [Linux KVM evidence](../validation/kvm-linux/README.md) · [Microsoft WDDM session behavior](https://learn.microsoft.com/en-us/windows/win32/termserv/consoles-vs-terminals#wddm-graphics-adapters-and-terminals)
