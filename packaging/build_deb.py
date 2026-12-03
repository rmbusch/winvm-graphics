"""Build the Debian/Ubuntu binary package from the project release wheel."""

import argparse
from configparser import ConfigParser
from email.parser import BytesParser
import gzip
from hashlib import md5
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


PACKAGING = Path(__file__).resolve().parent
PROJECT = PACKAGING.parent
PACKAGE = "winvm-graphics"
MODULE = "winvm_graphics"
ARCH = "amd64"
PYTHON_MIN = "3.9"
DEFAULT_MAINTAINER = "winvm-graphics contributors <maintainer@example.invalid>"
PYTHON_DIR = Path("usr/lib/python3/dist-packages")
DOC_DIR = Path("usr/share/doc") / PACKAGE
DOCS = ("README.md", "docs/qemu.md", "docs/vmvga.md", "docs/guest-media.md", "docs/omarchy.md", "guest/README.md",
        "guest/PRESENT.md", "guest/evidence/native-radeon.json", "packaging/README.md", "vmvga/README.md",
        "validation/kvm-linux/README.md", "validation/vmvga-radv/README.md",
        "validation/kvm-linux/evidence/environment.json", "validation/kvm-linux/evidence/summary-computed.json",
        "validation/kvm-linux/evidence/trial-b2-packaged-cli/host/winvm-graphics-qemu-plan.json",
        "validation/rdp/README.md", "validation/rdp/repro/in-session.ps1")
LAUNCHER = """#!/usr/bin/python3
from winvm_graphics.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
"""


def write_file(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)


def unpack_wheel(wheel_path, site_dir):
    match = re.fullmatch(r"winvm_graphics-([0-9]+(?:\.[0-9]+)*)-py3-none-any\.whl", wheel_path.name)
    if not match:
        raise ValueError("expected a winvm_graphics-<release>-py3-none-any.whl wheel")
    version = match[1]
    dist_info = f"{MODULE}-{version}.dist-info"
    with ZipFile(wheel_path) as wheel:
        metadata = wheel.read(f"{dist_info}/METADATA")
        fields = BytesParser().parsebytes(metadata, headersonly=True)
        if (fields["Name"] != PACKAGE or fields["Version"] != version
                or fields["Requires-Python"] != f">={PYTHON_MIN}" or fields.get_all("Requires-Dist")):
            raise ValueError("wheel metadata does not match the Debian package's name, version or dependencies")
        entry_points = wheel.read(f"{dist_info}/entry_points.txt")
        config = ConfigParser(interpolation=None)
        config.read_string(entry_points.decode("utf-8"))
        if config.get("console_scripts", PACKAGE, fallback=None) != f"{MODULE}.cli:main":
            raise ValueError(f"wheel is missing the {PACKAGE} console entry point")

        names = wheel.namelist()
        for required in (f"{MODULE}/__init__.py", f"{MODULE}/cli.py",
                         f"{MODULE}/data/d3d11-probe.exe", f"{MODULE}/data/d3d11-present.exe"):
            if required not in names:
                raise ValueError(f"wheel is missing {required}")
        for member in wheel.infolist():
            name = member.filename
            if member.is_dir() or not name.startswith(f"{MODULE}/"):
                continue
            parts = name.split("/")
            if any(part in (".", "..") or not re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in parts):
                raise ValueError(f"invalid wheel member path: {name!r}")
            if not name.endswith((".pyc", ".pyo")):
                write_file(site_dir.joinpath(*parts), wheel.read(member))

    write_file(site_dir / dist_info / "METADATA", metadata)
    write_file(site_dir / dist_info / "entry_points.txt", entry_points)
    write_file(site_dir / dist_info / "INSTALLER", b"debian\n")
    return version


