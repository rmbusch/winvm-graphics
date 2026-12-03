"""Build a local read-only tools disc for a Windows guest."""

from importlib.resources import files
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen


DRIVER_TAG = "yttrium-experimental-2026-11-02"
DRIVER_RELEASE = f"https://github.com/arehnman/yttrium-virtio-gpu/releases/tag/{DRIVER_TAG}"
DRIVER_NAME = "yttrium-viogpu3d-experimental-2026-11-02.zip"
DRIVER_URL = DRIVER_RELEASE.replace("/releases/tag/", "/releases/download/") + f"/{DRIVER_NAME}"
# GitHub REST API release asset metadata for DRIVER_TAG.
DRIVER_SHA256 = "d740f749215de5eb15f055b0f2238c4800b2385960dda450521b9577b35ddc87"
DRIVER_SIZE = 92_723_733
VOLUME_LABEL = "WINVM_TOOLS"
SOURCE_EPOCH = 946684800  # 2000-01-01 00:00:00 UTC


def add_parser(subparsers):
    parser = subparsers.add_parser("guest-media", help="build a Windows guest tools ISO on Linux")
    parser.add_argument("destination", type=Path, metavar="ISO")
    driver = parser.add_mutually_exclusive_group()
    driver.add_argument("--driver-zip", type=Path, metavar="ZIP", help="include the pinned local Yttrium driver ZIP")
    driver.add_argument("--download-driver", action="store_true", help="download and include the pinned GitHub release")


def _copy_driver(source, destination):
    digest = hashlib.sha256()
    size = 0
    with destination.open("wb") as target:
        while True:
            chunk = source.read(min(1024 * 1024, DRIVER_SIZE - size + 1))
            if not chunk:
                break
            size += len(chunk)
            if size > DRIVER_SIZE:
                raise ValueError(f"Yttrium ZIP exceeds the pinned size of {DRIVER_SIZE} bytes.")
            digest.update(chunk)
            target.write(chunk)
    if size != DRIVER_SIZE:
        raise ValueError(f"Yttrium ZIP size mismatch. Expected {DRIVER_SIZE} bytes, got {size}.")
    if digest.hexdigest() != DRIVER_SHA256:
        raise ValueError(f"Yttrium ZIP SHA-256 mismatch. Expected {DRIVER_SHA256}.")


def _readme(has_driver, has_present):
    intro = f"""WINVM_TOOLS
===========

This disc contains Windows x64 Direct3D 11 verification tools.
Run the commands in Windows PowerShell inside the guest.
Change D: to the drive letter of the WINVM_TOOLS disc.
If the guest already has a driver, go to Verify in the Windows guest.

Pinned Yttrium release
{DRIVER_RELEASE}

"""
    if has_driver:
        archive_source = "Use the release ZIP in the drivers folder on this disc."
        archive_path = rf"D:\drivers\{DRIVER_NAME}"
    else:
        archive_source = "Copy the pinned release ZIP to the guest's Downloads folder."
        archive_path = rf"$env:USERPROFILE\Downloads\{DRIVER_NAME}"
    install = rf"""Install Yttrium in a disposable Windows x64 guest
------------------------------------------------

{archive_source}
Use a guest with QEMU's VirtIO VGA graphics adapter and Venus enabled.
The experimental driver requires Windows test signing. The release publishes
the signing key, so use a disposable guest when trusting this certificate.
In the guest firmware, turn off Secure Boot if enabled. Boot
Windows, then run the following block in an administrator PowerShell.

& {{
    bcdedit.exe /set testsigning on
    if ($LASTEXITCODE -ne 0) {{ throw 'Could not enable test signing' }}
    powercfg.exe /hibernate off
    if ($LASTEXITCODE -ne 0) {{ throw 'Could not disable Fast Startup' }}
    Restart-Computer
}}

After Windows restarts, open administrator PowerShell again. Change
Win11 to Win10 if the guest runs Windows 10. Run the following block.

& {{
    $os = 'Win11'
    $zip = "{archive_path}"
    $expected = '{DRIVER_SHA256}'
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) {{
        throw 'Yttrium archive SHA-256 mismatch'
    }}
    $out = Join-Path $env:TEMP ('Yttrium-' + [guid]::NewGuid())
    Expand-Archive -LiteralPath $zip -DestinationPath $out -ErrorAction Stop
    $driver = Join-Path $out 'Install_Debug'
    Write-Host "Extracted driver files to $driver"
    certutil.exe -addstore Root "$driver\VirtIOTestCert.cer"
    if ($LASTEXITCODE -ne 0) {{ throw 'Could not install the test certificate' }}
    certutil.exe -addstore TrustedPublisher "$driver\VirtIOTestCert.cer"
    if ($LASTEXITCODE -ne 0) {{ throw 'Could not trust the test publisher in this guest' }}
    pnputil.exe /add-driver "$driver\$os\amd64\viogpu3d.inf" /install
    if ($LASTEXITCODE -notin 0, 3010) {{ throw 'Could not install the display driver' }}
    Restart-Computer
}}

If the adapter still uses its previous driver after restart, open Device
Manager, choose the VirtIO display adapter, and use Update driver >
Browse my computer for drivers. Point it at the extracted
Install_Debug\Win10\amd64 or Install_Debug\Win11\amd64 folder for your
guest. For an older Yttrium installation, remove its driver package first
as described upstream. Restart Windows after the update.

"""
    verify = r"""Verify in the Windows guest
---------------------------

After restart, open PowerShell in the guest's local desktop session.

$cd = 'D:'
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, PNPDeviceID
& "$cd\d3d11-probe.exe" --list-adapters --environment vm

Use the vendor ID reported for the VirtIO adapter in the next command.
Replace 0xNNNN with that ID.

& "$cd\d3d11-probe.exe" --environment vm --vendor 0xNNNN

Check that the JSON identifies the intended adapter and reports passing
pixel checks. If installed in the guest, run vulkaninfo --summary and
check for a Virtio-GPU Venus device bearing the expected host GPU name.
"""
    if has_present:
        verify += r"""
Run the optional windowed presentation verifier in the same session.

& "$cd\d3d11-present.exe" --vendor 0xNNNN

Keep the window visible until the tool reports its JSON result.
"""
    if has_driver:
        verify += "\nThe driver archive retains its upstream licenses and notices.\n"
    return intro + install + verify


