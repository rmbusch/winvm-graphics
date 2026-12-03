# Patched `qemu-vmvga` build (WDDM 2.0, Direct3D 11 FL `11_0`)

This directory builds a patched Helios QEMU `11.1.1` binary with `vmvga` vGPU11 (`DXVK` → host Vulkan) enabled for full Windows WDDM 2.0 and Direct3D 11 (`Feature Level 11_0` / Shader Model 5.0) acceleration using the official Microsoft WHQL **VMware SVGA 3D** guest driver (`vm3d.inf`), without Windows test signing or device-capability spoofing.

See [docs/vmvga.md](../docs/vmvga.md) for the complete host, guest, standalone QEMU, and Dockur setup guide.

## What the patch stack fixes

Stock `qemus/qemu-vmvga` + DXVK on AMD Mesa RADV hits three gates when paired with the WHQL VMware SVGA 3D WDDM 2.0 driver (`9.17.11.4`):

1. **RADV missing D3D11 mandatory texture formats:** RADV does not natively expose `R8G8_B8G8_UNORM`, `G8R8_G8B8_UNORM`, or `R32G32B32_{FLOAT,UINT,SINT,TYPELESS}` as Vulkan sampled images. Without truthful support, Windows caps Direct3D at Feature Level `9_3` (4096 px max texture, no SM 5.0).
2. **Command-buffer and query edge cases under WDDM 2.0:** `SVGA_3D_CMD_DX_CLEAR_RENDERTARGET_VIEW_REGION`, `SVGA_3D_CMD_DX_CLEAR_DEPTHSTENCIL_VIEW_REGION`, empty-box predicated copies, clear loop counters, and timestamp query polling during synchronous D3D11 queries.
3. **High-priority queue & guest-backed VRAM sizing:** WDDM 2.0 requires `CAP2_EXTRA=0x10000` (`SVGA_CAP2_EXTRA_REGS`), `VMVGA_HP_QUEUE=1`, `svga.wddm.enableHPQueue=TRUE` via VMware backdoor (`vmport=on` + host `kvm.enable_vmware_backdoor=1`), and configurable `VMVGA_GBMEM_MB` (up to `4095` MiB) for large / 5K2K surfaces.

### Upstream base and vetted patches

- **QEMU:** `winboat-org/qemu-helios` (`helios-11.1.1`) + `qemus/qemu-windows` (`v11.2.23`, commit `21b0444a`) + `qemus/qemu-render` (`v1.2.0`)
- **SVGA3D vGPU11 device:** `qemus/qemu-vmvga` (commit `d5bb723f`) + vetted `BirchWoodGod/svga-vgpu` patches `0001`, `0002`, `0004`–`0007`, `0009`–`0017` (commit `a44d220c`)

### Local patches (`vmvga/patches/`)

| Patch | Summary |
| --- | --- |
| `0017b-fix-clear-loop-vars.patch` | Fix uninitialized / shadowed loop indices in `vmsvga3d_clear_color_image`. |
| `0018-gbmem-mb-env.patch` | Add `VMVGA_GBMEM_MB` environment variable (128–4095 MiB) to configure guest-backed memory size cleanly. |
| `0019-cb-error-video-log.patch` | Improve command-buffer error diagnostics when an unexpected surface or command error occurs. |
| `0020-fix-timestamp-query-poll.patch` | Fix synchronous D3D11 timestamp / disjoint query polling so `d3d11-probe` and GPU timing queries return truthful monotonic ticks without stalls. |
| `0021-dx-clear-view-region.patch` | Implement `SVGA_3D_CMD_DX_CLEAR_RENDERTARGET_VIEW_REGION` and `SVGA_3D_CMD_DX_CLEAR_DEPTHSTENCIL_VIEW_REGION` (D3D11.1 `ClearView` rects used by DWM/Chromium/Edge). |
| `0021b-fix-pred-copy-empty-box.patch` | Handle empty / degenerate source boxes in `PredCopyRegion` without emitting a `CB COMMAND_ERROR`. |
| `0022-emulate-radv-formats.patch` | Truthfully emulate the 6 RADV-absent texture formats (`R8G8_B8G8_UNORM`, `G8R8_G8B8_UNORM`, `R32G32B32_{FLOAT,UINT,SINT,TYPELESS}`) on CPU/GPU staging and SRV paths (keeping `R32G32B32_FLOAT` vertex buffers native), eliminating any need for `VMVGA_DEVCAP_OVERRIDE`. Verified 41/41 against Microsoft WARP. |
| `0023-presentblt-preserve-alpha.patch` | Preserve source alpha (`sample r0.xyzw`, `mov o0.w, r0.w`) in the D3D11 `PRESENTBLT` pixel shaders for alpha-capable source formats while keeping opaque-alpha (`o0.w = 1.0f`) shaders exclusively for alpha-less formats (`X8R8G8B8`, `X1R5G5B5`, `B8G8R8X8_*`). Fixes transparent DWM / Direct2D `ID2D1HwndRenderTarget` overlays (such as PowerToys FancyZones) rendering solid black instead of transparent. |

## Build

### 1. Dockur Windows container image (default)

```sh
DOCKER_BUILDKIT=1 docker build -t dockurr-windows-vmvga:local vmvga/
```

To target a different `dockurr/windows` base tag:

```sh
DOCKER_BUILDKIT=1 docker build \
  --build-arg DOCKUR_BASE=dockurr/windows:latest \
  -t dockurr-windows-vmvga:local \
  vmvga/
```

### 2. Standalone `qemu-system-x86_64` binary export

For Debian/Ubuntu-compatible hosts running QEMU directly (without Dockur):

```sh
DOCKER_BUILDKIT=1 docker build \
  --target binary \
  --output type=local,dest=./out \
  vmvga/
```

This writes `./out/qemu-system-x86_64`. For distributions with different shared-library ABIs (for example Arch Linux or Fedora), either run the `dockur` container image or apply the same `svga-vgpu` + `vmvga/patches/*.patch` sequence in a native host QEMU build (see the `EOF_PATCH` and `EOF_BUILD` steps in `vmvga/Dockerfile`).

To enable GTK display support in a standalone binary build, pass `--build-arg QEMU_EXTRA_CONFIGURE_ARGS="--enable-gtk"` with `--target binary` (note: `--target dockur` keeps `--disable-gtk` to match the container's runtime libraries).

## Licensing and third-party components

The `vmvga/Dockerfile` and documentation in this repository are MIT-licensed. The `vmvga/patches/*.patch` files modify QEMU source files licensed under GPL-2.0-or-later and are intended to be applied to QEMU under those terms. Upstream QEMU, `qemu-vmvga`, `qemu-windows`, `svga-vgpu`, `virglrenderer`, `DXVK`, `dockurr/windows`, and the official WHQL **VMware SVGA 3D** driver are obtained separately under their respective licenses.
