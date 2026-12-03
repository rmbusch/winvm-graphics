import argparse
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from winvm_graphics import media


def parse(*argv):
    parser = argparse.ArgumentParser()
    media.add_parser(parser.add_subparsers(dest="command", required=True))
    return parser.parse_args(["guest-media", *map(str, argv)])


class GuestMediaTests(unittest.TestCase):
    def setUp(self):
        directory = self.enter_patch(TemporaryDirectory())
        self.root = Path(directory) / "media testing files"
        self.destination = self.root / "Guest tools, local.iso"
        self.package = self.root / "test package"
        self.data = self.package / "data"
        self.data.mkdir(parents=True)
        (self.data / "d3d11-probe.exe").write_bytes(b"fixture probe")
        self.enter_patch(patch.object(media, "files", return_value=self.package))

    def enter_patch(self, context):
        result = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return result

    def mock_author(self):
        self.enter_patch(patch.object(media.sys, "platform", "linux"))
        self.enter_patch(patch.object(media.shutil, "which",
                                     side_effect={"xorriso": None, "mkisofs": "/usr/bin/mkisofs"}.get))
        return self.enter_patch(patch.object(media.subprocess, "run"))

    def test_tools_only_is_offline_and_supports_paths_with_spaces(self):
        author = self.mock_author()
        download = self.enter_patch(patch.object(media, "urlopen"))
        (self.data / "d3d11-present.exe").write_bytes(b"fixture present")

        def build(argv, **kwargs):
            self.assertEqual(argv[:3], ["/usr/bin/mkisofs", "-r", "-J"])
            source = Path(argv[-1])
            self.assertEqual((source / "d3d11-probe.exe").read_bytes(), b"fixture probe")
            self.assertEqual((source / "d3d11-present.exe").read_bytes(), b"fixture present")
            readme = (source / "README.TXT").read_bytes()
            self.assertIn(b"d3d11-present.exe", readme)
            self.assertIn(rb"$env:USERPROFILE\Downloads\yttrium", readme)
            self.assertNotIn(b"\n", readme.replace(b"\r\n", b""))
            self.assertFalse((source / "drivers").exists())
            Path(argv[argv.index("-o") + 1]).write_bytes(b"fixture ISO")
            return subprocess.CompletedProcess(argv, 0)

        author.side_effect = build
        result = media.run(parse(self.destination))
        self.assertEqual(result["written"], str(self.destination))
        self.assertEqual(result["files"], ["README.TXT", "d3d11-probe.exe", "d3d11-present.exe"])
        self.assertIsNone(result["driver"])
        self.assertEqual(self.destination.read_bytes(), b"fixture ISO")
        self.assertEqual(list(self.root.glob(".winvm-media-*")), [])
        download.assert_not_called()

    def test_rejects_hash_and_size_mismatches_before_authoring(self):
        author = self.mock_author()
        archive = self.root / "unverified driver.zip"
        self.enter_patch(patch.object(media, "DRIVER_SIZE", 6))
        for value, message in ((b"badzip", "SHA-256 mismatch"), (b"short", "size mismatch"),
                               (b"toolong", "exceeds the pinned size")):
            with self.subTest(value=value):
                archive.write_bytes(value)
                with self.assertRaisesRegex(ValueError, message):
                    media.run(parse(self.destination, "--driver-zip", archive))
                self.assertEqual(archive.read_bytes(), value)
                self.assertFalse(self.destination.exists())
                self.assertEqual(list(self.root.glob(".winvm-media-*")), [])
        author.assert_not_called()

    def test_download_is_explicit_and_publishes_only_verified_original_zip(self):
        author = self.mock_author()
        archive_data = io.BytesIO()
        with zipfile.ZipFile(archive_data, "w") as archive:
            archive.writestr("Install_Debug/Win11/amd64/viogpu3d.inf", b"fixture driver")
        payload = archive_data.getvalue()
        expected = hashlib.sha256(payload).hexdigest()
        self.enter_patch(patch.object(media, "DRIVER_SIZE", len(payload)))
        self.enter_patch(patch.object(media, "DRIVER_SHA256", expected))
        requested = self.enter_patch(patch.object(media, "urlopen", return_value=io.BytesIO(payload)))

        def build(argv, **kwargs):
            stage = Path(argv[-1])
            staged_driver = stage / "drivers"
            self.assertEqual(list(staged_driver.iterdir()), [staged_driver / media.DRIVER_NAME])
            self.assertEqual((staged_driver / media.DRIVER_NAME).read_bytes(), payload)
            readme = (stage / "README.TXT").read_text()
            self.assertIn(expected, readme)
            self.assertIn(r"$driver\$os\amd64\viogpu3d.inf", readme)
            self.assertIn("certutil.exe -addstore Root", readme)
            self.assertNotIn("d3d11-present.exe", readme)
            Path(argv[argv.index("-o") + 1]).write_bytes(b"fixture ISO")
            return subprocess.CompletedProcess(argv, 0)

        author.side_effect = build
        result = media.run(parse(self.destination, "--download-driver"))
        request = requested.call_args.args[0]
        self.assertEqual(request.full_url, media.DRIVER_URL)
        self.assertEqual(result["driver"], {"release": media.DRIVER_RELEASE, "sha256": expected, "size": len(payload)})
        self.assertIn(f"drivers/{media.DRIVER_NAME}", result["files"])

    def test_existing_iso_is_preserved_without_authoring_or_network(self):
        author = self.mock_author()
        download = self.enter_patch(patch.object(media, "urlopen"))
        self.destination.write_bytes(b"existing ISO")
        with self.assertRaisesRegex(FileExistsError, "already exists"):
            media.run(parse(self.destination, "--download-driver"))
        self.assertEqual(self.destination.read_bytes(), b"existing ISO")
        author.assert_not_called()
        download.assert_not_called()

    def test_concurrent_destination_is_preserved(self):
        author = self.mock_author()

        def build(argv, **kwargs):
            Path(argv[argv.index("-o") + 1]).write_bytes(b"ours")
            self.destination.write_bytes(b"concurrent writer")
            return subprocess.CompletedProcess(argv, 0)

        author.side_effect = build
        with self.assertRaises(FileExistsError):
            media.run(parse(self.destination))
        self.assertEqual(self.destination.read_bytes(), b"concurrent writer")
        self.assertEqual(list(self.root.glob(".winvm-media-*")), [])

    @unittest.skipUnless(sys.platform == "linux" and (shutil.which("xorriso") or shutil.which("mkisofs")),
                         "requires xorriso or mkisofs on Linux")
    def test_iso_has_joliet_files_and_readable_payload(self):
        archive = self.root / "local package.zip"
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("Install_Debug/VirtIOTestCert.cer", b"fixture certificate")
        payload = archive.read_bytes()
        self.enter_patch(patch.object(media, "DRIVER_SIZE", len(payload)))
        self.enter_patch(patch.object(media, "DRIVER_SHA256", hashlib.sha256(payload).hexdigest()))
        (self.data / "d3d11-present.exe").write_bytes(b"fixture present")
        media.run(parse(self.destination, "--driver-zip", archive))
        image = self.destination.read_bytes()
        self.assertEqual(image[32768:32775], b"\x01CD001\x01")
        self.assertEqual(image[32808:32840].rstrip(), b"WINVM_TOOLS")
        self.assertIn(b"\x02CD001\x01", image[34816:65536])
        for name in ("README.TXT", "d3d11-probe.exe", "d3d11-present.exe", "drivers", media.DRIVER_NAME):
            self.assertIn(name.encode("utf-16-be"), image)
        for contents in (b"fixture probe", b"fixture present", payload, b"Verify in the Windows guest"):
            self.assertIn(contents, image)
        if shutil.which("xorriso"):
            second = self.root / "same contents.iso"
            media.run(parse(second, "--driver-zip", archive))
            self.assertEqual(second.read_bytes(), image)


if __name__ == "__main__":
    unittest.main()
