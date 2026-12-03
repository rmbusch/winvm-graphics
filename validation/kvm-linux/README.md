# Windows guest on Linux KVM with Yttrium Venus: validation

A new disposable Windows 11 24H2 guest ran under Linux QEMU/KVM with the upstream Yttrium 2026-11-02 test-signed display driver. Its Direct3D 11 work ran on the host AMD Radeon AI PRO R9700 through `virtio-vga-gl` with Venus and RADV. The bundled D3D11 verifier passed every pixel check against the guest-visible virtio vendor (0x1AF4). The host GPU clocks, power and per-client gfx engine time rose for the QEMU renderer tree during the guest draw. Two bounded trials passed, one with a lab launcher and one with the packaged `winvm-graphics qemu launch` from the release `.deb`. With the virtio GPU absent, only the software adapter was available and the verifier refused to run.

## Result

| | Disabled baseline | Trial A3 (lab launcher) | Trial B2 (`winvm-graphics qemu launch`) |
| --- | --- | --- | --- |
| Guest display device | Microsoft Basic Display (QEMU std VGA) | Yttrium VirtIO GPU 3D controller, Started, `VioGpu3D` | same |
| DXGI adapters | Microsoft Basic Render Driver (0x1414) only | Yttrium (0x1AF4:0x1050, hardware) + Basic Render | same |
| `d3d11-probe --vendor 0x1af4` | exit 3, no eligible adapter | **exit 0, pass**, feature level 11_1 | **exit 0, pass**, feature level 11_1 |
| Full-frame pixels checked / mismatches | none | 1,497,600 / 0 | 1,497,600 / 0 |
| Sampled checks (warmup + 7 samples × 3 workloads) | none | 0 mismatches | 0 mismatches |
| CPU-observed batch median, small / medium / large (ms) | n/a | 17.2 / 6.7 / 9.5 | 34.0 / 6.5 / 4.6 |
| `d3d11-present` 960×540, sync interval 1 | not run | 300/300 presents, submit p50 17.2 ms, exit 8 | 300/300 presents, submit p50 17.2 ms, exit 8 |
| Host sclk peak during probe (idle 41 MHz) | — | 1589 MHz | 1799 MHz |
| Host board power peak during probe (idle 17–18 W) | — | 28 W | 27 W |
| Host gfx engine time, QEMU + render-server tree (`winvm-graphics sample`, 5 s windows) | — | up to 49.7 ms, 4 of 6 windows active | up to 74.5 ms, 3 of 6 windows active |
| Host VRAM headroom, minimum observed | 234 MB | 30 MB | 42 MB (`--hostmem-gib 1`) |
| QEMU wall time / exit | 98 s / guest shutdown | 94 s / guest shutdown, rc 0 | 92 s / guest shutdown, rc 0 |

dxdiag in both trials reports `Yttrium VirtIO GPU 3D controller`, driver 100.2026.11.1 dated 2026-11-02, WDDM 2.0, DDI 11.3, feature levels 11_1 through 9_1, not WHQL. PnP reports the package as `oem0.inf` signed by `Virto test certificate`. The guest System log has no display, `dxgkrnl` or `viogpu` errors during the trials.

The verifier, not the presentation benchmark, is the acceptance signal. Exact draw results came back from the host GPU while the host counters moved for this VM's renderer processes. Treat the timing rows as indicative only (see caveats).

## Method

1. **Host inventory, read-only.** The host runs a vLLM engine that preallocates nearly all VRAM, two CPU-rendered Android emulators and several LXD containers. Nothing on the host was installed, reconfigured or restarted.
2. **Isolation.** One unprivileged LXD container (`ubuntu:26.04`, 4 CPU, 8 GiB, no nesting, no autostart) got `/dev/kvm` only. Distro QEMU, virglrenderer, Mesa and OVMF were installed inside it. `/dev/dri/renderD128` was hot-added only for each GPU trial and removed when the trial ended, including aborted ones. The container was stopped at the end.
3. **Guest build, no GPU.** A new 64 GiB qcow2 was installed unattended from the official 24H2 ISO with standard VGA and no NIC (875 s). The install payload CD carried the answer file, the release `.cer` and a logon agent. Test-signing, certificate trust and autologon apply only inside this guest.
4. **Stage and disabled baseline, no GPU.** A second boot with standard VGA recorded the baseline adapter list and the expected exit 3 from the verifier, then staged the driver with `pnputil /add-driver` (`oem0.inf`). This image is the golden base. A copy of the post-install image was kept.
5. **GPU trials.** Each trial runs on a fresh qcow2 overlay with its own UEFI vars copy and a phase CD, so the golden base never changes. The guest agent waits for the Yttrium device to start, then runs `--list-adapters`, the verifier with `--vendor 0x1af4`, and `d3d11-present`. It collects PnP, System events and dxdiag, then shuts the guest down. Results are read offline from the overlay through a read-only `qemu-storage-daemon` FUSE export and 7-Zip's NTFS reader, with no loop device or kernel NBD. The host orchestrator samples amdgpu sysfs every second and `winvm-graphics sample --qemu-pid` every 10 s.
6. **Safety gates.** A trial starts only if `gpu_busy_percent` stays ≤ 15 % for 10 s and VRAM headroom is ≥ 128 MiB. During the run, QEMU is stopped if headroom falls below 32 MiB or the deadline passes (900 s + 30 s). The inference process ID and uptime were recorded before and after each trial and were unchanged.

