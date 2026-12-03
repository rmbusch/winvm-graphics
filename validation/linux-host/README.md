# Linux package and nested-host checks

An Ubuntu 24.04.5 x86-64 VM under Workstation 17.5.1 exercised the Linux package on a Windows host with a Radeon RX 7900 XTX.

| Check | Observed result |
| --- | --- |
| Install a development wheel offline | Python 3.12.3 loaded the CLI in a clean virtual environment. All eight original Workstation tests passed. |
| VMX configuration | Preview, apply, repeat apply and rollback passed. Rollback preserved an intervening unrelated edit, Windows-1252 bytes and file permissions. |
| Build from source on Linux | Mono 6.8 compiled the Windows probe. The resulting wheel installed offline, and its exported x64 executable passed all three workloads on native Windows. |
| Render inside the Ubuntu guest | Mesa selected SVGA3D. A surfaceless EGL draw returned the expected RGBA bytes. The outer Workstation log selected its Radeon-backed DX11 renderer. |
| Attempt a nested Windows VM | Workstation refused nested AMD-V under the active Windows hypervisor. The Linux guest had no KVM device and exposed only a software Vulkan device. |

These measurements cover package behavior, a Linux **guest** using shared graphics, and limits of this nesting configuration. A separate test ran a Windows 11 guest directly on a Linux KVM host and verified hardware rendering. [Linux KVM results](../kvm-linux/README.md)

The original development-wheel results caught two diagnostics defects. The host check now recognizes Ubuntu's unprefixed Vulkan device-type strings. The renderer check now reports failed VM power-on even when initialization had already advertised 3D. Both cases have regression tests.

The raw results identify the particular development builds tested. [Linux environment](linux-vm-environment.json) · [Offline wheel installation](wheel-validation.json) · [Source build and cross-execution](source-build-mono-validation.json)
