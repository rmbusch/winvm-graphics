# Shared GPU with QEMU/KVM and Patched VMVGA (WDDM 2.0 / D3D11 FL `11_0`)

This workflow runs a Windows 10 or 11 x64 guest on an x86-64 Linux KVM host with full **WDDM 2.0** and **Direct3D 11 (`Feature Level 11_0` / Shader Model 5.0)** acceleration using the official Microsoft WHQL **VMware SVGA 3D** display driver (`vm3d.inf`).

Guest Direct3D commands travel through QEMU's patched `vmvga` (`vgpu=11`) device to DXVK and the host's native Vulkan driver (verified on AMD Mesa RADV). Linux retains normal use of the GPU, and Windows needs **no test signing, no custom certificates, and no Secure Boot workarounds** for the display driver.

It supports two deployment models:
- **Containerized (`dockurr/windows` v6.06+ / Omarchy):** configured with `winvm-graphics dockur`.
- **Standalone QEMU/KVM:** planned and launched with `winvm-graphics qemu --gpu vmvga`.

See [vmvga/README.md](../vmvga/README.md) for patch details and [validation/vmvga-radv/README.md](../validation/vmvga-radv/README.md) for measured results.

## 1. Host prerequisites

1. **x86-64 Linux KVM host** with read/write access to `/dev/kvm` and a hardware GPU DRM render node (`/dev/dri/renderD*`) backed by a working 64-bit Vulkan driver (for example Mesa RADV on AMD or ANV on Intel).
2. **Enable the upstream KVM VMware backdoor.** WDDM 2.0 high-priority queue negotiation passes `svga.wddm.enableHPQueue=TRUE` over QEMU's `vmport=on` VMware backdoor. Enable it persistently in the host kernel:

   ```sh
   echo 'options kvm enable_vmware_backdoor=1' | sudo tee /etc/modprobe.d/kvm-vmware-backdoor.conf
   ```

   Activate immediately without rebooting (when no KVM guests are running):

   ```sh
   # Replace kvm_amd with kvm_intel on Intel CPUs
   sudo modprobe -r kvm_amd kvm
   sudo modprobe kvm enable_vmware_backdoor=1
   sudo modprobe kvm_amd
   cat /sys/module/kvm/parameters/enable_vmware_backdoor   # expected: Y
   ```

3. **Verify host readiness:**

   ```sh
   winvm-graphics dockur status
   ```

## 2. Build patched QEMU

`vmvga/Dockerfile` fetches pinned upstream commits (`qemu-helios 11.1.1`, `qemu-windows v11.2.23`, `qemu-render v1.2.0`, `qemu-vmvga`, vetted `svga-vgpu` patches) and applies the seven local patches in `vmvga/patches/`.

### Option A: Dockur Windows container image (recommended for Docker / Omarchy)

```sh
DOCKER_BUILDKIT=1 docker build -t dockurr-windows-vmvga:local vmvga/
```

### Option B: Standalone `qemu-system-x86_64` binary

For Debian/Ubuntu-compatible hosts running QEMU directly:

```sh
DOCKER_BUILDKIT=1 docker build \
  --target binary \
  --output type=local,dest=./out \
  vmvga/
```

For distributions with different shared-library versions (for example Arch Linux or Fedora), either use the Dockur container image above or apply the same `svga-vgpu` + `vmvga/patches/*.patch` sequence inside a native host QEMU build (see `vmvga/Dockerfile`).

## 3. Configure and run

### Option A: Dockur / Docker Compose (`dockurr/windows` v6.06+)

Preview first, then apply with `--apply`. A rollback journal (`<compose>.winvm-graphics.json`) is stored beside the Compose file, and unrelated settings (including `PROTECT: "Y"`, bind mounts, `cpuset`, and ports) are preserved.

```sh
winvm-graphics dockur configure ./docker-compose.yml --gpu vmvga
winvm-graphics dockur configure ./docker-compose.yml --gpu vmvga --apply
```

Restart the container with your normal Compose command (`docker compose down && docker compose up -d`). To roll back:

```sh
winvm-graphics dockur restore ./docker-compose.yml --apply
```

On Omarchy, see [docs/omarchy.md](omarchy.md) for the root-owned `/var/lib/omarchy/windows/docker-compose.yml` path and mount-validated startup helper.

### Option B: Standalone QEMU/KVM

Run preflight first, inspect the launch plan (including the required `VMVGA_*` environment variables), and launch:

```sh
QEMU=./out/qemu-system-x86_64

winvm-graphics qemu preflight --gpu vmvga --display none --qemu-binary "$QEMU"

winvm-graphics qemu plan --gpu vmvga --display none --qemu-binary "$QEMU" \
  --disk "$HOME/vms/windows.qcow2" --disk-format qcow2 \
  --uefi-code /usr/share/OVMF/OVMF_CODE_4M.fd --uefi-vars "$HOME/vms/windows-vars.fd" \
  --network --rdp-port 13389 --persist

winvm-graphics qemu launch --gpu vmvga --display none --qemu-binary "$QEMU" \
  --disk "$HOME/vms/windows.qcow2" --disk-format qcow2 \
  --uefi-code /usr/share/OVMF/OVMF_CODE_4M.fd --uefi-vars "$HOME/vms/windows-vars.fd" \
  --network --rdp-port 13389 --persist
```

