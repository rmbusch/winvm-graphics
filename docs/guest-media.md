# Prepare a Windows guest tools ISO

On Linux, install a built `winvm-graphics` wheel and either `xorriso` or `mkisofs`.
Choose a new ISO filename in an existing directory that supports hard links. The
builder stages the image there and publishes it after success. Existing files
are preserved.

```bash
winvm-graphics guest-media "$HOME/vms/guest-tools.iso"
```

The `WINVM_TOOLS` disc contains `README.TXT`, `d3d11-probe.exe`, and
`d3d11-present.exe` if your wheel includes it. Building this disc works offline.
The ISO uses Joliet filenames so Windows can find the files by their full names.

## Include the experimental Yttrium driver

For a disposable Windows 10 or 11 x64 guest, choose one way to supply the driver.
Use the ZIP from the [Yttrium experimental 2026-11-02 release](https://github.com/arehnman/yttrium-virtio-gpu/releases/tag/yttrium-experimental-2026-11-02).

```bash
# Use a ZIP you already downloaded.
winvm-graphics guest-media "$HOME/vms/guest-tools-driver.iso" \
  --driver-zip "$HOME/Downloads/yttrium-viogpu3d-experimental-2026-11-02.zip"

# Or explicitly fetch the same release asset from GitHub.
winvm-graphics guest-media "$HOME/vms/guest-tools-driver.iso" --download-driver
```

The expected size is 92,723,733 bytes. The pinned SHA-256 is
`d740f749215de5eb15f055b0f2238c4800b2385960dda450521b9577b35ddc87`.
Both options verify the complete ZIP and store its original bytes under
`drivers/`. Unpacking takes place in Windows after a second hash check in
the installation instructions. The driver retains the licenses and notices supplied by upstream.
[GitHub release asset metadata](https://api.github.com/repos/arehnman/yttrium-virtio-gpu/releases/tags/yttrium-experimental-2026-11-02)

## Attach and verify

The upstream archive includes the private key for the public test certificate. Trusting it in Windows also trusts other drivers signed with that key. Use a disposable guest for this alpha.

Add `--cdrom "$HOME/vms/guest-tools-driver.iso"` to your
`winvm-graphics qemu launch` options. For the tools-only ISO, substitute its
path. QEMU attaches it as read-only optical media. See the [QEMU guide](qemu.md)
for the disk, firmware, and display settings. If you need to retain the guest's
changes after QEMU exits, use `--persist` with disposable copies of the
Windows disk and UEFI variables file.

Open `README.TXT` on the `WINVM_TOOLS` disc in Windows. For the experimental
driver, the guide walks through turning off Secure Boot in the guest firmware,
enabling Windows test signing, disabling Fast Startup, importing the
release's test certificate, and installing the OS-specific `viogpu3d.inf`.
Run the administrator commands only in the disposable guest. The commands
require two guest restarts. [Upstream driver installation](https://github.com/arehnman/yttrium-virtio-gpu/#windows-10-yttrium-driver-installation)

From the guest's local desktop session, list DXGI adapters and run the probe
against the VirtIO adapter's reported vendor ID. Check the output for the
selected adapter and a successful pixel verification. If the guest has the
Vulkan runtime, `vulkaninfo --summary` can report the `Virtio-GPU Venus`
device and its host GPU name.
