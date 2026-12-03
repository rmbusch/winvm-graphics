"""Exercise the release wheel-to-deb path with dpkg, without installing anything."""

from hashlib import md5
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"
WHEEL = ROOT / "dist" / f"winvm_graphics-{VERSION}-py3-none-any.whl"
DEB = f"winvm-graphics_{VERSION}_amd64.deb"
DPKG_DEB = shutil.which("dpkg-deb")
EPOCH = 1700000000


@unittest.skipUnless(sys.platform == "linux" and DPKG_DEB and WHEEL.is_file(),
                     "requires Linux, dpkg-deb, and the built release wheel in dist/")
class DebianPackageTest(unittest.TestCase):
    def test_rebuild_metadata_and_offline_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            command = [sys.executable, ROOT / "packaging/build_deb.py", WHEEL, "--output-dir"]
            env = dict(os.environ, SOURCE_DATE_EPOCH=str(EPOCH))
            output = base / "first"
            subprocess.run([*command, output], env=env, umask=0o022, check=True, capture_output=True)
            subprocess.run([*command, base / "second"], env=env, umask=0o077, check=True, capture_output=True)
            archive = output / DEB
            self.assertTrue(archive.read_bytes() == (base / "second" / DEB).read_bytes(),
                            "repeat builds must produce identical bytes with different umasks")

            fields = subprocess.check_output([DPKG_DEB, "--field", archive], text=True)
            for field in ("Package: winvm-graphics", f"Version: {VERSION}", "Architecture: amd64",
                          "Depends: python3 (>= 3.9)"):
                self.assertIn(field, fields.splitlines())
            suggests = subprocess.check_output([DPKG_DEB, "--field", archive, "Suggests"], text=True)
            self.assertLessEqual({"vulkan-tools", "qemu-system-x86", "flatpak", "xorriso"},
                                 set(suggests.strip().split(", ")))

            for flag, executables in (("--fsys-tarfile", {"./usr/bin/winvm-graphics"}),
                                      ("--ctrl-tarfile", {"./postinst", "./prerm"})):
                tar_bytes = subprocess.check_output([DPKG_DEB, flag, archive])
                with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as members:
                    for item in members.getmembers():
                        self.assertEqual((item.uid, item.gid, item.mtime), (0, 0, EPOCH), item.name)
                        mode = 0o755 if item.isdir() or item.name in executables else 0o644
                        self.assertEqual(item.mode, mode, item.name)

            stage = base / "extract"
            subprocess.run([DPKG_DEB, "--raw-extract", archive, stage], check=True)
            doc_dir = stage / "usr/share/doc/winvm-graphics"
            for name in ("README.md", "docs/qemu.md", "docs/guest-media.md", "guest/README.md",
                         "guest/PRESENT.md", "guest/evidence/native-radeon.json", "packaging/README.md"):
                self.assertEqual((doc_dir / name).read_text(encoding="utf-8"),
                                 (ROOT / name).read_text(encoding="utf-8"))
            copyright_text = (doc_dir / "copyright").read_text(encoding="utf-8")
            self.assertIn("License: Expat\n", copyright_text)
            terms = "\n".join("" if line == " ." else line[1:]
                              for line in copyright_text.split("License: Expat\n")[1].splitlines())
            self.assertEqual(terms, (ROOT / "LICENSE").read_text(encoding="utf-8").strip().split("\n\n", 2)[2])
            sums = (stage / "DEBIAN/md5sums").read_text(encoding="ascii").splitlines()
            for entry in sums:
                checksum, name = entry.split("  ", 1)
                self.assertEqual(md5((stage / name).read_bytes(), usedforsecurity=False).hexdigest(), checksum)

            launcher = stage / "usr/bin/winvm-graphics"
            self.assertEqual(launcher.read_text(encoding="ascii").splitlines()[0], "#!/usr/bin/python3")
            cli_env = {"PATH": str(base / "empty-path"), "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                       "PYTHONPATH": str(stage / "usr/lib/python3/dist-packages")}
            help_text = subprocess.check_output([launcher, "--help"], cwd=base, env=cli_env, text=True)
            self.assertIn("export-probe", help_text)
            self.assertIn("guest-media", help_text)
            self.assertIn("qemu", help_text)

            plan = subprocess.check_output([launcher, "qemu", "plan", "--backend", "flatpak", "--disk",
                                            "/offline/windows.qcow2", "--disk-format", "qcow2"],
                                           cwd=base, env=cli_env, text=True)
            self.assertEqual(json.loads(plan)["argv"][:2], ["flatpak", "run"])

            # Keep the released launcher's GPU path in sync with the on-hardware B2 run.
            recorded = doc_dir / "validation/kvm-linux/evidence/trial-b2-packaged-cli/host/winvm-graphics-qemu-plan.json"
            plan = subprocess.check_output([
                launcher, "qemu", "plan", "--display", "egl-headless", "--render-node", "/dev/dri/renderD128",
                "--disk", "/lab/vm/trial-b2.qcow2", "--disk-format", "qcow2",
                "--uefi-code", "/usr/share/OVMF/OVMF_CODE_4M.fd", "--uefi-vars", "/lab/vm/trial-b2_VARS.fd",
                "--cdrom", "/lab/run/payload-trial-b2.iso", "--persist", "--memory-gib", "6",
                "--cpus", "4", "--hostmem-gib", "1",
            ], cwd=base, env=cli_env, text=True)
            self.assertEqual(json.loads(plan), json.loads(recorded.read_text()))

            with ZipFile(WHEEL) as wheel:
                for name, options in (("d3d11-probe.exe", []), ("d3d11-present.exe", ["--presentation"])):
                    probe = base / name
                    subprocess.run([launcher, "export-probe", *options, probe], cwd=base, env=cli_env,
                                   check=True, capture_output=True)
                    payload = probe.read_bytes()
                    self.assertTrue(payload == wheel.read(f"winvm_graphics/data/{name}"),
                                    f"the exported {name} must match the wheel payload")
                    self.assertEqual(payload[:2], b"MZ")
                    pe_offset, = struct.unpack_from("<I", payload, 0x3C)
                    self.assertEqual(payload[pe_offset:pe_offset + 4], b"PE\0\0")
                    machine, = struct.unpack_from("<H", payload, pe_offset + 4)
                    self.assertEqual(machine, 0x8664)
