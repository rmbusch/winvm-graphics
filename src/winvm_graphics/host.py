"""Read the host's Vulkan inventory and Workstation's renderer decisions."""

import os
from pathlib import Path
import platform
import re
import shutil
import subprocess


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, errors="replace",
                                timeout=20, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)
    if result.returncode:
        return None, (result.stderr or result.stdout).strip()[-1000:]
    return result.stdout.strip(), None


def vulkan_devices(summary):
    devices = []
    for part in re.split(r"(?m)^GPU\d+:\s*$", summary)[1:]:
        props = dict(re.findall(r"(?m)^\s*(deviceName|deviceType|vendorID|deviceID|driverName|apiVersion)\s*=\s*([^\n]+)", part))
        if props.get("deviceName"):
            devices.append({k: v.strip() for k, v in props.items()})
    return devices


def doctor():
    output, error = command(["vulkaninfo", "--summary"])
    devices = vulkan_devices(output or "")
    gpu_types = {prefix + kind for prefix in ("", "PHYSICAL_DEVICE_TYPE_", "VK_PHYSICAL_DEVICE_TYPE_")
                 for kind in ("INTEGRATED_GPU", "DISCRETE_GPU")}
    version, version_error = command(["vmware", "-v"])
    nodes = {p.name: os.access(p, os.R_OK | os.W_OK)
             for p in sorted(Path("/dev/dri").glob("renderD*"))}
    checks = {
        "linux_x86_64": platform.system() == "Linux" and platform.machine() in ("x86_64", "amd64"),
        "graphical_session": bool(os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")),
        "workstation": version is not None,
        "vmmon_access": os.access("/dev/vmmon", os.R_OK | os.W_OK),
        "hardware_vulkan_device": any(d.get("deviceType") in gpu_types for d in devices),
    }
    hints = {
        "linux_x86_64": "Use an x86-64 Linux Workstation host.",
        "graphical_session": "Run in a terminal in the local graphical desktop session.",
        "workstation": "Install VMware Workstation Pro and ensure vmware is on PATH.",
        "vmmon_access": "Check the Workstation vmmon module for the running kernel and user access to /dev/vmmon.",
        "hardware_vulkan_device": "Install the GPU vendor's 64-bit Vulkan driver and vulkan-tools. Check vulkaninfo --summary in the desktop session.",
    }
    return {"host": platform.system(), "machine": platform.machine(), "checks": checks,
            "workstation_version": version, "workstation_error": version_error, "vmrun": shutil.which("vmrun"),
            "render_node_access": nodes, "vulkan_devices": devices, "vulkan_error": error,
            "next_steps": [hints[k] for k, ok in checks.items() if not ok]}


def rejected_radv(log):
    """Require one device block with RADV, rejected, and presentation-capable."""
    if "No supported Vulkan device/driver found" not in log or "mks.vk.allowUnsupportedDevices" not in log:
        return False
    for block in re.split(r"Vulkan Renderer: Vulkan Device \d+:", log)[1:]:
        block = re.split(r"Vulkan Renderer: (?:Available Vulkan devices|No supported Vulkan device)", block)[0]
        if all(re.search(pattern, block, re.I) for pattern in (
            r"Driver Name\s*=\s*'radv'", r"Device supported\s*=\s*no\b", r"Presentation support\s*=\s*true\b",
        )):
            return True
    return False


def renderer(log):
    # A capabilities probe or merely enumerated device does not establish use.
    log = log.rsplit("VMX_PowerOn: VMX build", 1)[-1]
    caps = re.findall(r"SVGAFeature renderer \(after\s+clamping\) svga\.supports3D bool ([01])", log)
    selected = re.findall(r"Found Full Renderer:\s*([^\r\n]+)", log)
    backend = selected[-1].strip() if selected else None
    advertised = bool(int(caps[-1])) if caps else None
    power = re.findall(r"VMX_PowerOn: ModuleTable_PowerOn = ([01])\b", log)
    if (power and power[-1] == "0") or re.search(r"Module '[^']+' power on failed\.", log):
        status = "power-on-failed"
    elif backend and re.search("software|swbrenderer|llvmpipe|lavapipe", backend, re.I):
        status = "software"
    elif advertised is False or (backend and "basic" in backend.lower()):
        status = "disabled"
    elif advertised:
        status = "3d-advertised"
    else:
        status = "unknown"
    return {"status": status, "guest_3d_capability": advertised, "renderer": backend}
