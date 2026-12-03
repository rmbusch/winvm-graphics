"""Run Windows guests with shared host GPU acceleration on Linux QEMU/KVM."""

import ctypes
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess

from . import host


FLATPAK_ID = "org.qemu.yttrium"
QEMU_BINARY = "qemu-system-x86_64"
KVM_DEVICE = Path("/dev/kvm")
KVM_VMWARE_BACKDOOR = Path("/sys/module/kvm/parameters/enable_vmware_backdoor")
SYS_DRM = Path("/sys/class/drm")
OS_RELEASE = Path("/etc/os-release")
DEFAULT_VMVGA_VGPU = 11
DEFAULT_VMVGA_WDDM = "2.0"
DEFAULT_VMVGA_GBMEM_MB = 4095


def add_parser(subparsers):
    parser = subparsers.add_parser("qemu", help="use a shared host GPU with Linux QEMU/KVM")
    commands = parser.add_subparsers(dest="qemu_command", required=True)
    for name, help_text in (
        ("preflight", "check KVM, QEMU and the selected display without a guest disk"),
        ("plan", "print launch arguments without starting QEMU"),
        ("launch", "run a Windows VM in the foreground"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("--gpu", choices=("venus", "vmvga"), default="venus",
                         help="virtual GPU backend: VirtIO Venus/Yttrium (default) or patched SVGA3D vmvga")
        cmd.add_argument("--backend", choices=("system", "flatpak"), default="system")
        cmd.add_argument("--qemu-binary", metavar="PATH", help="system QEMU executable (default: PATH lookup)")
        cmd.add_argument("--display", choices=("gtk", "egl-headless", "none"), default="gtk")
        cmd.add_argument("--render-node", metavar="PATH", help="DRM render node required for egl-headless")
        cmd.add_argument("--honor-guest-pat", action="store_true", help="enable KVM honor-guest-pat on supported hosts")
        cmd.add_argument("--hostmem-gib", type=int, default=4, help="Venus GPU aperture in GiB, a power of two (default: 4)")
        cmd.add_argument("--vgpu", type=int, choices=(10, 11), default=None,
                         help="SVGA3D vGPU version for --gpu vmvga (default: 11)")
        cmd.add_argument("--wddm", choices=("2.0", "1.3"), default=None,
                         help="WDDM capability profile for --gpu vmvga (default: 2.0)")
        cmd.add_argument("--gbmem-mb", type=int, default=None,
                         help="guest-backed VRAM in MiB for --gpu vmvga, 128..4095 (default: 4095)")
        if name != "preflight":
            cmd.add_argument("--disk", required=True, metavar="PATH", help="existing Windows boot disk")
            cmd.add_argument("--disk-format", choices=("qcow2", "raw"), required=True)
            cmd.add_argument("--disk-bus", choices=("sata", "virtio", "virtio-scsi"), default="sata")
            cmd.add_argument("--uefi-code", metavar="PATH", help="read-only OVMF code image")
            cmd.add_argument("--uefi-vars", metavar="PATH", help="matching per-VM OVMF variables image")
            cmd.add_argument("--cdrom", metavar="PATH", help="attach a read-only ISO")
            cmd.add_argument("--persist", action="store_true", help="write changes to the supplied disk and UEFI vars")
            cmd.add_argument("--memory-gib", type=int, default=8, help="guest RAM in GiB (default: 8)")
            cmd.add_argument("--cpus", type=int, default=4, help="guest vCPU count (default: 4)")
            cmd.add_argument("--network", action="store_true", help="enable outbound user-mode NAT")
            cmd.add_argument("--ssh-port", type=int, help="forward a loopback TCP port to guest TCP 22")
            cmd.add_argument("--rdp-port", type=int, help="forward a loopback TCP port to Windows Remote Desktop")
            cmd.add_argument("--vnc-display", type=int, help="enable a loopback VNC display number in headless/EGL mode")
    return parser


def _vmvga_settings(args):
    vgpu = DEFAULT_VMVGA_VGPU if args.vgpu is None else args.vgpu
    wddm = DEFAULT_VMVGA_WDDM if args.wddm is None else args.wddm
    gbmem_mb = DEFAULT_VMVGA_GBMEM_MB if args.gbmem_mb is None else args.gbmem_mb
    env = {
        "VMVGA_CAP2_EXTRA": "0x10000",
        "VMVGA_GBMEM_MB": str(gbmem_mb),
    }
    if wddm == "2.0":
        env["VMVGA_HP_QUEUE"] = "1"
        env["VMVGA_GUESTINFO"] = "svga.wddm.enableHPQueue=TRUE"
    return vgpu, wddm, gbmem_mb, env


def _validate(args):
    if args.gpu == "vmvga":
        if args.backend == "flatpak":
            raise ValueError("--gpu vmvga requires --backend system")
        if args.gbmem_mb is not None and not 128 <= args.gbmem_mb <= 4095:
            raise ValueError("--gbmem-mb must be in 128..4095")
    else:
        if args.display == "none":
            raise ValueError("--display none is only supported with --gpu vmvga")
        if args.vgpu is not None or args.wddm is not None or args.gbmem_mb is not None:
            raise ValueError("--vgpu, --wddm and --gbmem-mb apply only to --gpu vmvga")
    if args.backend == "flatpak" and args.qemu_binary is not None:
        raise ValueError("--qemu-binary requires --backend system")
    if (args.render_node is not None) != (args.display == "egl-headless"):
        raise ValueError("--render-node is required for egl-headless and only applies to that display")
    if args.hostmem_gib < 1 or args.hostmem_gib & (args.hostmem_gib - 1):
        raise ValueError("--hostmem-gib must be a positive power of two")
    if args.qemu_command == "preflight":
        return
    if (args.uefi_code is None) != (args.uefi_vars is None):
        raise ValueError("supply --uefi-code and --uefi-vars together")
    if args.memory_gib < 1 or args.cpus < 1:
        raise ValueError("--memory-gib and --cpus must be positive")
    ports = []
    for option, port in (("--ssh-port", args.ssh_port), ("--rdp-port", args.rdp_port)):
        if port is not None:
            if not args.network or not 1 <= port <= 65535:
                raise ValueError(f"{option} requires --network and a TCP port in 1..65535")
            ports.append(port)
    if args.vnc_display is not None:
        valid_displays = ("egl-headless", "none") if args.gpu == "vmvga" else ("egl-headless",)
        if args.display not in valid_displays or not 0 <= args.vnc_display <= 99:
            if args.gpu == "vmvga":
                raise ValueError("--vnc-display requires display none or egl-headless and a display number in 0..99")
            raise ValueError("--vnc-display requires egl-headless and a display number in 0..99")
        ports.append(5900 + args.vnc_display)
    if len(set(ports)) != len(ports):
        raise ValueError("SSH, RDP and VNC listeners must use different TCP ports")


def _absolute(path):
    if not path.strip() or any(c in path for c in "\0\n\r"):
        raise ValueError("expected a nonempty local path")
    # Keep absolute Linux paths intact when preparing a plan off-host.
    expanded = os.path.expanduser(path)
    if expanded.startswith("~"):
        raise ValueError(f"Cannot expand home directory in path: {path}")
    return expanded if expanded.startswith("/") else str(Path(expanded).absolute())


def _escape(value):
    return value.replace(",", ",,")


def _command_prefix(args):
    if args.backend == "flatpak":
        return ["flatpak", "run", "--die-with-parent", FLATPAK_ID]
    binary = args.qemu_binary
    if binary is None:
        return [QEMU_BINARY]
    return [_absolute(binary)]


def _machine_args(args, render_node, memory, cpus):
    accelerator = "kvm,honor-guest-pat=on" if args.honor_guest_pat else "kvm"
    if args.gpu == "vmvga":
        vgpu, _, _, _ = _vmvga_settings(args)
        if args.display == "none":
            display = "none"
        elif render_node is not None:
            display = f"egl-headless,rendernode={_escape(render_node)}"
        else:
            display = "gtk"
        return [
            "-no-user-config", "-nodefaults", "-accel", accelerator,
            "-machine", "q35,vmport=on", "-cpu", "host",
            "-m", memory, "-smp", f"{cpus},sockets=1,cores={cpus},threads=1",
            "-vga", "none", "-device", f"vmvga,vgpu={vgpu}",
            "-display", display, "-monitor", "none", "-serial", "none", "-parallel", "none",
        ]
    display = "gtk,gl=on"
    if render_node is not None:
        display = f"egl-headless,rendernode={_escape(render_node)}"
    return [
        "-no-user-config", "-nodefaults", "-accel", accelerator,
        "-machine", "q35,memory-backend=pc.ram", "-cpu", "host",
        "-m", memory, "-smp", f"{cpus},sockets=1,cores={cpus},threads=1",
        "-object", f"memory-backend-memfd,id=pc.ram,size={memory},share=on",
        "-vga", "none", "-device", f"virtio-vga-gl,id=yttrium,blob=on,venus=on,hostmem={args.hostmem_gib}G",
        "-display", display, "-monitor", "none", "-serial", "none", "-parallel", "none",
    ]


def _media_paths(args, check_files):
    media = {}
    identities = set()
    for key in ("disk", "uefi_code", "uefi_vars", "cdrom"):
        value = getattr(args, key)
        if value is None:
            continue
        path = _absolute(value)
        if args.backend == "flatpak" and path.startswith("/usr/"):
            raise ValueError("Copy host files under /usr to an accessible VM directory before using Flatpak.")
        if check_files:
            item = Path(path)
            info = item.stat()
            access = os.R_OK
            if args.persist and key in ("disk", "uefi_vars"):
                access |= os.W_OK
            if not stat.S_ISREG(info.st_mode) or not os.access(item, access):
                raise OSError(f"Required access to a regular file for --{key.replace('_', '-')}: {path}")
            identity = (info.st_dev, info.st_ino)
            if identity in identities:
                raise ValueError("the disk, UEFI code, UEFI vars and ISO must be separate files")
            identities.add(identity)
        media[key] = _escape(path)
    return media


def _launch_args(args, prefix, render_node, media):
    argv = prefix + _machine_args(args, render_node, f"{args.memory_gib}G", args.cpus)
    snapshot = "" if args.persist else ",snapshot=on"
    if "uefi_code" in media:
        argv += ["-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={media['uefi_code']}",
                 "-drive", f"if=pflash,unit=1,format=raw,file={media['uefi_vars']}{snapshot}"]
    argv += ["-drive", f"if=none,id=bootdisk,format={args.disk_format},file={media['disk']}{snapshot}"]
    if args.disk_bus == "sata":
        disk = "ide-hd,bus=ide.0"
    elif args.disk_bus == "virtio":
        disk = "virtio-blk-pci"
    else:
        argv += ["-device", "virtio-scsi-pci,id=scsi0"]
        disk = "scsi-hd,bus=scsi0.0"
    argv += ["-device", f"{disk},drive=bootdisk,bootindex=1"]
    if "cdrom" in media:
        argv += ["-drive", f"if=none,id=cdrom,media=cdrom,format=raw,readonly=on,file={media['cdrom']}",
                 "-device", "ide-cd,bus=ide.1,drive=cdrom"]
    argv += ["-device", "qemu-xhci,id=xhci", "-device", "usb-tablet,bus=xhci.0", "-rtc", "base=localtime"]
    if args.network:
        network = "user,id=net0"
        if args.ssh_port is not None:
            network += f",hostfwd=tcp:127.0.0.1:{args.ssh_port}-:22"
        if args.rdp_port is not None:
            network += f",hostfwd=tcp:127.0.0.1:{args.rdp_port}-:3389"
        argv += ["-netdev", network, "-device", "e1000e,netdev=net0"]
    else:
        argv += ["-nic", "none"]
    if args.vnc_display is not None:
        argv += ["-vnc", f"127.0.0.1:{args.vnc_display}"]
    return argv


def _check_distro_runtime(executable, display):
    # A custom binary or Flatpak can resolve libraries and helpers in its own prefix.
    if os.path.realpath(executable) != "/usr/bin/qemu-system-x86_64":
        return
    if display == "egl-headless":
        for library in ("libOpenGL.so.0", "libGL.so.1"):
            try:
                ctypes.CDLL(library)
                break
            except OSError:
                continue
        else:
            raise OSError("EGL headless needs libOpenGL.so.0 or libGL.so.1. "
                          "Install libopengl0 or libgl1 on Ubuntu.")

    # Ubuntu 26.04 splits this helper out of libvirglrenderer1. Other builds
    # can compile in a different location or supply their own renderer.
    try:
        lines = OS_RELEASE.read_text().splitlines()
    except OSError:
        return
    release = dict(line.split("=", 1) for line in lines if "=" in line)
    if (release.get("ID", "").strip('"') != "ubuntu" or
            release.get("VERSION_ID", "").strip('"') != "26.04" or os.getenv("LD_LIBRARY_PATH")):
        return
    server = Path(os.getenv("RENDER_SERVER_EXEC_PATH", "/usr/libexec/virgl_render_server"))
    if not server.is_file() or not os.access(server, os.X_OK):
        raise OSError(f"Venus render server missing or not executable: {server}. "
                      "Install virgl-server for Ubuntu 26.04, or check RENDER_SERVER_EXEC_PATH.")


def _host_requirements(args, render_node, prefix):
    if platform.system() != "Linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        raise OSError("QEMU preflight and launch require an x86-64 Linux KVM host")
    executable = shutil.which(prefix[0])
    if executable is None:
        raise OSError(f"Executable not found or not runnable: {prefix[0]}")
    prefix[0] = executable
    if not os.access(KVM_DEVICE, os.R_OK | os.W_OK):
        raise OSError("No read/write access to /dev/kvm. Check CPU virtualization, KVM modules and user permissions.")
    if args.display == "none":
        return None
    if render_node is None:
        if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            if args.gpu == "vmvga":
                raise OSError("GTK requires a desktop session. For headless RDP/VNC use --display none.")
            raise OSError("GTK requires a desktop session. For a headless AMD host use egl-headless and --render-node.")
        return None

    node = Path(os.path.realpath(render_node))
    mode = node.stat().st_mode
    if (not re.fullmatch(r"renderD\d+", node.name) or node.parent != Path("/dev/dri")
            or not stat.S_ISCHR(mode) or not os.access(node, os.R_OK | os.W_OK)):
        raise OSError(f"Expected a readable and writable DRM render node under /dev/dri: {render_node}")
    try:
        vendor = (SYS_DRM / node.name / "device" / "vendor").read_text().strip().lower()
    except FileNotFoundError as error:
        raise ValueError(f"Could not identify a PCI GPU for the selected render node {node}.") from error
    if args.gpu == "venus" and vendor == "0x10de":
        raise ValueError("Yttrium 2026-11-02 requires the Flatpak and GTK on NVIDIA; use an AMD or Intel render node in EGL mode.")
    return vendor


def _kvm_vmware_backdoor_enabled():
    try:
        value = KVM_VMWARE_BACKDOOR.read_text().strip().upper()
    except OSError:
        return None
    return value in ("Y", "1", "TRUE")


def _preflight(args, prefix, render_node, vendor):
    commands = ("qmp_capabilities", "query-kvm", "quit")
    script = "".join(json.dumps({"execute": command, "id": command}) + "\n" for command in commands)
    argv = prefix + _machine_args(args, render_node, "256M", 1) + ["-nic", "none", "-S", "-qmp", "stdio"]
    run_kwargs = {"input": script, "capture_output": True, "text": True, "errors": "replace", "timeout": 20}
    if args.gpu == "vmvga":
        backdoor = _kvm_vmware_backdoor_enabled()
        if backdoor is not True:
            raise OSError(
                "KVM VMware backdoor is disabled (/sys/module/kvm/parameters/enable_vmware_backdoor). "
                "Add 'options kvm enable_vmware_backdoor=1' to /etc/modprobe.d/kvm-vmware-backdoor.conf "
                "and reload kvm/kvm_amd (or kvm_intel) or reboot."
            )
        vgpu, wddm, _, vmvga_env = _vmvga_settings(args)
        run_kwargs["env"] = {**os.environ, **vmvga_env}
    try:
        probe = subprocess.run(argv, **run_kwargs)
    except subprocess.TimeoutExpired as error:
        raise OSError("QEMU preflight timed out while initializing the paused display/KVM probe") from error
    if probe.returncode:
        detail = probe.stderr.strip() or probe.stdout.strip() or f"exit status {probe.returncode}"
        raise OSError(f"QEMU preflight failed with {args.display}: {detail[-3000:]}")
    responses = [json.loads(line) for line in probe.stdout.splitlines() if line.lstrip().startswith("{")]
    kvm = next((item.get("return", {}) for item in responses if item.get("id") == "query-kvm"), {})
    if not (kvm.get("present") is True and kvm.get("enabled") is True):
        detail = probe.stderr.strip() or "the selected QEMU did not confirm KVM is enabled"
        raise OSError(f"QEMU preflight failed: {detail[-3000:]}")
    greeting = next((item["QMP"]["version"] for item in responses if "QMP" in item), None)
    summary, vulkan_error = host.command(["vulkaninfo", "--summary"])
    devices = host.vulkan_devices(summary or "")
    hardware = [device for device in devices if device.get("deviceType", "").endswith(("INTEGRATED_GPU", "DISCRETE_GPU"))]
    if args.backend == "system" and summary is not None and not hardware:
        raise OSError("Vulkan reported no hardware GPU for the system backend. Check the host Vulkan driver and GPU access.")
    if args.backend == "system" and render_node and hardware:
        pci_id = (SYS_DRM / Path(render_node).name / "device" / "device").read_text().strip().lower()
        if not any(int(device.get("vendorID", "0"), 16) == int(vendor, 16) and
                   int(device.get("deviceID", "0"), 16) == int(pci_id, 16) for device in hardware):
            raise OSError("The selected DRM device's PCI IDs do not match a hardware Vulkan device.")
    result = {
        "mode": "preflight", "backend": args.backend, "display": args.display,
        "executable": prefix, "render_node": render_node, "render_node_pci_vendor": vendor,
        "checks": {"qemu_startup": True, "kvm_enabled": True,
                   "host_vulkan_hardware_enumerated": bool(hardware) if summary is not None else None},
        "qemu_version": greeting,
        "udmabuf_access": os.access("/dev/udmabuf", os.R_OK | os.W_OK),
        "host_vulkan_devices": devices, "host_vulkan_error": vulkan_error,
        "qemu_diagnostics": probe.stderr.strip(),
    }
    if args.gpu == "vmvga":
        result["gpu"] = "vmvga"
        result["vgpu"] = vgpu
        result["wddm"] = wddm
        result["env"] = vmvga_env
        result["checks"]["kvm_vmware_backdoor"] = True
    return result


def run(args):
    """Return a JSON-ready result, or raise ValueError or OSError."""
    _validate(args)
    prefix = _command_prefix(args)
    render_node = _absolute(args.render_node) if args.render_node is not None else None
    if args.qemu_command == "plan":
        media = _media_paths(args, check_files=False)
    else:
        if render_node is not None:
            render_node = os.path.realpath(render_node)
        vendor = _host_requirements(args, render_node, prefix)
        if args.backend == "system" and args.gpu == "venus":
            _check_distro_runtime(prefix[0], args.display)
        if args.qemu_command == "preflight":
            return _preflight(args, prefix, render_node, vendor)
        media = _media_paths(args, check_files=True)

    argv = _launch_args(args, prefix, render_node, media)
    result = {"mode": args.qemu_command, "backend": args.backend, "display": args.display,
              "persistent": args.persist, "argv": argv}
    launch_kwargs = {"stdin": subprocess.DEVNULL, "stdout": 2}
    if args.gpu == "vmvga":
        vgpu, wddm, _, vmvga_env = _vmvga_settings(args)
        result["gpu"] = "vmvga"
        result["vgpu"] = vgpu
        result["wddm"] = wddm
        result["env"] = vmvga_env
        launch_kwargs["env"] = {**os.environ, **vmvga_env}
    if args.qemu_command == "launch":
        try:
            launched = subprocess.run(argv, **launch_kwargs)
        except KeyboardInterrupt as error:
            raise OSError("QEMU launch interrupted") from error
        if launched.returncode:
            raise OSError(f"QEMU exited with status {launched.returncode}. See QEMU diagnostics above.")
        result["returncode"] = launched.returncode
    return result
