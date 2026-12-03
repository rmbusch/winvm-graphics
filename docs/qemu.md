# Shared GPU with QEMU/KVM and Yttrium

> **Looking for a Microsoft WHQL driver without Windows test signing?** `winvm-graphics` also supports QEMU/KVM with patched `qemu-vmvga` (`--gpu vmvga`) and `dockurr/windows` (`winvm-graphics dockur`), delivering WDDM 2.0 and Direct3D 11 Feature Level `11_0` using the official WHQL **VMware SVGA 3D** driver. See [docs/vmvga.md](vmvga.md).

This workflow boots an existing x64 Windows image on an x64 Linux host. Windows sees an accelerated VirtIO VGA adapter. The Yttrium guest driver translates Direct3D work to Vulkan, and Venus carries the work to the host's Vulkan driver through virglrenderer. Linux retains use of the GPU. The target guest release is [Yttrium experimental 2026-11-02](https://github.com/arehnman/yttrium-virtio-gpu/releases/tag/yttrium-experimental-2026-11-02).

## Host prerequisites

- Enable hardware virtualization and give your Linux user read/write access to `/dev/kvm` and the GPU's DRM render node. Install the GPU vendor's EGL and 64-bit Vulkan support. `vulkaninfo --summary` is optional for preflight and helps identify the Vulkan driver and GPU. On AMD, use the Mesa RADV driver and Linux 6.13 or newer. Mesa lists additional requirements for some configurations, including KVM `honor-guest-pat` on Intel CPU hosts with a discrete GPU. The launcher exposes that with `--honor-guest-pat` for builds that support it. [Mesa Venus requirements](https://docs.mesa3d.org/drivers/venus.html)
- `--backend system` uses distro `qemu-system-x86_64` by default. Use a recent QEMU with KVM, `virtio-vga-gl`, shared `memory-backend-memfd`, the chosen OpenGL display, and a virglrenderer build with blob and Venus support. Install the distro's QEMU graphics and display modules if it packages them separately. The matching upstream Flatpak pairs QEMU 11.1.0 with virglrenderer 1.3.0. `--qemu-binary /path/to/qemu-system-x86_64` selects another native build. [Yttrium host setup](https://github.com/arehnman/yttrium-virtio-gpu/#linux-host-setup)
- NVIDIA requires the matching Flatpak and GTK for this release. AMD and Intel can also use the Flatpak. Download `org.qemu.yttrium.flatpak` from the [v2026-11-02 host release](https://github.com/arehnman/yttrium-qemu-flatpak/releases/tag/v2026-11-02), install it with `flatpak install --user ./org.qemu.yttrium.flatpak` and select `--backend flatpak`. The bundle expects the Freedesktop Platform 25.08 runtime and uses the app ID `org.qemu.yttrium`. Place all media under a directory the app can access at the same path as the host, such as `$HOME/vms`. For distro OVMF under `/usr`, copy the firmware to that directory for Flatpak use. [Flatpak build and runtime details](https://github.com/arehnman/yttrium-qemu-flatpak)

The verified AMD headless build used Ubuntu 26.04 userspace with QEMU 10.2.1, virglrenderer 1.2.0 and Mesa RADV 26.2.4. Install the following on that distribution for an existing UEFI guest. The GL loader and the separate virgl render server are needed when the guest starts using Venus. The system launcher checks these dependencies on the tested distro configuration. Other distributions and custom builds can package them differently. [Native Linux test](../validation/kvm-linux/README.md) · [Ubuntu virgl-server package](https://packages.ubuntu.com/resolute/virgl-server)

```sh
sudo apt install qemu-system-x86 qemu-system-modules-opengl virgl-server \
  mesa-vulkan-drivers vulkan-tools libegl1 libegl-mesa0 libopengl0 libgl1 ovmf xorriso
```

For AMD EGL headless, identify the render node by PCI address, especially on machines with several GPUs. The `vendor` file for AMD normally reads `0x1002`. The `--render-node` option selects the EGL device. Verify the Vulkan device in Windows too, since Venus Vulkan device enumeration is separate.

```bash
ls -l /dev/dri/by-path/*-render
cat /sys/class/drm/renderD128/device/vendor
winvm-graphics qemu preflight --display egl-headless --render-node /dev/dri/renderD128
```

For GTK, run preflight from the host's graphical session. It can open a window briefly. Substitute `--backend system` on AMD or Intel when testing the distro build.

```bash
winvm-graphics qemu preflight --backend flatpak --display gtk
```

Preflight starts a paused, diskless VM, confirms KVM over a private stdio QMP connection, reports the QEMU version, and exits. Its `host_vulkan_devices` inventory is from Linux outside the Flatpak. It tests whether QEMU can start with the selected OpenGL display and VirtIO device settings. Guest Venus negotiation, presentation and Direct3D acceleration need the Windows checks below. If the driver fails with dma-buf errors, check the host kernel and whether `/dev/udmabuf` is available to the QEMU process.

## Windows image and driver

Supply a fully shut down Windows 10 or 11 x64 disk as `raw` or `qcow2`. Use the guest's original boot mode and storage controller. SATA is the default for the Q35 AHCI controller. `--disk-bus virtio` and `--disk-bus virtio-scsi` require the matching Windows storage driver to be present and enabled for boot. Supply both `--uefi-code` and `--uefi-vars` for a UEFI install. The code and vars files must be from matching OVMF builds and sizes. Use the guest's vars image when it contains an existing Windows boot entry. Omitting both uses legacy BIOS. Prepare an image that can boot with this machine configuration, including any needed BitLocker recovery or decryption in the original VM. This launcher supplies no virtual TPM. It targets existing guests, with Windows 10 x64 on Intel Arc A580 as upstream's qualification setup.

Use a disposable copy of the guest to install the alpha driver. In Windows, extract the exact Yttrium release archive and install its `VirtIOTestCert.cer` in Trusted Root Certification Authorities. Turn off Secure Boot in the VM firmware, then run the following in an administrator command prompt and restart Windows. Replace any older Yttrium driver using Device Manager, point the display adapter's driver update to the extracted release directory, and restart. Install the Vulkan runtime in the guest if you need `vulkaninfo`. `--cdrom /path/to/tools.iso` can attach an ISO containing the driver archive and the probe as read-only media. The alpha can hang Windows and requires full shutdown or restart because Fast Startup can restore stale GPU driver state. [Upstream driver instructions](https://github.com/arehnman/yttrium-virtio-gpu/#windows-10-yttrium-driver-installation)

```bat
bcdedit /set testsigning on
powercfg /hibernate off
```

The pinned upstream ZIP includes the private key for its public test certificate. A Windows installation that trusts this certificate accepts other drivers signed with that key. Use the alpha in a disposable VM, separate from a Windows installation containing personal or work data.

## Launch and verify

Set paths to your own files. `plan` prints JSON containing the exact argument list it would use for the supplied options. It works without KVM and accepts absolute Linux paths when planning from another system. `launch` runs in the foreground and reports JSON when QEMU exits. The launch defaults are 8 GiB RAM, four vCPUs and a 4 GiB host-visible GPU aperture. Both the Windows boot disk and UEFI vars use temporary QEMU overlays unless you pass `--persist`. Firmware code and ISO media are always read-only. Keep enough space in QEMU's temporary filesystem for guest writes. Use `--persist` for installing drivers and keeping Windows changes on files you intend to modify.

```bash
disk="$HOME/vms/windows.qcow2"
code="$HOME/vms/OVMF_CODE_4M.fd"
vars="$HOME/vms/windows-vars.fd"
vm=(--disk "$disk" --disk-format qcow2 --uefi-code "$code" --uefi-vars "$vars")

winvm-graphics qemu plan --backend flatpak "${vm[@]}"
winvm-graphics qemu launch --backend flatpak "${vm[@]}" --persist
```

This opens GTK with OpenGL for driver setup and interactive testing. When using unpatched distro QEMU in GTK mode, keep the window visible because minimizing it can stall guest graphics. Shutdown from within Windows after setup. [Upstream display notes](https://github.com/arehnman/yttrium-virtio-gpu/#linux-host-setup)

For an AMD server with no window or display server, select EGL headless. For provisioning or a console-assisted run, add `--vnc-display 7` and use a VNC client via a host SSH tunnel such as `ssh -N -L 5907:127.0.0.1:5907 linux-host`. Point the client at local TCP port 5907. This opt-in VNC listener is loopback-only and has no VNC authentication, so other users on the Linux host can connect to it. QEMU's EGL console and VNC readback can show scanout artifacts on some builds. Use the guest probe independently of how the console looks. [QEMU display options](https://www.qemu.org/docs/master/system/invocation.html)

```bash
winvm-graphics qemu launch --backend system --display egl-headless \
  --render-node /dev/dri/renderD128 --hostmem-gib 1 "${vm[@]}"
```

The 1 GiB host-visible aperture above matched the packaged Linux test. It describes a guest address range. It does not reserve 1 GiB of physical GPU memory or limit the VM's total GPU memory use.

For an unattended run, prepare Windows to run the probe in a logged-in local user session using a Task Scheduler logon trigger, and save the report before shutdown. The probe itself renders offscreen. Use the guest console to check which DXGI vendor ID Windows presents and select the Yttrium adapter. A remote desktop session can change which adapters Windows exposes. The commands below are run inside Windows after copying or exporting the [guest probe](../guest/README.md).

```powershell
.\d3d11-probe.exe --list-adapters --environment vm
cmd /c '.\d3d11-probe.exe --environment vm --vendor 0x1af4 > qemu-guest.json'
vulkaninfo --summary
```

Check the selected adapter in the probe result and use `--vendor` when you need to constrain it. A `Virtio-GPU Venus (...)` Vulkan device with the expected host GPU name helps associate the run with the host GPU. Preserve the probe JSON alongside the Windows build, driver release, QEMU and virglrenderer versions, render node, and Linux Vulkan inventory. Preflight can be recorded separately for the same backend and display.

Guest networking and host listeners are disabled by default. `--network` enables outbound user-mode NAT. To retrieve evidence from a guest with OpenSSH already configured, add `--network --ssh-port 2222`; this binds only host `127.0.0.1:2222` and forwards to guest TCP 22. Copy the report out before shutting down an ephemeral guest, or write it during a `--persist` run and retrieve it later. Fully shut down the guest when finished so QEMU releases the GPU, disk locks and any listeners. For a hung disposable guest, Ctrl+C ends the foreground run. QEMU owns and discards the ephemeral overlays when it exits. Stop the old VM before booting the same images in another process.

## Connect over RDP

For a guest configured to accept authenticated Windows Remote Desktop sessions, add `--network --rdp-port 13389` to the standalone QEMU launch. Connect the RDP client to `127.0.0.1:13389` on the Linux host. Guest rendering, Windows RDP video encoding, and client decoding are separate stages. Run the hardware probe from PowerShell **inside the RDP session** and use its measured adapter, pixels, and host GPU activity to verify application rendering. Windows provides the “Use hardware graphics adapters for all Remote Desktop Services sessions” policy for selecting the default renderer. [Microsoft policy documentation](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-admx-terminalserver#ts-dx-use-full-hwgpu)

## External software and reproduction

The launcher source is MIT-licensed. Obtain the Yttrium releases, QEMU, virglrenderer, firmware, Windows, and any redistributables separately with their own license terms. The Yttrium kernel driver fork retains BSD-3-Clause material and marks some changes MPL-2.0. The matching host bundle links to its QEMU and virglrenderer sources and build instructions. No third-party binaries, firmware images or Windows media ship with this integration. [Yttrium licensing](https://github.com/arehnman/yttrium-virtio-gpu/#licensing) · [Matching QEMU/virglrenderer Flatpak](https://github.com/arehnman/yttrium-qemu-flatpak)

Run the local argument and preflight fixture tests from the repository root with `python -m unittest discover -s tests -p test_qemu.py` after installing the project. These tests need Python and disposable fixture files. The commands above perform the separate hardware and Windows guest validation.
