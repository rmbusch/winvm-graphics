import argparse
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from winvm_graphics import cli, dockur, qemu


OMARCHY_COMPOSE = """\
services:
  windows:
    image: dockurr/windows:latest
    container_name: omarchy-windows
    environment:
      VERSION: "11"
      RAM_SIZE: "8G"
      CPU_CORES: "8"
      PROTECT: "Y"
    devices:
      - /dev/kvm
      - /dev/net/tun
    cap_add:
      - NET_ADMIN
    ports:
      - 127.0.0.1:8006:8006
      - 127.0.0.1:3389:3389/tcp
    volumes:
      - /var/lib/omarchy/windows/storage:/storage
"""

LIST_ENV_COMPOSE = """\
services:
    windows:
        image: dockurr/windows:6.06
        environment:
            - VERSION=11
            - PROTECT=Y
        devices:
            - /dev/kvm
"""


def parse(*argv):
    parser = argparse.ArgumentParser()
    dockur.add_parser(parser.add_subparsers(dest="command", required=True))
    return parser.parse_args(["dockur", *map(str, argv)])


class DockurComposeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.compose = self.root / "docker-compose.yml"
        self.compose.write_text(OMARCHY_COMPOSE, encoding="utf-8")

    def test_preview_vmvga_is_side_effect_free(self):
        result = dockur.run(parse("configure", self.compose, "--gpu", "vmvga"))
        self.assertEqual(result["mode"], "preview")
        self.assertEqual(result["changes"]["image"], {
            "from": "dockurr/windows:latest",
            "to": "dockurr-windows-vmvga:local",
        })
        self.assertEqual(result["changes"]["environment"]["VGA"], {"from": None, "to": "vmvga"})
        self.assertEqual(result["changes"]["environment"]["VGPU"], {"from": None, "to": "11"})
        self.assertEqual(result["changes"]["environment"]["VMVGA_HP_QUEUE"], {"from": None, "to": "1"})
        self.assertEqual(result["changes"]["environment"]["VMVGA_GBMEM_MB"], {"from": None, "to": "4095"})
        self.assertNotIn("VMVGA_DEVCAP_OVERRIDE", result["changes"]["environment"])
        self.assertEqual(result["changes"]["devices"], {"from": [], "to": ["/dev/dri"]})
        self.assertEqual(self.compose.read_text(encoding="utf-8"), OMARCHY_COMPOSE)
        self.assertEqual(list(self.root.iterdir()), [self.compose])

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_apply_idempotent_and_restore_preserves_protect_and_mode(self):
        self.compose.chmod(0o640)
        applied = dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--apply"))
        self.assertEqual(applied["mode"], "apply")
        self.assertEqual(self.compose.stat().st_mode & 0o777, 0o640)
        text = self.compose.read_text(encoding="utf-8")
        self.assertIn("image: dockurr-windows-vmvga:local", text)
        self.assertIn('PROTECT: "Y"', text)
        self.assertIn('VGA: "vmvga"', text)
        self.assertIn('VMVGA_GUESTINFO: "svga.wddm.enableHPQueue=TRUE"', text)
        self.assertIn("- /dev/dri", text)
        self.assertIn("- /dev/kvm", text)
        self.assertTrue(Path(applied["journal"]).is_file())

        # Re-applying the same settings is a no-op.
        again = dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--apply"))
        self.assertEqual(again["changes"], {})

        # Restore returns exact managed keys, image and devices and removes journal.
        restored = dockur.run(parse("restore", self.compose, "--apply"))
        self.assertEqual(restored["mode"], "apply")
        self.assertEqual(self.compose.read_text(encoding="utf-8"), OMARCHY_COMPOSE)
        self.assertEqual(self.compose.stat().st_mode & 0o777, 0o640)
        self.assertFalse(Path(applied["journal"]).exists())

    def test_switch_between_venus_and_vmvga_cleans_stale_keys(self):
        dockur.run(parse("configure", self.compose, "--gpu", "venus",
                         "--render-node", "/dev/dri/renderD128", "--apply"))
        venus_text = self.compose.read_text(encoding="utf-8")
        self.assertIn("image: dockurr/windows:6.06", venus_text)
        self.assertIn('RAM_BACKEND: "memfd"', venus_text)
        self.assertIn('RENDERNODE: "/dev/dri/renderD128"', venus_text)

        dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--wddm", "1.3",
                         "--gbmem-mb", "2048", "--debug-gpu", "--apply"))
        vmvga_text = self.compose.read_text(encoding="utf-8")
        self.assertNotIn("RAM_BACKEND", vmvga_text)
        self.assertNotIn("VMVGA_HP_QUEUE", vmvga_text)
        self.assertIn('VMVGA_GBMEM_MB: "2048"', vmvga_text)
        self.assertIn('DEBUG_GPU: "Y"', vmvga_text)

        dockur.run(parse("restore", self.compose, "--apply"))
        self.assertEqual(self.compose.read_text(encoding="utf-8"), OMARCHY_COMPOSE)

    def test_list_style_environment_and_four_space_indent(self):
        self.compose.write_text(LIST_ENV_COMPOSE, encoding="utf-8")
        dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--apply"))
        text = self.compose.read_text(encoding="utf-8")
        self.assertIn("            - VERSION=11", text)
        self.assertIn("            - PROTECT=Y", text)
        self.assertIn("            - VGA=vmvga", text)
        self.assertIn("            - VMVGA_GBMEM_MB=4095", text)
        self.assertIn("            - /dev/dri", text)

        dockur.run(parse("restore", self.compose, "--apply"))
        self.assertEqual(self.compose.read_text(encoding="utf-8"), LIST_ENV_COMPOSE)

    def test_restore_without_journal_removes_gpu_and_uses_stock_image(self):
        dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--apply"))
        Path(str(self.compose) + ".winvm-graphics.json").unlink()
        dockur.run(parse("restore", self.compose, "--stock-image", "dockurr/windows:6.06", "--apply"))
        text = self.compose.read_text(encoding="utf-8")
        self.assertIn("image: dockurr/windows:6.06", text)
        self.assertNotIn("VMVGA_", text)
        self.assertNotIn("/dev/dri", text)
        self.assertIn('PROTECT: "Y"', text)

    def test_validation_errors(self):
        with self.assertRaisesRegex(dockur.ComposeError, "128\\.\\.4095"):
            dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--gbmem-mb", "64"))
        with self.assertRaisesRegex(dockur.ComposeError, "apply only to --gpu vmvga"):
            dockur.run(parse("configure", self.compose, "--gpu", "venus", "--vgpu", "11"))
        with self.assertRaisesRegex(dockur.ComposeError, "/dev/dri/renderD"):
            dockur.run(parse("configure", self.compose, "--gpu", "vmvga", "--render-node", "/tmp/bad"))
        with self.assertRaisesRegex(dockur.ComposeError, "service 'missing'"):
            dockur.run(parse("configure", self.compose, "--service", "missing"))
        bad = self.root / "bad.yml"
        bad.write_text("version: '3'\n", encoding="utf-8")
        with self.assertRaisesRegex(dockur.ComposeError, "services:"):
            dockur.run(parse("configure", bad))

    def test_status_inspects_host_and_compose(self):
        backdoor = self.root / "enable_vmware_backdoor"
        backdoor.write_text("Y\n", encoding="utf-8")
        vk = "GPU0:\n  deviceType = PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU\n  deviceName = Radeon 890M\n"
        with patch.object(qemu, "KVM_VMWARE_BACKDOOR", backdoor), \
             patch.object(dockur.host, "command", return_value=(vk, None)), \
             patch.object(dockur.shutil, "which", return_value="/usr/bin/docker"):
            result = dockur.run(parse("status", self.compose))
        self.assertTrue(result["checks"]["kvm_vmware_backdoor"])
        self.assertTrue(result["checks"]["docker_available"])
        self.assertEqual(result["compose"]["image"], "dockurr/windows:latest")
        self.assertEqual(result["compose"]["managed_environment"], {})

    def test_cli_dispatch_dockur_and_qemu_vmvga(self):
        stdout = io.StringIO()
        with patch("sys.stdout", stdout):
            code = cli.main(["dockur", "configure", str(self.compose), "--gpu", "vmvga"])
        self.assertEqual(code, 0)
        parsed = json.loads(stdout.getvalue())
        self.assertEqual(parsed["mode"], "preview")
        self.assertEqual(parsed["changes"]["image"]["to"], "dockurr-windows-vmvga:local")

        stdout = io.StringIO()
        with patch("sys.stdout", stdout):
            code = cli.main(["qemu", "plan", "--gpu", "vmvga", "--display", "none",
                             "--disk", "/vm/win11.qcow2", "--disk-format", "qcow2"])
        self.assertEqual(code, 0)
        parsed = json.loads(stdout.getvalue())
        self.assertEqual(parsed["gpu"], "vmvga")
        self.assertEqual(parsed["env"]["VMVGA_HP_QUEUE"], "1")


if __name__ == "__main__":
    unittest.main()
