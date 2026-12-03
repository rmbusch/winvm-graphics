import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from winvm_graphics import qemu


DISK = ("--disk", "/vm/Windows 11, clean.qcow2", "--disk-format", "qcow2")
EGL = ("--display", "egl-headless", "--render-node", "/dev/dri/renderD129")
OVMF = ("--uefi-code", "/firmware/CODE.fd", "--uefi-vars", "/vm/Windows VARS.fd")


def parse(*argv):
    parser = argparse.ArgumentParser()
    qemu.add_parser(parser.add_subparsers(dest="command", required=True))
    return parser.parse_args(["qemu", *argv])


def values(argv, option):
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == option]


class QemuPlanTests(unittest.TestCase):
    def test_plan_is_side_effect_free_and_defaults_to_ephemeral_desktop(self):
        with patch.object(qemu.subprocess, "run") as process, patch.object(qemu.os, "access") as access:
            result = qemu.run(parse("plan", *DISK, *OVMF, "--cdrom", "/vm/probe tools.iso"))
        process.assert_not_called()
        access.assert_not_called()
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertFalse(result["persistent"])
        argv = result["argv"]
        self.assertEqual(argv[0], "qemu-system-x86_64")
        self.assertEqual(values(argv, "-accel"), ["kvm"])
        self.assertEqual(values(argv, "-machine"), ["q35,memory-backend=pc.ram"])
        self.assertEqual(values(argv, "-m"), ["8G"])
        self.assertEqual(values(argv, "-object"), ["memory-backend-memfd,id=pc.ram,size=8G,share=on"])
        self.assertIn("virtio-vga-gl,id=yttrium,blob=on,venus=on,hostmem=4G", values(argv, "-device"))
        self.assertEqual(values(argv, "-vga"), ["none"])
        self.assertEqual(values(argv, "-display"), ["gtk,gl=on"])
        self.assertEqual(values(argv, "-monitor"), ["none"])
        self.assertEqual(values(argv, "-nic"), ["none"])
        self.assertNotIn("-netdev", argv)
        self.assertNotIn("-vnc", argv)
        self.assertNotIn("-qmp", argv)
        self.assertEqual(values(argv, "-drive"), [
            "if=pflash,unit=0,format=raw,readonly=on,file=/firmware/CODE.fd",
            "if=pflash,unit=1,format=raw,file=/vm/Windows VARS.fd,snapshot=on",
            "if=none,id=bootdisk,format=qcow2,file=/vm/Windows 11,, clean.qcow2,snapshot=on",
            "if=none,id=cdrom,media=cdrom,format=raw,readonly=on,file=/vm/probe tools.iso",
        ])
        self.assertIn("ide-hd,bus=ide.0,drive=bootdisk,bootindex=1", values(argv, "-device"))
        self.assertIn("ide-cd,bus=ide.1,drive=cdrom", values(argv, "-device"))

    def test_headless_without_network_or_desktop(self):
        argv = qemu.run(parse("plan", *DISK, *EGL, "--qemu-binary", "/opt/qemu/bin/qemu-system-x86_64",
                              "--honor-guest-pat", "--memory-gib", "12", "--cpus", "6",
                              "--hostmem-gib", "8"))["argv"]
        self.assertEqual(argv[0], "/opt/qemu/bin/qemu-system-x86_64")
        self.assertEqual(values(argv, "-display"), ["egl-headless,rendernode=/dev/dri/renderD129"])
        self.assertEqual(values(argv, "-accel"), ["kvm,honor-guest-pat=on"])
        self.assertEqual(values(argv, "-object"), ["memory-backend-memfd,id=pc.ram,size=12G,share=on"])
        self.assertEqual(values(argv, "-smp"), ["6,sockets=1,cores=6,threads=1"])
        self.assertNotIn("-nographic", argv)
        self.assertNotIn("-vnc", argv)
        self.assertNotIn("-netdev", argv)

    def test_opt_in_ports_bind_loopback_and_persist_writes_only_on_request(self):
        result = qemu.run(parse("plan", "--disk", "/vm/windows.raw", "--disk-format", "raw",
                                "--disk-bus", "virtio-scsi", *OVMF, *EGL, "--persist", "--backend", "flatpak",
                                "--network", "--ssh-port", "2222", "--rdp-port", "13389", "--vnc-display", "7"))
        argv = result["argv"]
        self.assertTrue(result["persistent"])
        self.assertEqual(argv[:4], ["flatpak", "run", "--die-with-parent", "org.qemu.yttrium"])
        self.assertEqual(values(argv, "-drive"), [
            "if=pflash,unit=0,format=raw,readonly=on,file=/firmware/CODE.fd",
            "if=pflash,unit=1,format=raw,file=/vm/Windows VARS.fd",
            "if=none,id=bootdisk,format=raw,file=/vm/windows.raw",
        ])
        self.assertIn("virtio-scsi-pci,id=scsi0", values(argv, "-device"))
        self.assertIn("scsi-hd,bus=scsi0.0,drive=bootdisk,bootindex=1", values(argv, "-device"))
        self.assertEqual(values(argv, "-netdev"), ["user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:13389-:3389"])
        self.assertEqual(values(argv, "-vnc"), ["127.0.0.1:7"])

    def test_virtio_block_and_outbound_only_network(self):
        argv = qemu.run(parse("plan", *DISK, "--disk-bus", "virtio", "--network"))["argv"]
        self.assertIn("virtio-blk-pci,drive=bootdisk,bootindex=1", values(argv, "-device"))
        self.assertEqual(values(argv, "-netdev"), ["user,id=net0"])

    def test_conflicting_options_fail_before_startup(self):
        invalid = [
            (("--display", "egl-headless"), "--render-node is required"),
            (("--render-node", "/dev/dri/renderD128"), "--render-node is required"),
            (("--backend", "flatpak", "--qemu-binary", "/bin/qemu"), "--backend system"),
            (("--uefi-vars", "/vm/vars.fd"), "together"),
            (("--hostmem-gib", "3"), "power of two"),
            (("--memory-gib", "0"), "must be positive"),
            (("--cpus", "-2"), "must be positive"),
            (("--ssh-port", "2222"), "requires --network"),
            (("--network", "--ssh-port", "65536"), "TCP port"),
            (("--vnc-display", "0"), "requires egl-headless"),
            ((*EGL, "--vnc-display", "100"), "display number"),
            ((*EGL, "--network", "--vnc-display", "0", "--ssh-port", "5900"), "different TCP ports"),
            (("--display", "none"), "only supported with --gpu vmvga"),
            (("--vgpu", "11"), "apply only to --gpu vmvga"),
            (("--wddm", "2.0"), "apply only to --gpu vmvga"),
            (("--gbmem-mb", "4095"), "apply only to --gpu vmvga"),
            (("--gpu", "vmvga", "--backend", "flatpak"), "requires --backend system"),
            (("--gpu", "vmvga", "--gbmem-mb", "64"), "128\\.\\.4095"),
            (("--gpu", "vmvga", "--gbmem-mb", "4096"), "128\\.\\.4095"),
        ]
        with patch.object(qemu.subprocess, "run") as process:
            for argv, message in invalid:
                with self.subTest(argv=argv), self.assertRaisesRegex(ValueError, message):
                    qemu.run(parse("launch", *DISK, *argv))
        process.assert_not_called()

    def test_vmvga_plan_defaults_wddm20_and_headless_display(self):
        result = qemu.run(parse("plan", "--gpu", "vmvga", "--display", "none",
                                "--qemu-binary", "/opt/vmvga/qemu-system-x86_64",
                                *DISK, *OVMF, "--network", "--rdp-port", "13389", "--vnc-display", "1"))
        self.assertEqual(result["gpu"], "vmvga")
        self.assertEqual(result["vgpu"], 11)
        self.assertEqual(result["wddm"], "2.0")
        self.assertEqual(result["env"], {
            "VMVGA_CAP2_EXTRA": "0x10000",
            "VMVGA_HP_QUEUE": "1",
            "VMVGA_GUESTINFO": "svga.wddm.enableHPQueue=TRUE",
            "VMVGA_GBMEM_MB": "4095",
        })
        self.assertNotIn("VMVGA_DEVCAP_OVERRIDE", result["env"])
        argv = result["argv"]
        self.assertEqual(values(argv, "-machine"), ["q35,vmport=on"])
        self.assertIn("vmvga,vgpu=11", values(argv, "-device"))
        self.assertEqual(values(argv, "-display"), ["none"])
        self.assertEqual(values(argv, "-vnc"), ["127.0.0.1:1"])
        self.assertNotIn("-object", argv)

    def test_vmvga_wddm13_and_custom_gbmem(self):
        result = qemu.run(parse("plan", "--gpu", "vmvga", "--vgpu", "10", "--wddm", "1.3",
                                "--gbmem-mb", "2048", *DISK))
        self.assertEqual(result["vgpu"], 10)
        self.assertEqual(result["wddm"], "1.3")
        self.assertEqual(result["env"], {
            "VMVGA_CAP2_EXTRA": "0x10000",
            "VMVGA_GBMEM_MB": "2048",
        })
        self.assertIn("vmvga,vgpu=10", values(result["argv"], "-device"))
        self.assertEqual(values(result["argv"], "-display"), ["gtk"])

    def test_recorded_b2_venus_plan_remains_unchanged(self):
        recorded = Path(__file__).resolve().parents[1] / (
            "validation/kvm-linux/evidence/trial-b2-packaged-cli/host/winvm-graphics-qemu-plan.json"
        )
        result = qemu.run(parse(
            "plan", "--display", "egl-headless", "--render-node", "/dev/dri/renderD128",
            "--disk", "/lab/vm/trial-b2.qcow2", "--disk-format", "qcow2",
            "--uefi-code", "/usr/share/OVMF/OVMF_CODE_4M.fd", "--uefi-vars", "/lab/vm/trial-b2_VARS.fd",
            "--cdrom", "/lab/run/payload-trial-b2.iso", "--persist", "--memory-gib", "6",
            "--cpus", "4", "--hostmem-gib", "1",
        ))
        self.assertEqual(result, json.loads(recorded.read_text(encoding="utf-8")))


class QemuRuntimeTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("system", "Linux"), ("machine", "x86_64")):
            mock = patch.object(qemu.platform, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_distro_dependencies_deferred_until_guest_boot_are_checked_early(self):
        exe = "/usr/bin/qemu-system-x86_64"
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            release = Path(directory, "os-release")
            release.write_text('ID=ubuntu\nVERSION_ID="26.04"\n')
            server = Path(directory, "virgl_render_server")
            stack.enter_context(patch.object(qemu, "OS_RELEASE", release))
            stack.enter_context(patch.object(qemu.os.path, "realpath", side_effect=lambda p: p))
            stack.enter_context(patch.dict(os.environ, {"RENDER_SERVER_EXEC_PATH": str(server)}, clear=True))
            loader = stack.enter_context(patch.object(qemu.ctypes, "CDLL", side_effect=OSError))
            with self.assertRaisesRegex(OSError, "Install libopengl0 or libgl1"):
                qemu._check_distro_runtime(exe, "egl-headless")
            self.assertEqual([call.args[0] for call in loader.call_args_list], ["libOpenGL.so.0", "libGL.so.1"])
            loader.side_effect = [OSError(), object()]
            with self.assertRaisesRegex(OSError, "Install virgl-server"):
                qemu._check_distro_runtime(exe, "egl-headless")
            server.touch()
            server.chmod(0o755)
            with patch.object(qemu.os, "access", return_value=True):
                qemu._check_distro_runtime(exe, "gtk")
            server.unlink()
            release.write_text("ID=arch\n")
            qemu._check_distro_runtime(exe, "gtk")
            qemu._check_distro_runtime("/opt/yttrium/qemu", "egl-headless")

    def test_preflight_runs_paused_qmp_probe_with_selected_binary(self):
        probe_data = [
            {"QMP": {"version": {"qemu": {"major": 11, "minor": 1, "micro": 0}, "package": "distribution"}}},
            {"return": {}, "id": "qmp_capabilities"},
            {"return": {"present": True, "enabled": True}, "id": "query-kvm"},
            {"event": "SHUTDOWN"},
            {"return": {}, "id": "quit"},
        ]
        probe_output = "\n".join(map(json.dumps, probe_data))
        vk_output = ("GPU0:\n  deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU\n  deviceName = Radeon\n"
                     "  vendorID = 0x1002\n  deviceID = 0x744c\n")
        args = parse("preflight", *EGL, "--qemu-binary", "/opt/qemu/qemu-system-x86_64")
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {}, clear=True))
            stack.enter_context(patch.object(qemu.shutil, "which", side_effect=lambda name: name))
            stack.enter_context(patch.object(qemu.os, "access", return_value=True))
            stack.enter_context(patch.object(qemu.os.path, "realpath", side_effect=lambda path: path))
            stack.enter_context(patch.object(Path, "stat", return_value=os.stat_result((stat.S_IFCHR,) + (0,) * 9)))
            stack.enter_context(patch.object(Path, "read_text", autospec=True,
                                            side_effect=lambda p: "0x1002\n" if p.name == "vendor" else "0x744c\n"))
            qmp_result = subprocess.CompletedProcess([], 0, probe_output, "EGL device initialized\n")
            process = stack.enter_context(patch.object(qemu.subprocess, "run", return_value=qmp_result))
            stack.enter_context(patch.object(qemu.host, "command", return_value=(vk_output, None)))
            result = qemu.run(args)
        argv = process.call_args.args[0]
        self.assertEqual(argv[0], "/opt/qemu/qemu-system-x86_64")
        self.assertEqual(values(argv, "-display"), ["egl-headless,rendernode=/dev/dri/renderD129"])
        self.assertEqual(values(argv, "-qmp"), ["stdio"])
        self.assertIn("-S", argv)
        self.assertNotIn("-drive", argv)
        self.assertNotIn("-vnc", argv)
        self.assertEqual(values(argv, "-nic"), ["none"])
        self.assertEqual([json.loads(line)["execute"] for line in process.call_args.kwargs["input"].splitlines()],
                         ["qmp_capabilities", "query-kvm", "quit"])
        self.assertTrue(result["checks"]["kvm_enabled"])
        self.assertEqual(result["qemu_version"], probe_data[0]["QMP"]["version"])
        self.assertEqual(result["render_node_pci_vendor"], "0x1002")
        self.assertEqual(result["host_vulkan_devices"][0]["deviceName"], "Radeon")

    def test_system_preflight_rejects_software_only_vulkan_but_allows_missing_tool(self):
        active = '{"return":{"present":true,"enabled":true},"id":"query-kvm"}\n'
        software = "GPU0:\n  deviceType = PHYSICAL_DEVICE_TYPE_CPU\n  deviceName = llvmpipe\n"
        args = parse("preflight")
        with patch.object(qemu, "_host_requirements", return_value=None):
            with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, active, "")):
                with patch.object(qemu.host, "command", return_value=(software, None)):
                    with self.assertRaisesRegex(OSError, "no hardware GPU"):
                        qemu.run(args)
                with patch.object(qemu.host, "command", return_value=(None, "vulkaninfo is unavailable")):
                    result = qemu.run(args)
                    self.assertEqual(result["host_vulkan_devices"], [])
                    self.assertEqual(result["host_vulkan_error"], "vulkaninfo is unavailable")

    def test_preflight_surfaces_backend_initialization_failure_and_timeout(self):
        args = parse("preflight", "--backend", "flatpak")
        with patch.object(qemu, "_host_requirements", return_value=None):
            with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "GTK init failed")) as process:
                with self.assertRaisesRegex(OSError, "GTK init failed"):
                    qemu.run(args)
                self.assertEqual(process.call_args.args[0][:4], ["flatpak", "run", "--die-with-parent", qemu.FLATPAK_ID])
            with patch.object(qemu.subprocess, "run", side_effect=subprocess.TimeoutExpired("qemu", 20)):
                with self.assertRaisesRegex(OSError, "timed out"):
                    qemu.run(args)
            disabled = '{"return":{"present":true,"enabled":false},"id":"query-kvm"}\n'
            with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, disabled, "")):
                with self.assertRaisesRegex(OSError, "did not confirm KVM"):
                    qemu.run(args)

    def test_rejects_nvidia_headless_and_missing_kvm(self):
        args = parse("preflight", *EGL)
        with patch.object(qemu.shutil, "which", return_value="/usr/bin/qemu-system-x86_64"):
            with patch.object(qemu.os, "access", return_value=False):
                with self.assertRaisesRegex(OSError, "/dev/kvm"):
                    qemu.run(args)
            with patch.object(qemu.os, "access", return_value=True), patch.object(qemu.os.path, "realpath", side_effect=lambda path: path):
                with patch.object(Path, "stat", return_value=os.stat_result((stat.S_IFCHR,) + (0,) * 9)):
                    with patch.object(Path, "read_text", return_value="0x10de"):
                        with self.assertRaisesRegex(ValueError, "Flatpak and GTK on NVIDIA"):
                            qemu.run(args)

    def test_launch_runs_foreground_and_leaves_media_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            disk = Path(directory, "Windows, private fixture.raw")
            disk.write_bytes(b"disposable disk fixture")
            args = parse("launch", "--disk", str(disk), "--disk-format", "raw")
            with patch.object(qemu, "_host_requirements", return_value=None):
                with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as process:
                    result = qemu.run(args)
                process.assert_called_once_with(result["argv"], stdin=subprocess.DEVNULL, stdout=2)
                self.assertEqual(result["returncode"], 0)
                self.assertIn("snapshot=on", values(result["argv"], "-drive")[0])
                self.assertEqual(disk.read_bytes(), b"disposable disk fixture")
                with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                    with self.assertRaisesRegex(OSError, "exited with status 1"):
                        qemu.run(args)
                with patch.object(qemu.subprocess, "run", side_effect=KeyboardInterrupt):
                    with self.assertRaisesRegex(OSError, "interrupted"):
                        qemu.run(args)

    def test_refuses_missing_media_directories_and_reused_files(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(qemu, "_host_requirements", return_value=None):
            with self.assertRaises(FileNotFoundError):
                qemu.run(parse("launch", "--disk", str(Path(directory, "missing")), "--disk-format", "raw"))
            with self.assertRaisesRegex(OSError, "regular file"):
                qemu.run(parse("launch", "--disk", directory, "--disk-format", "raw"))
            image = Path(directory, "test.raw")
            image.touch()
            with self.assertRaisesRegex(ValueError, "must be separate files"):
                qemu.run(parse("launch", "--disk", str(image), "--disk-format", "raw", "--cdrom", str(image)))

    def test_vmvga_preflight_requires_kvm_backdoor_and_passes_env(self):
        probe_output = '\n'.join(map(json.dumps, [
            {"QMP": {"version": {"qemu": {"major": 11, "minor": 1, "micro": 1}, "package": "vmvga"}}},
            {"return": {}, "id": "qmp_capabilities"},
            {"return": {"present": True, "enabled": True}, "id": "query-kvm"},
            {"return": {}, "id": "quit"},
        ]))
        vk_output = ("GPU0:\n  deviceType = PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU\n  deviceName = Radeon 890M\n"
                     "  vendorID = 0x1002\n  deviceID = 0x150e\n")
        args = parse("preflight", "--gpu", "vmvga", "--display", "none",
                     "--qemu-binary", "/opt/vmvga/qemu-system-x86_64")
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            backdoor = Path(directory, "enable_vmware_backdoor")
            backdoor.write_text("N\n")
            stack.enter_context(patch.object(qemu, "KVM_VMWARE_BACKDOOR", backdoor))
            stack.enter_context(patch.object(qemu.shutil, "which", side_effect=lambda name: name))
            stack.enter_context(patch.object(qemu.os, "access", return_value=True))
            distro = stack.enter_context(patch.object(qemu, "_check_distro_runtime"))
            with self.assertRaisesRegex(OSError, "enable_vmware_backdoor"):
                qemu.run(args)
            distro.assert_not_called()

            backdoor.write_text("Y\n")
            qmp_result = subprocess.CompletedProcess([], 0, probe_output, "")
            process = stack.enter_context(patch.object(qemu.subprocess, "run", return_value=qmp_result))
            stack.enter_context(patch.object(qemu.host, "command", return_value=(vk_output, None)))
            result = qemu.run(args)
        self.assertTrue(result["checks"]["kvm_vmware_backdoor"])
        self.assertEqual(result["gpu"], "vmvga")
        self.assertEqual(result["wddm"], "2.0")
        self.assertEqual(process.call_args.kwargs["env"]["VMVGA_HP_QUEUE"], "1")
        self.assertEqual(process.call_args.kwargs["env"]["VMVGA_GBMEM_MB"], "4095")

    def test_vmvga_launch_passes_environment_variables(self):
        with tempfile.TemporaryDirectory() as directory:
            disk = Path(directory, "win11.qcow2")
            disk.write_bytes(b"fixture")
            args = parse("launch", "--gpu", "vmvga", "--display", "none",
                         "--disk", str(disk), "--disk-format", "qcow2")
            with patch.object(qemu, "_host_requirements", return_value=None):
                with patch.object(qemu.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as process:
                    result = qemu.run(args)
            self.assertEqual(result["returncode"], 0)
            self.assertEqual(process.call_args.kwargs["env"]["VMVGA_CAP2_EXTRA"], "0x10000")
            self.assertEqual(process.call_args.kwargs["env"]["VMVGA_GUESTINFO"], "svga.wddm.enableHPQueue=TRUE")


if __name__ == "__main__":
    unittest.main()
