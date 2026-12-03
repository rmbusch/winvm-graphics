# winvm-graphics

Use one Linux host GPU for the host desktop and a Windows VM. This package configures an existing hypervisor, packages a Windows Direct3D 11 verifier, and exposes the evidence needed to tell a working render path from a software fallback.

| Linux host | Guest display stack | Driver signing | Entry point |
| --- | --- | --- | --- |
| VMware Workstation Pro on x86-64 Linux | VMware SVGA and the Windows VMware Tools WDDM driver | Microsoft WHQL | `winvm-graphics configure` |
| QEMU/KVM or `dockurr/windows` (incl. Omarchy) on x86-64 Linux | Patched `qemu-vmvga` (`vgpu=11` → DXVK → Vulkan) and VMware SVGA 3D (WDDM 2.0, D3D11 FL `11_0`) | Microsoft WHQL (no test signing) | [Patched VMVGA setup](docs/vmvga.md) · `winvm-graphics dockur` · `winvm-graphics qemu --gpu vmvga` |
| QEMU/KVM on x86-64 Linux | VirtIO GPU, Venus, and the experimental Yttrium Windows driver (D3D11 FL `11_1`) | Test-signed alpha (disposable VM) | [QEMU/Yttrium setup](docs/qemu.md) · `winvm-graphics qemu` |

Using Omarchy's built-in Windows VM? Its launcher runs QEMU inside a `dockurr/windows` container and connects over FreeRDP. The patched VMVGA WDDM 2.0 stack is verified on Omarchy + AMD RADV; see [Omarchy setup and compatibility notes](docs/omarchy.md).

**Verified on Linux.**
- **QEMU/KVM + Patched VMVGA (`dockurr/windows:6.06`, AMD RADV):** Windows 11 25H2 rendered on a shared AMD Radeon 890M (`1002:150e`) in WDDM 2.0 / D3D11 Feature Level `11_0` using the official WHQL `VMware SVGA 3D` (`9.17.11.4`) driver over FreeRDP at both `1920×1168` and `5120×2120` 5K2K. Checked 1,497,600 pixels with zero mismatches, passed 41/41 WARP differential format checks across all six RADV-emulated formats with zero devcap overrides and zero `CB COMMAND_ERROR`s, ran Edge WebGL 2.0 on ANGLE D3D11 SM 5.0, and attributed host AMD `gfx` engine time to the QEMU process. [VMVGA/RADV validation](validation/vmvga-radv/README.md) · [Build & patch stack](vmvga/README.md)
- **QEMU/KVM + VirtIO-GPU Venus / Yttrium (AMD RADV):** Windows 11 24H2 rendered on a shared Radeon AI PRO R9700 in two runs. Each checked 1,497,600 pixels with zero mismatches. Linux attributed graphics-engine activity to the VM's renderer processes while an inference engine remained resident on the same GPU. The software-only control correctly failed the hardware check. The tested Yttrium driver is an alpha that requires guest test signing. Its GPU timestamps and the headless display statistics were insufficient to establish throughput or smooth frame delivery. [Native Linux Venus test, versions and raw results](validation/kvm-linux/README.md)

The hypervisor and guest driver implement acceleration. The MIT license covers the integration, packaging and probes in this repository; QEMU patches in `vmvga/patches/` are intended to be applied to QEMU under GPL-2.0-or-later. Workstation, VMware Tools, Windows, QEMU, `qemu-vmvga`, `svga-vgpu`, DXVK, Mesa, virglrenderer, `dockurr/windows` and Yttrium are obtained separately under their respective licenses.

## Install on Debian or Ubuntu

On amd64, install the local package from its download directory.

```sh
sudo apt install ./winvm-graphics_0.1.0_amd64.deb
winvm-graphics --help
```

Use the Workstation or QEMU instructions below for the hypervisor, graphics driver and guest setup. [Debian package build instructions](packaging/README.md)

## Install the wheel on other Linux distributions

Use Python 3.9 or later. From the directory containing the release wheel, run

```sh
python3 -m venv ~/.local/share/winvm-graphics/venv
. ~/.local/share/winvm-graphics/venv/bin/activate
python -m pip install ./winvm_graphics-0.1.0-py3-none-any.whl
winvm-graphics --help
```

The wheel includes the compiled Windows x64 probe. The host CLI has no Python runtime dependencies.

For QEMU, `winvm-graphics guest-media tools.iso --download-driver` creates a local tools CD with both probes and the pinned Yttrium driver. The command verifies the upstream archive against its SHA-256 digest. Attach the ISO with `qemu launch --cdrom`. [Tools CD and offline options](docs/guest-media.md)