Total render-node attachment across all five attempts was about 374 s.

## Attempt log

| Attempt | Outcome | Cause and fix |
| --- | --- | --- |
| trial-a | QEMU SIGABRT after 38 s | libepoxy needs `libOpenGL.so.0`/`libGL.so.1` for `egl-headless`. Installed `libopengl0 libgl1` in the container. |
| trial-a2 | `failed to initialize venus renderer` / `virgl could not be initialized: -1`, stopped at 67 s | QEMU 10.2 requests the virgl render server for `venus=on`. Ubuntu ships `/usr/libexec/virgl_render_server` in the separate `virgl-server` package. Installed it in the container. |
| trial-a3 | **pass** | Lab launcher (`repro/lab.py`) with QMP screendumps, `hostmem=4G` |
| trial-b | aborted by the VRAM guard at 46 s (headroom 29 MiB) | Packaged CLI with the default `--hostmem-gib 4`. Guest output not used. |
| trial-b2 | **pass** | Packaged `winvm-graphics qemu launch` with `--hostmem-gib 1` |

## Caveats

- **VRAM headroom is the binding constraint on this host.** With the inference engine resident, about 234 MB of the 34.21 GB was free. A booted Windows desktop plus the probes used about 190–200 MB of VRAM and up to about 340 MB of GTT. Headroom fell to about 30 MB in A3 between 1 s samples, without tripping the guard, which is polled about every 2–3 s. Longer or heavier guest workloads need the inference engine paused or a larger VRAM reserve. Otherwise amdgpu eviction could slow inference. No eviction or inference failure was observed, but the test could not see inside the inference process.
- **GPU timestamps are not usable.** Every timed batch reports exactly 1,000,000 ticks at 1 GHz (1 ms), including the large workload. Yttrium's timestamp queries appear quantized to 1 ms, so `gpu_batch_ms` and the derived pixel throughput are not measurements. The CPU-observed interval includes submission and completion polling across the virtio ring. With 7 samples per workload under a loaded host, it varies by up to 2× between trials.
- **Presentation pacing is not representative.** `d3d11-present` completed all presents at a ~56 Hz submission rate. DXGI frame statistics covered only 32–35 % of intervals, so it exits 8 (`display_statistics_unavailable`). The observed display interval p50 is 33.3 ms, i.e. 2 vblanks. The scanout goes to QEMU `egl-headless` with no physical display, monitor client or RDP, and the guest desktop was 1280×800.
- **Stack versions.** These are distro components, not the Yttrium QEMU Flatpak: QEMU 10.2.1, virglrenderer 1.2.0 and Mesa 26.2.4. The Flatpak pins QEMU 11.1.0 and virglrenderer 1.3.0 and adds a display-progress patch. Upstream qualifies Windows 10 on Intel Arc. This run used Windows 11 24H2 on RDNA4 with the `Install_Debug/Win11` package from the release zip.
- **The `/dev/udmabuf` node was not passed to the container**, and `winvm-graphics qemu preflight` reports `udmabuf_access: false`. Venus blob rendering and the guest desktop worked without it.
- **Preflight in the tested package.** Its paused QEMU probe passed with missing GL loader and render-server packages. The subsequent release build checks both on the tested Ubuntu system configuration before starting QEMU. Its generated launch arguments match the recorded B2 plan. The tested package hash is in [environment.json](evidence/environment.json).
- **Guest trust changes are scoped to the disposable VM.** The release zip also contains the test certificate's private key (`VirtIOTestCert.pfx`); it was never copied into the payload. Any VM that trusts this certificate accepts code signed with that publicly distributed key, so do not reuse the image for anything else.
- **The baseline is "disabled", not a software measurement.** The verifier deliberately rejects DXGI software adapters, so there are no WARP or Basic Render throughput numbers.
- The host `gpu_busy_percent` sensor reads a constant 3 % at idle. Use sclk, power and per-client engine time as the activity evidence.
- The `certs.txt` in the stage output came out empty because the filter missed the certificate subject's upstream spelling ("Virto"). The import is confirmed by the first-logon log and by PnP's signer name. The filter in `repro/phases/stage.ps1` is fixed.