def run(args) -> dict:
    if sys.platform != "linux":
        raise ValueError("Build guest media on Linux with xorriso or mkisofs.")
    destination = args.destination.absolute()
    if os.path.lexists(destination):
        raise FileExistsError(f"ISO destination already exists: {destination}")
    xorriso = shutil.which("xorriso")
    mkisofs = shutil.which("mkisofs") if not xorriso else None
    if not (xorriso or mkisofs):
        raise OSError("Install xorriso or mkisofs to build guest media.")
    author = [xorriso, "-no_rc", "-as", "mkisofs"] if xorriso else [mkisofs]

    payloads = files("winvm_graphics").joinpath("data")
    probe = payloads.joinpath("d3d11-probe.exe")
    if not probe.is_file():
        raise ValueError("Install a built wheel to include its compiled D3D11 guest verifier.")
    present = payloads.joinpath("d3d11-present.exe")
    has_present = present.is_file()
    executables = [probe, present] if has_present else [probe]
    has_driver = args.driver_zip is not None or args.download_driver

    with TemporaryDirectory(prefix=".winvm-media-", dir=destination.parent) as directory:
        stage = Path(directory) / "disc"
        stage.mkdir()
        included = ["README.TXT"]
        for executable in executables:
            with executable.open("rb") as source, (stage / executable.name).open("wb") as target:
                shutil.copyfileobj(source, target)
            included.append(executable.name)

        driver = None
        if has_driver:
            # Keep the authenticated ZIP intact for manual use in Windows.
            archive = stage / "drivers" / DRIVER_NAME
            archive.parent.mkdir()
            if args.download_driver:
                request = Request(DRIVER_URL, headers={"User-Agent": "winvm-graphics"})
                with urlopen(request, timeout=30) as source:
                    _copy_driver(source, archive)
            else:
                if not args.driver_zip.is_file():
                    raise ValueError(f"Yttrium ZIP must be a regular file: {args.driver_zip}")
                with args.driver_zip.open("rb") as source:
                    _copy_driver(source, archive)
            included.append(archive.relative_to(stage).as_posix())
            driver = {"release": DRIVER_RELEASE, "sha256": DRIVER_SHA256, "size": DRIVER_SIZE}

        (stage / "README.TXT").write_bytes(_readme(has_driver, has_present).replace("\n", "\r\n").encode("ascii"))
        for path in [stage, *stage.rglob("*")]:
            os.utime(path, (SOURCE_EPOCH, SOURCE_EPOCH))

        image = Path(directory) / "tools.iso"
        env = dict(os.environ, SOURCE_DATE_EPOCH=str(SOURCE_EPOCH), TZ="UTC")
        process = subprocess.run(
            [*author, "-r", "-J", "-iso-level", "2", "-V", VOLUME_LABEL, "-o", str(image), str(stage)],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
        )
        if process.returncode:
            raise OSError(f"Could not write guest tools ISO: {process.stderr.strip() or process.returncode}")
        # Publish the completed image without replacing a concurrent writer or following a symlink.
        os.link(image, destination)

    return {"written": str(destination), "volume_label": VOLUME_LABEL, "files": included, "driver": driver}