def install_docs(tree, version):
    for name in DOCS:
        contents = (PROJECT / name).read_text(encoding="utf-8")
        write_file(tree / DOC_DIR / name, contents.encode("utf-8"))
    heading, notice, terms = (PROJECT / "LICENSE").read_text(encoding="utf-8").strip().split("\n\n", 2)
    if heading != "MIT License" or not notice.startswith("Copyright (c) "):
        raise ValueError("update Debian copyright generation to match the project LICENSE")
    copyright_text = (
        "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/\n"
        f"Upstream-Name: {PACKAGE}\n"
        "Source: The winvm-graphics source checkout and its release wheel.\n\n"
        "Files: *\n"
        f"Copyright: {notice.removeprefix('Copyright (c) ')}\n"
        "License: Expat\n"
        + "".join(f" {line or '.'}\n" for line in terms.splitlines())
    )
    write_file(tree / DOC_DIR / "copyright", copyright_text.encode("utf-8"))

    changelog = (PACKAGING / "changelog").read_text(encoding="utf-8")
    if not changelog.startswith(f"{PACKAGE} ({version}) "):
        raise ValueError(f"packaging/changelog does not start with release {version}")
    write_file(tree / DOC_DIR / "changelog.Debian.gz", gzip.compress(changelog.encode("utf-8"), mtime=0))


def write_control(tree, version, maintainer):
    files = sorted(path for path in (tree / "usr").rglob("*") if path.is_file())
    installed_size = sum((path.stat().st_size + 1023) // 1024 for path in files)
    installed_size += sum(path.is_dir() for path in tree.rglob("*"))
    control = f"""Package: {PACKAGE}
Version: {version}
Section: utils
Priority: optional
Architecture: {ARCH}
Maintainer: {maintainer}
Installed-Size: {installed_size}
Depends: python3 (>= {PYTHON_MIN})
Suggests: vulkan-tools, qemu-system-x86, flatpak, xorriso
Description: shared GPU graphics tooling for Windows virtual machines
 Configure VMware Workstation guests or plan and launch QEMU/KVM guests
 on an x86-64 Linux host. Includes Windows x64 Direct3D 11 verification
 and frame-pacing tools, plus commands to sample host GPU activity.
"""
    debian = tree / "DEBIAN"
    write_file(debian / "control", control.encode("utf-8"))
    checksums = "".join(f"{md5(path.read_bytes(), usedforsecurity=False).hexdigest()}  "
                        f"{path.relative_to(tree).as_posix()}\n" for path in files)
    write_file(debian / "md5sums", checksums.encode("ascii"))
    for script in ("postinst", "prerm"):
        write_file(debian / script, (PACKAGING / script).read_text(encoding="utf-8").encode("utf-8"))


def build(wheel_path, output_dir, maintainer):
    if not re.fullmatch(r"[^<>\r\n]+ <[^\s<>@]+@[^\s<>@]+>", maintainer):
        raise ValueError("maintainer must be in the form 'Name <email>'")
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        raise ValueError("dpkg-deb is required on the build host")
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    if epoch < 0:
        raise ValueError("SOURCE_DATE_EPOCH must be a non-negative Unix timestamp")
    env = dict(os.environ, SOURCE_DATE_EPOCH=str(epoch), DPKG_DEB_THREADS_MAX="1")
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".deb-build-", dir=output_dir) as temp:
        tree = Path(temp) / "stage"
        version = unpack_wheel(wheel_path, tree / PYTHON_DIR)
        launcher = tree / "usr/bin" / PACKAGE
        write_file(launcher, LAUNCHER.encode("ascii"))
        install_docs(tree, version)
        write_control(tree, version, maintainer)
        executables = {launcher, tree / "DEBIAN/postinst", tree / "DEBIAN/prerm"}
        for path in [tree, *tree.rglob("*")]:
            path.chmod(0o755 if path.is_dir() or path in executables else 0o644)
            os.utime(path, (epoch, epoch))
        name = f"{PACKAGE}_{version}_{ARCH}.deb"
        archive = Path(temp) / name
        subprocess.run([dpkg_deb, "--root-owner-group", "--uniform-compression", "-Zxz", "-z6",
                        "--build", str(tree), str(archive)], check=True, env=env)
        archive.chmod(0o644)
        return archive.replace(output_dir / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path, help="built winvm-graphics release wheel")
    parser.add_argument("--output-dir", type=Path, default=PROJECT / "dist", help="output directory (default: dist)")
    parser.add_argument("--maintainer", default=DEFAULT_MAINTAINER, help="Debian maintainer in the form 'Name <email>'")
    args = parser.parse_args()
    try:
        print(build(args.wheel, args.output_dir, args.maintainer))
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