## Configure Workstation

Install Workstation and its kernel modules on Linux, the host GPU's graphics driver, and the distribution's Vulkan utilities. Open a terminal in the graphical session that will run Workstation. The preflight reports the Workstation version, module access, Vulkan device types and driver names, and accessible render nodes. [Workstation host support](https://knowledge.broadcom.com/external/article?legacyId=80807)

```sh
winvm-graphics doctor
VM="$HOME/vm/Windows/Windows.vmx"
winvm-graphics configure "$VM"
winvm-graphics configure "$VM" --apply
```

Shut down Windows and close the VM's Workstation tab before configuring it. Use one VM per directory. The first command against the VM previews the exact property changes. Applying enables the per-VM `mks.enable3d` property. A small journal beside the VMX retains the original values for rollback. The tool preserves the VM's other configuration and refuses locked or suspended guests.

For an encrypted VMX, enable **Accelerate 3D graphics** in Workstation's **Display** settings. The verifier and Linux GPU measurements work with that configuration as well.

Boot Windows in Workstation, install or update **VMware Tools** from the VM menu, select its SVGA display driver, and restart Windows. In Device Manager, check that **VMware SVGA 3D** appears under Display adapters. Use the VM console for the first render test. [VMware Workstation documentation](https://techdocs.broadcom.com/us/en/vmware-cis/desktop-hypervisors/workstation-pro.html)

### When Workstation rejects Mesa RADV

Some Linux Workstation builds enumerate an AMD GPU with presentation support, then reject Mesa's RADV driver and report that only AMDVLK is supported. Prefer an upstream-supported Workstation/driver combination when available. For a guest where you want to try the renderer's own compatibility option, shut the VM down and use its failed boot's sandbox log.

```sh
winvm-graphics configure "$VM" --radv-log "$(dirname "$VM")/mksSandbox.log"
winvm-graphics configure "$VM" --radv-log "$(dirname "$VM")/mksSandbox.log" --apply
```

This sets `mks.vk.allowUnsupportedDevices` only when the supplied log records a presentation-capable, rejected RADV device and the renderer's allowlist diagnostic. This is a per-VM opt-in to an upstream-unsupported driver configuration. Boot and verify the result on your own hardware. To restore the original settings after shutting down the guest, run

```sh
winvm-graphics restore "$VM" --apply
```

## Measure a guest

Export the probe on Linux, then copy the executable into the guest using your usual file-transfer mechanism.

```sh
winvm-graphics export-probe ./d3d11-probe.exe
```

In Windows PowerShell, list the adapters first. For the VMware guest run

```powershell
.\d3d11-probe.exe --environment vm --list-adapters
.\d3d11-probe.exe --environment vm --vendor 0x15ad
```

The verifier creates a D3D11 device on the requested adapter, draws three shader workloads, compares rendered pixels with a CPU reference, and measures repeated batches. Read the JSON status, selected adapter, mismatch counts, and timings. Run the applications you care about for a desktop responsiveness comparison. [Probe design and measurement details](guest/README.md)

For windowed frame pacing, export the second executable with `winvm-graphics export-probe --presentation ./d3d11-present.exe`. Run it from the interactive Windows desktop. [Windowed benchmark](guest/PRESENT.md)

For Workstation, check the **current boot's** VM log, then sample host GPU activity while repeating the guest workload. DRM per-client engine counters are available on some Linux graphics drivers. An idle sample is a useful control.

```sh
winvm-graphics renderer "$(dirname "$VM")/vmware.log"
winvm-graphics sample "$VM" --seconds 5
```

The first command reports the effective 3D capability exposed to Windows. The second measures GPU engine time attributable to the VM process and its descendants. Combine the guest result with the selected hardware renderer or an attributable increase in graphics engine time. Enumeration alone establishes only that a GPU was found. [Linux DRM client usage statistics](https://docs.kernel.org/gpu/drm-usage-stats.html)

For QEMU, use `winvm-graphics sample --qemu-pid PID --seconds 5` with the running guest's QEMU process ID. The output groups engine time by PCI device so you can identify the card that did the work.

## Build and test

From a source checkout, build with Python's `build` package. Windows builds use the installed x64 .NET Framework compiler. Linux source builds use Mono's `mcs` compiler and `System.Web.Extensions` assembly, available in `mono-devel` on Debian and Ubuntu.

```sh
python3 -m pip install build
python3 -m build
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Use the guest test script to exercise the actual graphics device. Build and package tests run without a GPU.