Key `--gpu vmvga` flags:
- `--vgpu {10,11}` (default `11`): SVGA3D vGPU generation.
- `--wddm {2.0,1.3}` (default `2.0`): `2.0` enables `VMVGA_CAP2_EXTRA=0x10000`, `VMVGA_HP_QUEUE=1`, and `VMVGA_GUESTINFO=svga.wddm.enableHPQueue=TRUE` with zero `VMVGA_DEVCAP_OVERRIDE`. Use `--wddm 1.3` only if debugging older guests.
- `--gbmem-mb 128..4095` (default `4095`): guest-backed VRAM size in MiB. `4095` MiB provides ample headroom for 5K2K desktops and multiple D3D11 apps.
- `--display {none,gtk,egl-headless}`: `--display none` is ideal for RDP or loopback `--vnc-display N`; DXVK renders directly via host Vulkan without requiring `egl-headless` or `virgl_render_server`.

## 4. Install the WHQL VMware SVGA 3D driver in Windows

Obtain the official **VMware Tools for Windows x64** installer from Broadcom (verified with `13.1.5-25544008`, shipping Microsoft WHQL `VMware SVGA 3D` WDDM driver `9.17.11.4` under `video_wddm\Win10\vm3d.inf`).

You do **not** need to install the full VMware Tools suite inside QEMU. Extract and install only the WHQL display driver using an elevated PowerShell prompt inside the guest:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install-vmware-svga3d.ps1 `
  -InstallerPath .\VMware-tools-13.1.5-25544008-x64.exe `
  -EnableRdpHardwareGpu -Restart
```

`-EnableRdpHardwareGpu` sets `HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services\bEnumerateHWBeforeSW = 1` so Windows Remote Desktop sessions enumerate the hardware WDDM adapter before Microsoft Basic Render Driver.

## 5. Verify guest rendering and host GPU attribution

Export `d3d11-probe.exe` on Linux (`winvm-graphics export-probe ./d3d11-probe.exe`), copy it into Windows, and run inside the guest session (console or RDP):

```powershell
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, PNPDeviceID
.\d3d11-probe.exe --list-adapters --environment vm
.\d3d11-probe.exe --environment vm --vendor 0x15ad
```

Check that:
- `selected_adapter.description` is `VMware SVGA 3D` (`vendor_id: 0x15ad`) and `feature_level` is `11_0` (`0xb000`).
- `status` is `pass` with `0` mismatches across all 1,497,600 full-frame pixels and sampled batches.
- GPU timestamps vary monotonically across workloads.

On the Linux host, while repeating the guest workload, confirm host GPU attribution:

```sh
winvm-graphics sample --qemu-pid "$(pgrep -nx qemu-system-x86_64 || pgrep -nx windows)" --seconds 5
```

Look for `"graphics_activity_observed": true` with positive `gfx` (or `render`/`rcs`) nanoseconds on the expected PCI GPU address.

Optional deep validation tools (`guest/build-vmvga-tests.ps1`):
- `d3d11-format-test.exe --vendor 0x15ad` — 41-case WARP differential test covering all six RADV-emulated formats.
- `d3d11-large-surface.exe --vendor 0x15ad --width 5120 --height 2120 --iterations 20` — verifies `>4096px` Feature Level `11_0` surfaces.

## 6. Chromium / Edge WebGL note

Chromium-based browsers (Edge, Chrome) ship a built-in GPU blocklist that marks PCI vendor `0x15AD` (`VMware SVGA 3D`) as software-only even when full D3D11 Feature Level `11_0` hardware acceleration is active. To enable hardware WebGL 2.0 / ANGLE D3D11 in Edge or Chrome inside the VM:
- Open `edge://flags/#ignore-gpu-blocklist` (or `chrome://flags/#ignore-gpu-blocklist`), set **Override software rendering list** to **Enabled**, and restart the browser; or
- Launch with `--ignore-gpu-blocklist`.

Verify at `edge://gpu` that `GL_RENDERER` reports `ANGLE (VMware, VMware SVGA 3D (0x00000405) Direct3D11 vs_5_0 ps_5_0, D3D11)`.

## Troubleshooting

- **Windows falls back to WDDM 1.3 or logs HP queue errors:** Confirm `/sys/module/kvm/parameters/enable_vmware_backdoor` reads `Y`, QEMU has `-machine q35,vmport=on`, and `VMVGA_CAP2_EXTRA=0x10000`, `VMVGA_HP_QUEUE=1`, and `VMVGA_GUESTINFO=svga.wddm.enableHPQueue=TRUE` are set.
- **Direct3D capped at Feature Level `9_3`:** Confirm you are running the patched `qemu-system-x86_64` built from `vmvga/Dockerfile` (including `0022-emulate-radv-formats.patch`) rather than stock `dockurr/windows` or unpatched `qemu-vmvga`, and confirm the WHQL `Win10\vm3d.inf` (`9.17.11.4` or newer) is active rather than an older WDDM 1.1 driver.
- **Inspecting VMVGA command-buffer diagnostics:** In Dockur, check `docker logs <container> | grep -E 'VMVGA:|CB COMMAND_ERROR'`. Healthy operation produces zero `CB COMMAND_ERROR` lines.
