# Windows x64 D3D11 hardware probe

Build on Windows 10 or 11 x64 with .NET Framework 4.8 or later. The build uses the Windows x64 Framework C# compiler. At runtime the probe calls DXGI, D3D11, and the Windows HLSL compiler directly. It renders offscreen and needs no window, display mode change, downloaded packages, or Visual Studio installation.

```powershell
.\build.ps1
.\build\d3d11-probe.exe --list-adapters
.\build\d3d11-probe.exe --environment native --vendor 0x1002
.\test.ps1 -RunEnvironment native -Vendor 0x1002
```

If Windows PowerShell blocks local scripts under its default execution policy, launch the build in a process with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1`.

Use `--vendor` to constrain selection to a PCI vendor ID in prefixed hex or decimal. Omit it to use the first eligible adapter in DXGI enumeration order. The probe rejects DXGI software adapters, including Microsoft Basic Render Driver, creates the device on the explicit adapter, and verifies the device's reported adapter LUID and vendor. `--list-adapters` enumerates candidates without creating a device or running the render test. Its eligibility labels reflect only the software and vendor filters.

For a guest run, copy the project or the built executable into the Windows VM. List adapters inside that VM and use the guest-visible vendor ID. The example applies to a VMware SVGA guest.

```powershell
.\build\d3d11-probe.exe --list-adapters --environment vm
.\build\d3d11-probe.exe --environment vm --vendor 0x15ad
.\test.ps1 -RunEnvironment vm -Vendor 0x15ad
```

`--environment` is an operator-supplied evidence label and defaults to `unspecified`. A VM pass establishes hardware-class D3D11 rendering as reported by the guest. Host GPU assignment and virtualization backend attribution require host-side evidence.

## Workloads and measurements

| Workload | Target | Draws per batch | Shader rounds per pixel per draw |
| --- | ---: | ---: | ---: |
| Small | 320 × 180 | 24 | 6 |
| Medium | 960 × 540 | 16 | 12 |
| Large | 1280 × 720 | 12 | 24 |

The Shader Model 5 vertex shader generates a full-screen triangle. The pixel shader computes a deterministic integer result from the pixel coordinates, a batch seed, and the prior draw's value. Each draw alternates between two `R32_UINT` textures, so the final image depends on the completed draw sequence. The probe copies the final texture into CPU-readable staging memory, honors its mapped row pitch, and compares against a CPU reference using exact equality.

One untimed batch per workload checks every pixel. Each warmup and measured batch uses a new seed and checks 109 points, including the edges and seed-dependent locations. Defaults are three warmup and seven measured batches per workload. Adjust them with `--warmup 1..20` and `--samples 3..30`.

The GPU timestamp interval brackets the draws. The CPU-observed interval covers constant upload, clear, draw submission, flush, and polling a D3D11 completion event. Both exclude staging readback and CPU pixel verification. The report keeps individual samples, GPU frequency and elapsed ticks, median, min, max, and nearest-rank p95. Disjoint or unusable timestamp intervals are recorded and retried, with up to three discarded intervals per workload before failure.

## JSON and exit codes

`gpu_timing_observation` records whether the reported duration varied across the three workloads and their samples. When every duration is identical, the probe preserves the raw timestamps and CPU-observed times and leaves the derived per-draw time and GPU throughput null. The Yttrium driver returned exactly 1 ms for every batch on the verified Linux stack. Varying values alone do not guarantee an accurate GPU clock. [Linux guest evidence](../validation/kvm-linux/README.md)

The executable writes one JSON object to stdout for each invocation. A successful render report includes the selected adapter, all enumerated candidates, verification counts and hashes, and timing samples for all three workloads. Verification failures record the first mismatching pixel and total mismatches for the failed batch. `test.ps1` saves a verified result as `build/native.json` or `build/vm.json`, depending on the run label.

| Process exit | Meaning |
| ---: | --- |
| 0 | Render and verification passed, or adapter listing or help completed |
| 2 | Invalid arguments |
| 3 | Adapter selection or identity failed |
| 4 | Runtime, shader, readback, or timing failed |
| 5 | Pixel verification failed |

## Recorded evidence

- [Native result](evidence/native-radeon.json) with the AMD Radeon RX 7900 XTX, PCI `0x1002:0x744C`, driver `32.0.31021.5001`. The full checks covered 1,497,600 pixels with zero mismatches. The smoke test also exercised enumeration, missing-vendor rejection, and invalid arguments. An explicit request for the Microsoft Basic Render Driver vendor returned exit 3. A separate build with one extra XOR in the pixel shader returned exit 5 and reported all 57,600 pixels in the first workload as mismatches.
The hostname in the published native report is redacted.

## Additional VMVGA / Feature Level 11_0 tools

For verifying patched `qemu-vmvga` on AMD RADV (or any Feature Level `11_0` adapter), `guest/` also includes two optional source-only tests and a WHQL driver helper:

- `FormatTest.cs` (`d3d11-format-test.exe`): 41-case differential test comparing the hardware adapter against Microsoft WARP across the six formats emulated for RADV (`R8G8_B8G8_UNORM`, `G8R8_G8B8_UNORM`, `R32G32B32_{FLOAT,UINT,SINT,TYPELESS}`), including 1D/2D/3D/Cube/Array textures, odd-width mip chains, partial updates, copies, linear sampling, staging readback, and native `R32G32B32_FLOAT` vertex buffers.
- `LargeSurfaceTest.cs` (`d3d11-large-surface.exe`): allocates, clears, and reads back a `>4096px` render target (default `5120 × 2120` BGRA8) to confirm Feature Level `11_0` texture ceilings and memory handling past Feature Level `9_3`'s `4096px` limit.
- `install-vmware-svga3d.ps1`: extracts and installs the official Microsoft WHQL **VMware SVGA 3D** WDDM driver (`Win10\vm3d.inf`) from a user-supplied VMware Tools x64 installer or extracted directory, and optionally sets the Windows RDP hardware graphics adapter policy (`bEnumerateHWBeforeSW = 1`).

```powershell
.\build-vmvga-tests.ps1
.\build\d3d11-format-test.exe --vendor 0x15ad
.\build\d3d11-large-surface.exe --vendor 0x15ad --width 5120 --height 2120 --iterations 20
```
