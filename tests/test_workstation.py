import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from winvm_graphics import activity, host, vmx


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "Windows.vmx"
        self.base = (b'.encoding = "windows-1252"\r\nconfig.version = "8"\r\n'
                     b'guestOS = "windows11-64"\r\ndisplayName = "caf\xe9"\r\n')
        self.file.write_bytes(self.base)

    def test_preview_keeps_original_bytes(self):
        self.assertEqual(vmx.edit(self.file, apply=False)[vmx.ENABLE], {"from": None, "to": "TRUE"})
        self.assertEqual(self.file.read_bytes(), self.base)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_reject_saved_locked_malformed_or_duplicate(self):
        for line in (b'checkpoint.vmState = "caf\xe9.vmss"', b'encryption.data = "opaque"',
                     b'checkpoint.vmState = "a.vmss"', b'mks.enable3d = true',
                     b'mks.enable3d="TRUE"\nMKS.Enable3D="FALSE"', b'mks.enable3d = "bogus"'):
            with self.subTest(line=line):
                self.file.write_bytes(self.base + line)
                with self.assertRaises(vmx.ConfigError):
                    vmx.edit(self.file, apply=False)
        self.file.write_bytes(self.base)
        (self.file.parent / "disk.vmdk.lck").mkdir()
        with self.assertRaisesRegex(vmx.ConfigError, "locked"):
            vmx.edit(self.file, apply=False)

    @unittest.skipUnless(os.name == "posix", "Linux transaction")
    @patch.object(vmx, "ensure_idle")
    def test_apply_repair_retry_restore_after_boot(self, _):
        self.file.write_bytes(self.base + b'MKS.enable3d = "false" # old\r\n')
        self.file.chmod(0o640)
        vmx.edit(self.file, apply=True)
        vmx.edit(self.file, apply=True, radv=True)
        self.assertEqual(vmx.edit(self.file, apply=True, radv=True), {})
        post_boot = b'uuid.location = "unrelated"\r\n'
        with self.file.open("ab") as stream:
            stream.write(post_boot)
        vmx.edit(self.file, apply=True, restore=True)
        self.assertEqual(self.file.read_bytes(), self.base + b'MKS.enable3d = "false" # old\r\n' + post_boot)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)
        self.assertEqual(vmx.edit(self.file, apply=True, restore=True), {})

    @unittest.skipUnless(os.name == "posix", "Linux transaction")
    def test_recover_interrupted_apply(self):
        journal = self.file.with_name(self.file.name + ".winvm-graphics.json")
        journal.write_text(json.dumps({vmx.ENABLE: None}))
        with patch.object(vmx, "ensure_idle"):
            vmx.edit(self.file, apply=True)
            vmx.edit(self.file, apply=True, restore=True)
        self.assertEqual(self.file.read_bytes(), self.base)

    def test_radv_needs_rejection_and_presentation_on_same_device(self):
        radv = ("Vulkan Renderer: Vulkan Device 0:\nDriver Name= 'radv'\n"
                "Device supported= no\nPresentation support= true\n")
        rejected = "Vulkan Renderer: No supported Vulkan device/driver found (See mks.vk.allowUnsupportedDevices)"
        self.assertTrue(host.rejected_radv(radv + rejected))
        self.assertFalse(host.rejected_radv(radv))
        self.assertFalse(host.rejected_radv(radv.replace("true", "false") +
                         "Vulkan Renderer: Vulkan Device 1:\nPresentation support= true\n" + rejected))

    def test_renderer_uses_effective_capability(self):
        log = ("Found Full Renderer: ISBRenderer (VKRenderer)\n"
               "SVGAFeature renderer (before clamping) svga.supports3D bool 1\n")
        self.assertEqual(host.renderer(log)["status"], "unknown")
        self.assertEqual(host.renderer(log + "SVGAFeature renderer (after  clamping) svga.supports3D bool 0")["status"], "disabled")
        self.assertEqual(host.renderer(log + "SVGAFeature renderer (after  clamping) svga.supports3D bool 1")["status"], "3d-advertised")
        failed = log + "SVGAFeature renderer (after  clamping) svga.supports3D bool 1\nVMX_PowerOn: ModuleTable_PowerOn = 0"
        self.assertEqual(host.renderer(failed)["status"], "power-on-failed")
        self.assertEqual(host.renderer(failed + "\nVMX_PowerOn: VMX build 123\n")["status"], "unknown")

    def test_vulkan_summary(self):
        summary = "Devices:\nGPU0:\n deviceName = Radeon\n deviceType = DISCRETE_GPU\nGPU1:\n deviceType = CPU\n deviceName = llvmpipe\n"
        self.assertEqual([d["deviceType"] for d in host.vulkan_devices(summary)], ["DISCRETE_GPU", "CPU"])

    def test_ubuntu_vulkaninfo_reports_physical_device_type_without_vk_prefix(self):
        for kind, expected in (("DISCRETE_GPU", True), ("INTEGRATED_GPU", True), ("CPU", False)):
            summary = f"GPU0:\n deviceName = test\n deviceType = PHYSICAL_DEVICE_TYPE_{kind}\n"
            with self.subTest(kind=kind), patch.object(host, "command", side_effect=[
                    (summary, None), ("VMware Workstation", None)]):
                self.assertEqual(host.doctor()["checks"]["hardware_vulkan_device"], expected)

    def test_drm_usage(self):
        raw = "drm-client-id:\t9\ndrm-pdev:\t0000:01:00.0\ndrm-engine-gfx:\t7842 ns\ndrm-engine-capacity-gfx:\t2\n"
        self.assertEqual(activity.read_engines(raw), {("0000:01:00.0", "9", "gfx"): 7842})

    def test_copy_engine_is_not_a_graphics_measurement(self):
        key = ("0000:01:00.0", "3", "dma")
        with patch.object(activity, "counters", side_effect=[{key: 6}, {key: 42}]), patch.object(activity.time, "sleep"):
            result = activity.sample(None, 1, 123)
        self.assertTrue(result["activity_observed"])
        self.assertFalse(result["graphics_activity_observed"])