## Reproduce

Run these commands on a dedicated x86-64 Linux KVM lab host as a user in the LXD group. Use the local LXD remote and the default project. The container must be new and dedicated to these scripts. Run the phases sequentially. The Windows guest has no NIC. The host needs GNU coreutils, util-linux, tar and unzip. Use a host filesystem and a container `/lab` filesystem with hard-link support.

Place the source checkout on the host and open a shell at its root. Put the official Windows 11 24H2 English x64 ISO, the pinned Yttrium ZIP, the amd64 Debian package and its matching release `SHA256SUMS` in `$HOME/wvg-venus-inputs`. The recorded environment identifies the earlier package build used for the published measurements. [Yttrium release](https://github.com/arehnman/yttrium-virtio-gpu/releases/tag/yttrium-experimental-2026-11-02) · [Recorded environment](evidence/environment.json)

```sh
set -eu
lab_lxc() { lxc --project default "$@"; }
ct=local:wvg-venus-lab
repro="$PWD/validation/kvm-linux/repro"
inputs="$HOME/wvg-venus-inputs"
iso="$inputs/Win11_24H2_English_x64.iso"
driver="$inputs/yttrium-viogpu3d-experimental-2026-11-02.zip"
deb="$inputs/winvm-graphics_0.1.0_amd64.deb"

printf '%s  %s\n' \
    b56b911bf18a2ceaeb3904d87e7c770bdf92d3099599d61ac2497b91bf190b11 "$iso" \
    d740f749215de5eb15f055b0f2238c4800b2385960dda450521b9577b35ddc87 "$driver" |
    sha256sum -c -
(cd "$inputs" && grep -E '  winvm-graphics_0\.1\.0_amd64\.deb$' SHA256SUMS | sha256sum -c -)

lab_lxc init ubuntu:26.04 "$ct" -c user.wvg-venus-lab=true \
    -c limits.cpu=4 -c limits.memory=8GiB -c security.privileged=false \
    -c security.nesting=false -c boot.autostart=false
lab_lxc config device add "$ct" kvm unix-char source=/dev/kvm path=/dev/kvm mode=0660 gid=0
lab_lxc start "$ct"
if ! lab_lxc exec "$ct" -- test -c /dev/fuse; then
    lab_lxc config device add "$ct" fuse unix-char source=/dev/fuse path=/dev/fuse mode=0660 gid=0
fi

lab_lxc exec "$ct" -- apt-get update
lab_lxc exec "$ct" -- env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    qemu-system-x86 qemu-system-modules-opengl qemu-utils ovmf virgl-server libvirglrenderer1 \
    mesa-vulkan-drivers vulkan-tools libegl1 libegl-mesa0 libgbm1 libopengl0 libgl1 \
    xorriso 7zip python3 ca-certificates
lab_lxc exec "$ct" -- sh -ec 'command -v qemu-storage-daemon; command -v 7z; test -c /dev/fuse'

work=$(mktemp -d)
unzip -q "$driver" 'Install_Debug/VirtIOTestCert.cer' 'Install_Debug/Win11/amd64/*' -d "$work"
tar -C "$repro" -cf "$work/repro.tar" lab.py cli_trial.sh payload phases
tar --exclude='*.pdb' -C "$work/Install_Debug" -cf "$work/driver.tar" VirtIOTestCert.cer Win11/amd64
lab_lxc exec "$ct" -- install -d -m 0700 /lab/iso /lab/src/driver /lab/src/probe
lab_lxc file push "$iso" "$ct/lab/iso/win11.iso"
lab_lxc file push "$deb" "$ct/lab/winvm-graphics_0.1.0_amd64.deb"
lab_lxc file push "$work/repro.tar" "$ct/lab/repro.tar"
lab_lxc file push "$work/driver.tar" "$ct/lab/driver.tar"
lab_lxc exec "$ct" -- tar -xf /lab/repro.tar -C /lab/src
lab_lxc exec "$ct" -- tar -xf /lab/driver.tar -C /lab/src/driver
lab_lxc exec "$ct" -- chmod 0700 /lab/src/cli_trial.sh
lab_lxc exec "$ct" -- dpkg -i /lab/winvm-graphics_0.1.0_amd64.deb
lab_lxc exec "$ct" -- winvm-graphics export-probe /lab/src/probe/d3d11-probe.exe
lab_lxc exec "$ct" -- winvm-graphics export-probe --presentation /lab/src/probe/d3d11-present.exe
```

The phase builder expects the driver INF at `/lab/src/driver/Win11/amd64/viogpu3d.inf` with its companion files, and the guest first-logon script uses the public `/lab/src/driver/VirtIOTestCert.cer`. Stage the full amd64 driver directory so PnP can resolve every file referenced by the INF.

Install and stage on standard VGA. Each extraction reads the powered-off guest disk through a read-only FUSE export and creates a new output directory. The guest writes `done.flag` after its checks pass and records script failures in `failed.flag` or the guest logs. Check the install and staging markers before running either GPU trial.

```sh
lab_lxc exec "$ct" -- python3 /lab/src/lab.py install
lab_lxc exec "$ct" -- python3 /lab/src/lab.py extract /lab/vm/base.qcow2 /lab/out/install
lab_lxc exec "$ct" -- test -f /lab/out/install/wvg/out/install/done.flag

lab_lxc exec "$ct" -- python3 /lab/src/lab.py phase stage --script stage.ps1
lab_lxc exec "$ct" -- python3 /lab/src/lab.py extract /lab/vm/base.qcow2 /lab/out/stage
lab_lxc exec "$ct" -- test -f /lab/out/stage/wvg/out/stage/done.flag
```

Call the host wrapper for GPU runs. Set `RENDER_NODE` to the AMD render node on the dedicated host. The same node is exposed to QEMU, mapped to its PCI address for engine samples, and monitored about once per second throughout attachment, Vulkan startup and the trial. The wrapper requires ten seconds at or below 15% busy and at least 128 MiB free before attachment. It aborts on missing VRAM readings, less than 32 MiB free, a sample attributed to another PCI device, or a host deadline. It also requires an attributable engine sample to report success. These checks can miss changes between readings. An abort exits 3, and a launcher timeout exits 124. On failure after attachment begins, the wrapper attempts to stop the dedicated container and remove its render device.

```sh
RENDER_NODE=/dev/dri/renderD128 sh "$repro/trial_host.sh" trial-a3 lab 900
RENDER_NODE=/dev/dri/renderD128 HOSTMEM=1 sh "$repro/trial_host.sh" trial-b2 cli 900

for name in trial-a3 trial-b2; do
    lab_lxc exec "$ct" -- python3 /lab/src/lab.py extract "/lab/vm/$name.qcow2" "/lab/out/$name"
    lab_lxc exec "$ct" -- test -f "/lab/out/$name/wvg/out/$name/done.flag"
    lab_lxc exec "$ct" -- sh -ec 'test "$(tr -d "\r" < "$1")" = 0' sh "/lab/out/$name/wvg/out/$name/vm-vendor-1af4.exit"
done
lab_lxc stop "$ct"
```

Each GPU trial uses a new overlay and UEFI vars copy. The host wrapper writes to `$HOME/.cache/wvg-venus/<name>/`, and container logs, payload ISOs and the packaged CLI plan are under `/lab/run/<name>/`. Use a fresh trial name after a failure. If the wrapper stopped the container, restart it with `lab_lxc start "$ct"` before offline extraction or another trial. A clean QEMU exit reports transport success. Confirm guest acceptance from the extracted `done.flag` and the verifier exit code of 0. [Recorded B2 launch plan](evidence/trial-b2-packaged-cli/host/winvm-graphics-qemu-plan.json)

## Evidence layout

The source distribution includes the raw traces and reproduction scripts. The historical `engine-samples.jsonl` captures contain both JSON samples and plain-text diagnostics from intervals when a renderer process was unavailable. Compute engine totals from the JSON records only.

- [`evidence/environment.json`](evidence/environment.json): versions, hashes, isolation and the preserved host workloads
- [`evidence/summary-computed.json`](evidence/summary-computed.json): per-trial verifier, presentation and host-counter summary computed from the raw files
- `evidence/baseline-disabled/`: standard-VGA adapter list, verifier exits, driver staging
- `evidence/trial-a3-lab-launcher/` and `evidence/trial-b2-packaged-cli/` contain per-trial guest verifier and presentation JSON, PnP, events and a dxdiag excerpt. The `host/` directories hold the 1 s amdgpu sysfs CSV, process-attributed engine samples, Vulkan inventory and launcher logs. A QMP screendump in A3 reached the Windows logon screen. The guest desktop and benchmark window were not captured.
- `evidence/failed-attempts/`: logs for trial-a, trial-a2 and trial-b
- `evidence/install/`: install launcher log

Host names, user names and host paths are omitted. `WVG-VENUS` and `wvglab` are the names created inside the disposable guest.
