# Windows 11 guest on Linux KVM with Patched VMVGA (AMD RADV): validation

A Windows 11 25H2 x64 guest ran inside `dockurr/windows:6.06` on an x86-64 Arch/Omarchy Linux host with an integrated AMD Radeon 890M (`1002:150e`, Mesa RADV) using patched Helios QEMU `11.1.1` (`vmvga/Dockerfile` + `vmvga/patches/0017b..0022`) and the official Microsoft WHQL **VMware SVGA 3D** display driver (`9.17.11.4`).

Windows booted cleanly into **WDDM 2.0** with **Direct3D 11 Feature Level `11_0` (Shader Model 5.0)** and **4095 MiB** guest-backed memory, with **zero `VMVGA_DEVCAP_OVERRIDE`** spoofing, **zero Windows test signing**, and **zero `CB COMMAND_ERROR`s**. Hardware rendering was verified over FreeRDP 3 (`xfreerdp3`) at both `1920×1168` (`/gfx:AVC444`) and `5120×2120` 5K2K (`/gfx:RFX`) sessions.

## Environment

| Component | Version / Configuration |
| --- | --- |
| Host CPU / GPU | AMD Ryzen AI 9 HX PRO 370 / AMD Radeon 890M (`1002:150e`, RDNA 3.5 iGPU) |
| Host Vulkan driver | Mesa RADV (Linux `amdgpu`, KVM `enable_vmware_backdoor=1`) |
| Container base | `dockurr/windows:6.06` (`qemux/qemu:7.50`, `qemu-render:1.2.0`) |
| Hypervisor binary | Patched Helios QEMU `11.1.1` (`qemu-windows v11.2.23`, `qemu-vmvga d5bb723f`, vetted `svga-vgpu a44d220c`, `vmvga/patches/0017b..0022`) |
| Guest OS | Windows 11 25H2 x64 |
| Guest display driver | Official Microsoft WHQL `VMware SVGA 3D` `9.17.11.4` (extracted from `VMware-tools-13.1.5-25544008-x64.exe`, `Win10\vm3d.inf`) |
| RDP policy | `bEnumerateHWBeforeSW = 1` (Terminal Services hardware GPU policy) |
| VMVGA configuration | `VGA=vmvga`, `GPU=Y`, `VGPU=11`, `VMPORT=Y`, `VMVGA_CAP2_EXTRA=0x10000`, `VMVGA_HP_QUEUE=1`, `VMVGA_GUESTINFO=svga.wddm.enableHPQueue=TRUE`, `VMVGA_GBMEM_MB=4095` |

## Results

| Check | Outcome | Notes |
| --- | --- | --- |
| Guest WDDM / Feature Level | **WDDM 2.0, D3D11 FL `11_0` (`0xb000`)** | Official WHQL driver `9.17.11.4`, Secure Boot / normal signing policy intact |
| `d3d11-probe --vendor 0x15ad` (`1920×1168` AVC444 RDP) | **exit 0, pass** | `VMware SVGA 3D` (`0x15ad`), 1,497,600 full-frame pixels / 0 mismatches, monotonic GPU timestamps |
| `d3d11-probe --vendor 0x15ad` (`5120×2120` 5K2K RDP) | **exit 0, pass** | `VMware SVGA 3D` (`0x15ad`), 1,497,600 full-frame pixels / 0 mismatches, monotonic GPU timestamps |
| `d3d11-format-test --vendor 0x15ad` (WARP differential) | **41 / 41 pass, 0 fail** | Exact pixel/byte agreement vs Microsoft WARP across `R8G8_B8G8_UNORM`, `G8R8_G8B8_UNORM`, `R32G32B32_{FLOAT,UINT,SINT,TYPELESS}` (1D/2D/3D/Cube/Array, odd-width mips, copies, linear sampling, readback, native VB) |
| `d3d11-large-surface --vendor 0x15ad --width 5120 --height 2120` | **40 / 40 pass, 0 mismatches** | Exceeds FL `9_3`'s 4096 px texture ceiling; verified columns `4095` and `4096` + corners |
| Microsoft Edge WebGL 2.0 (`--ignore-gpu-blocklist`) | **pass** | `ANGLE (VMware, VMware SVGA 3D (0x00000405) Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| Host DRM attribution (`winvm-graphics sample --qemu-pid`) | **`graphics_activity_observed: true`** | Positive AMD `drm-engine-gfx` nanoseconds attributed directly to the QEMU process on `1002:150e` |
| QEMU VMVGA command-buffer log | **0 `CB COMMAND_ERROR`s** | Clean boot, full probe, format suite, 5K2K stress, and Edge WebGL runs |

## Key engineering findings

1. **Truthful format emulation eliminates devcap spoofing.** Rather than setting `VMVGA_DEVCAP_OVERRIDE` (which lies to Windows about unsupported RADV texture formats and causes silent corruption or crashes whenever an app binds those formats), `0022-emulate-radv-formats.patch` faithfully emulates the six RADV-absent texture formats while keeping `R32G32B32_FLOAT` vertex buffers native. Every emulated path matched Microsoft WARP across 41 test cases.
2. **Real GPU timestamps work.** After fixing synchronous timestamp query polling (`0020-fix-timestamp-query-poll.patch`), `d3d11-probe` observed real monotonic GPU tick deltas across workloads rather than fixed 1 ms quantized intervals.
3. **Clean KVM VMware backdoor integration.** Enabling `options kvm enable_vmware_backdoor=1` on the host allows unprivileged/clean `vmport=on` communication with `vm3d.sys` so WDDM 2.0 high-priority queue (`VMVGA_HP_QUEUE=1`) activates reliably without kernel-patching hacks.
4. **Chromium GPU blocklist awareness.** Chromium/Edge explicitly blocklists PCI vendor `0x15AD` regardless of D3D11 feature level. Enabling `ignore-gpu-blocklist` unlocks full ANGLE D3D11 Shader Model 5.0 WebGL 2.0 inside the guest.

## Reproduce

Follow [docs/vmvga.md](../../docs/vmvga.md) (or [docs/omarchy.md](../../docs/omarchy.md) for Omarchy's Dockur deployment):

```sh
echo 'options kvm enable_vmware_backdoor=1' | sudo tee /etc/modprobe.d/kvm-vmware-backdoor.conf
DOCKER_BUILDKIT=1 docker build -t dockurr-windows-vmvga:local vmvga/
winvm-graphics dockur configure ./docker-compose.yml --gpu vmvga --apply
```

Install WHQL `Win10\vm3d.inf` in the guest with `guest/install-vmware-svga3d.ps1 -EnableRdpHardwareGpu`, then run `d3d11-probe.exe --environment vm --vendor 0x15ad`, `d3d11-format-test.exe --vendor 0x15ad`, and `winvm-graphics sample --qemu-pid <PID> --seconds 5` on the host.
