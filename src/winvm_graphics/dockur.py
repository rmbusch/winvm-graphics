"""Preview, apply and restore shared-GPU settings in a Dockur Windows Compose file."""

import json
import os
from pathlib import Path
import platform
import re
import shutil
import tempfile

from . import host, qemu


DEFAULT_SERVICE = "windows"
DEFAULT_VMVGA_IMAGE = "dockurr-windows-vmvga:local"
DEFAULT_VENUS_IMAGE = "dockurr/windows:6.06"
DEFAULT_STOCK_IMAGE = "dockurr/windows:latest"

MANAGED_ENV_KEYS = (
    "VGA",
    "GPU",
    "VGPU",
    "VMPORT",
    "DEBUG_GPU",
    "RENDERNODE",
    "RAM_BACKEND",
    "VRAM_SIZE",
    "VMVGA_CAP2_EXTRA",
    "VMVGA_GUESTINFO",
    "VMVGA_DEVCAP_OVERRIDE",
    "VMVGA_HP_QUEUE",
    "VMVGA_GBMEM_MB",
)

MANAGED_DEVICES = ("/dev/dri", "/dev/udmabuf")


class ComposeError(ValueError):
    """Raised when a Docker Compose file cannot be edited safely."""


def add_parser(subparsers):
    parser = subparsers.add_parser("dockur", help="configure shared GPU acceleration for dockurr/windows Compose setups")
    commands = parser.add_subparsers(dest="dockur_command", required=True)

    status = commands.add_parser("status", help="check host prerequisites and inspect an optional docker-compose.yml")
    status.add_argument("compose", type=Path, nargs="?", help="optional path to docker-compose.yml")
    status.add_argument("--service", default=DEFAULT_SERVICE, help="Compose service name (default: windows)")

    cfg = commands.add_parser("configure", help="preview or apply shared-GPU settings to a docker-compose.yml")
    cfg.add_argument("compose", type=Path, help="path to docker-compose.yml")
    cfg.add_argument("--service", default=DEFAULT_SERVICE, help="Compose service name (default: windows)")
    cfg.add_argument("--gpu", choices=("vmvga", "venus"), default="vmvga",
                     help="virtual GPU stack: patched vmvga (default) or VirtIO Venus")
    cfg.add_argument("--image", help="container image tag (defaults to dockurr-windows-vmvga:local or dockurr/windows:6.06)")
    cfg.add_argument("--vgpu", type=int, choices=(10, 11), default=None,
                     help="SVGA3D vGPU version for --gpu vmvga (default: 11)")
    cfg.add_argument("--wddm", choices=("2.0", "1.3"), default=None,
                     help="WDDM capability profile for --gpu vmvga (default: 2.0)")
    cfg.add_argument("--gbmem-mb", type=int, default=None,
                     help="guest-backed VRAM in MiB for --gpu vmvga, 128..4095 (default: 4095)")
    cfg.add_argument("--render-node", metavar="PATH", help="optional explicit DRM render node (e.g. /dev/dri/renderD128)")
    cfg.add_argument("--debug-gpu", action="store_true", help="set DEBUG_GPU=Y in the container environment")
    cfg.add_argument("--apply", action="store_true", help="write the previewed changes atomically")

    restore = commands.add_parser("restore", help="preview or apply rollback of managed GPU settings")
    restore.add_argument("compose", type=Path, help="path to docker-compose.yml")
    restore.add_argument("--service", default=DEFAULT_SERVICE, help="Compose service name (default: windows)")
    restore.add_argument("--stock-image", default=DEFAULT_STOCK_IMAGE,
                         help=f"fallback image when no journal exists (default: {DEFAULT_STOCK_IMAGE})")
    restore.add_argument("--apply", action="store_true", help="write the previewed rollback atomically")
    return parser


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _is_content(line):
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _find_block(lines, start_idx, end_idx, key, expected_indent=None):
    pattern = re.compile(rf"^( *){re.escape(key)}:\s*(?:#.*)?$")
    for idx in range(start_idx, end_idx):
        match = pattern.match(lines[idx].rstrip("\r\n"))
        if not match:
            continue
        indent = len(match.group(1))
        if expected_indent is not None and indent != expected_indent:
            continue
        block_end = idx + 1
        while block_end < end_idx:
            if _is_content(lines[block_end]) and _indent(lines[block_end]) <= indent:
                break
            block_end += 1
        return idx, block_end, indent
    return None, None, None


def _find_service(lines, service):
    svc_root_s, svc_root_e, svc_root_indent = _find_block(lines, 0, len(lines), "services", expected_indent=0)
    if svc_root_s is None:
        raise ComposeError("Could not find top-level 'services:' block in Compose file.")
    # Discover indentation of direct children of services:
    child_indent = None
    for idx in range(svc_root_s + 1, svc_root_e):
        if _is_content(lines[idx]):
            child_indent = _indent(lines[idx])
            break
    if child_indent is None or child_indent <= svc_root_indent:
        raise ComposeError("Compose 'services:' block contains no services.")
    svc_s, svc_e, svc_indent = _find_block(lines, svc_root_s + 1, svc_root_e, service, expected_indent=child_indent)
    if svc_s is None:
        raise ComposeError(f"Could not find service '{service}' under 'services:'.")
    prop_indent = None
    for idx in range(svc_s + 1, svc_e):
        if _is_content(lines[idx]):
            prop_indent = _indent(lines[idx])
            break
    if prop_indent is None or prop_indent <= svc_indent:
        raise ComposeError(f"Service '{service}' has no properties.")
    return svc_s, svc_e, prop_indent


def _unquote(value):
    val = value.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        return val[1:-1]
    return val


def _parse_env_line(line):
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None, None, None
    if stripped.startswith("- "):
        body = _unquote(stripped[2:].strip())
        if "=" in body:
            key, val = body.split("=", 1)
            return "list", key.strip(), val
        return "list", body, ""
    if ":" in stripped:
        key, raw_val = stripped.split(":", 1)
        val = raw_val.strip()
        # Strip trailing unquoted inline comment.
        if val and val[0] not in ('"', "'") and " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        return "map", key.strip(), _unquote(val)
    return None, None, None


def _parse_device_line(line):
    stripped = line.strip()
    if not stripped.startswith("- "):
        return None
    raw = _unquote(stripped[2:].strip())
    return raw


def _is_managed_device(dev_spec):
    host_path = dev_spec.split(":", 1)[0]
    return host_path in MANAGED_DEVICES or host_path.startswith("/dev/dri/")


def _format_env_line(indent_str, style, key, value, newline):
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    if style == "list":
        return f'{indent_str}- {key}={value}{newline}'
    return f'{indent_str}{key}: "{escaped}"{newline}'


def _detect_newline(text):
    return "\r\n" if "\r\n" in text else "\n"


def _journal_path(compose_path):
    return compose_path.with_name(compose_path.name + ".winvm-graphics.json")


def _extract_state(lines, service):
    svc_s, svc_e, prop_indent = _find_service(lines, service)
    prefix = " " * prop_indent
    image_idx = None
    image_val = None
    image_pat = re.compile(rf"^{re.escape(prefix)}image:\s*(.+?)\s*$")
    for idx in range(svc_s + 1, svc_e):
        m = image_pat.match(lines[idx].rstrip("\r\n"))
        if m:
            image_idx = idx
            raw = m.group(1)
            if raw and raw[0] not in ('"', "'") and " #" in raw:
                raw = raw.split(" #", 1)[0].rstrip()
            image_val = _unquote(raw)
            break

    env_s, env_e, _ = _find_block(lines, svc_s + 1, svc_e, "environment", expected_indent=prop_indent)
    env_style = "map"
    env_indent = prop_indent + 2
    env_managed = {}
    if env_s is not None:
        for idx in range(env_s + 1, env_e):
            if _is_content(lines[idx]):
                env_indent = _indent(lines[idx])
                style, key, val = _parse_env_line(lines[idx])
                if style is not None:
                    env_style = style
                if key in MANAGED_ENV_KEYS:
                    env_managed[key] = val

    dev_s, dev_e, _ = _find_block(lines, svc_s + 1, svc_e, "devices", expected_indent=prop_indent)
    dev_indent = prop_indent + 2
    dev_managed = []
    if dev_s is not None:
        for idx in range(dev_s + 1, dev_e):
            if _is_content(lines[idx]):
                dev_indent = _indent(lines[idx])
                spec = _parse_device_line(lines[idx])
                if spec is not None and _is_managed_device(spec):
                    dev_managed.append(spec)

    return {
        "svc_s": svc_s, "svc_e": svc_e, "prop_indent": prop_indent,
        "image_idx": image_idx, "image": image_val,
        "env_s": env_s, "env_e": env_e, "env_style": env_style, "env_indent": env_indent, "env_managed": env_managed,
        "dev_s": dev_s, "dev_e": dev_e, "dev_indent": dev_indent, "dev_managed": dev_managed,
    }


def _desired_for_configure(args):
    if args.gpu == "vmvga":
        if args.gbmem_mb is not None and not 128 <= args.gbmem_mb <= 4095:
            raise ComposeError("--gbmem-mb must be in 128..4095")
        vgpu = qemu.DEFAULT_VMVGA_VGPU if args.vgpu is None else args.vgpu
        wddm = qemu.DEFAULT_VMVGA_WDDM if args.wddm is None else args.wddm
        gbmem_mb = qemu.DEFAULT_VMVGA_GBMEM_MB if args.gbmem_mb is None else args.gbmem_mb
        image = args.image or DEFAULT_VMVGA_IMAGE
        env = {
            "VGA": "vmvga",
            "GPU": "Y",
            "VGPU": str(vgpu),
            "VMPORT": "Y",
            "VMVGA_CAP2_EXTRA": "0x10000",
        }
        if wddm == "2.0":
            env["VMVGA_HP_QUEUE"] = "1"
            env["VMVGA_GUESTINFO"] = "svga.wddm.enableHPQueue=TRUE"
        env["VMVGA_GBMEM_MB"] = str(gbmem_mb)
    else:
        if args.vgpu is not None or args.wddm is not None or args.gbmem_mb is not None:
            raise ComposeError("--vgpu, --wddm and --gbmem-mb apply only to --gpu vmvga")
        image = args.image or DEFAULT_VENUS_IMAGE
        env = {
            "GPU": "Y",
            "RAM_BACKEND": "memfd",
        }

    if args.render_node is not None:
        if not re.fullmatch(r"/dev/dri/renderD\d+", args.render_node):
            raise ComposeError("--render-node must look like /dev/dri/renderD128")
        env["RENDERNODE"] = args.render_node
    if args.debug_gpu:
        env["DEBUG_GPU"] = "Y"
    devices = ["/dev/dri"]
    return image, env, devices


def _rewrite_compose(text, service, target_image, target_env, target_devices):
    newline = _detect_newline(text)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += newline

    # Record any pre-existing PROTECT line so we can enforce it is untouched.
    orig_protect = [line.strip() for line in lines if re.match(r"^\s*(?:-\s*)?PROTECT[:=]", line)]

    state = _extract_state(lines, service)
    prop_prefix = " " * state["prop_indent"]

    # 1. Update image line (or insert at top of service block if absent).
    if target_image is not None:
        new_image_line = f"{prop_prefix}image: {target_image}{newline}"
        if state["image_idx"] is not None:
            lines[state["image_idx"]] = new_image_line
        else:
            lines.insert(state["svc_s"] + 1, new_image_line)
        state = _extract_state(lines, service)

    # 2. Update environment section (preserve all unmanaged entries and comments).
    env_indent_str = " " * state["env_indent"]
    if state["env_s"] is not None:
        body = []
        trailing_blanks = []
        for line in lines[state["env_s"] + 1 : state["env_e"]]:
            if not line.strip():
                trailing_blanks.append(line)
                continue
            if trailing_blanks:
                body.extend(trailing_blanks)
                trailing_blanks = []
            _, key, _ = _parse_env_line(line)
            if key in MANAGED_ENV_KEYS:
                continue
            body.append(line)
        for key, value in target_env.items():
            body.append(_format_env_line(env_indent_str, state["env_style"], key, value, newline))
        body.extend(trailing_blanks)
        lines = lines[: state["env_s"] + 1] + body + lines[state["env_e"] :]
    elif target_env:
        insert_at = state["svc_e"]
        block = [f"{prop_prefix}environment:{newline}"]
        for key, value in target_env.items():
            block.append(_format_env_line(" " * (state["prop_indent"] + 2), "map", key, value, newline))
        lines = lines[:insert_at] + block + lines[insert_at:]

    state = _extract_state(lines, service)

    # 3. Update devices section (preserve all unmanaged device mappings).
    dev_indent_str = " " * state["dev_indent"]
    if state["dev_s"] is not None:
        body = []
        trailing_blanks = []
        for line in lines[state["dev_s"] + 1 : state["dev_e"]]:
            if not line.strip():
                trailing_blanks.append(line)
                continue
            if trailing_blanks:
                body.extend(trailing_blanks)
                trailing_blanks = []
            spec = _parse_device_line(line)
            if spec is not None and _is_managed_device(spec):
                continue
            body.append(line)
        for dev in target_devices:
            body.append(f"{dev_indent_str}- {dev}{newline}")
        body.extend(trailing_blanks)
        lines = lines[: state["dev_s"] + 1] + body + lines[state["dev_e"] :]
    elif target_devices:
        insert_at = state["svc_e"]
        block = [f"{prop_prefix}devices:{newline}"]
        for dev in target_devices:
            block.append(f"{' ' * (state['prop_indent'] + 2)}- {dev}{newline}")
        lines = lines[:insert_at] + block + lines[insert_at:]

    new_protect = [line.strip() for line in lines if re.match(r"^\s*(?:-\s*)?PROTECT[:=]", line)]
    if orig_protect != new_protect:
        raise ComposeError("Safety check failed: PROTECT setting in Compose file would be altered.")

    return "".join(lines)


def _atomic_write(path, content):
    st = path.stat()
    fd, tmp_name = tempfile.mkstemp(prefix=".winvm-compose.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, st.st_mode & 0o777)
        try:
            os.chown(tmp_name, st.st_uid, st.st_gid)
        except PermissionError:
            pass
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _diff_summary(before_state, target_image, target_env, target_devices):
    changes = {}
    if target_image is not None and before_state["image"] != target_image:
        changes["image"] = {"from": before_state["image"], "to": target_image}
    env_changes = {}
    for key in MANAGED_ENV_KEYS:
        old = before_state["env_managed"].get(key)
        new = target_env.get(key)
        if old != new:
            env_changes[key] = {"from": old, "to": new}
    if env_changes:
        changes["environment"] = env_changes
    if before_state["dev_managed"] != target_devices:
        changes["devices"] = {"from": before_state["dev_managed"], "to": target_devices}
    return changes


def edit(compose_path, service=DEFAULT_SERVICE, target_image=None, target_env=None,
         target_devices=None, apply=False, restore=False, stock_image=DEFAULT_STOCK_IMAGE):
    compose_path = Path(compose_path)
    if not compose_path.is_file():
        raise FileNotFoundError(f"Compose file not found: {compose_path}")
    text = compose_path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    before = _extract_state(lines, service)
    journal = _journal_path(compose_path)

    if restore:
        if journal.is_file():
            saved = json.loads(journal.read_text(encoding="utf-8"))
            target_image = saved.get("image")
            target_env = saved.get("environment", {})
            target_devices = saved.get("devices", [])
        else:
            target_image = stock_image
            target_env = {}
            target_devices = []
    else:
        target_env = {} if target_env is None else dict(target_env)
        target_devices = [] if target_devices is None else list(target_devices)

    changes = _diff_summary(before, target_image, target_env, target_devices)
    new_text = _rewrite_compose(text, service, target_image, target_env, target_devices)

    if apply:
        if not restore and not journal.exists():
            record = {
                "service": service,
                "image": before["image"],
                "environment": before["env_managed"],
                "devices": before["dev_managed"],
            }
            journal.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            try:
                os.chmod(journal, compose_path.stat().st_mode & 0o777)
            except OSError:
                pass
        if new_text != text:
            _atomic_write(compose_path, new_text)
        if restore and journal.exists():
            journal.unlink()

    return {
        "mode": "apply" if apply else "preview",
        "compose": str(compose_path),
        "service": service,
        "journal": str(journal),
        "changes": changes,
    }


def status(compose_path=None, service=DEFAULT_SERVICE):
    backdoor = qemu._kvm_vmware_backdoor_enabled()
    render_nodes = {}
    dri_dir = Path("/dev/dri")
    if dri_dir.is_dir():
        for node in sorted(dri_dir.glob("renderD*")):
            vendor = device = None
            try:
                vendor = (qemu.SYS_DRM / node.name / "device" / "vendor").read_text().strip().lower()
                device = (qemu.SYS_DRM / node.name / "device" / "device").read_text().strip().lower()
            except OSError:
                pass
            render_nodes[str(node)] = {
                "accessible": os.access(node, os.R_OK | os.W_OK),
                "vendor": vendor,
                "device": device,
            }
    summary, vulkan_error = host.command(["vulkaninfo", "--summary"])
    devices = host.vulkan_devices(summary or "")
    hardware = [d for d in devices if d.get("deviceType", "").endswith(("INTEGRATED_GPU", "DISCRETE_GPU"))]
    checks = {
        "linux_x86_64": platform.system() == "Linux" and platform.machine().lower() in ("x86_64", "amd64"),
        "kvm_access": os.access(qemu.KVM_DEVICE, os.R_OK | os.W_OK),
        "kvm_vmware_backdoor": backdoor is True,
        "render_node_present": bool(render_nodes),
        "docker_available": shutil.which("docker") is not None,
        "hardware_vulkan_device": bool(hardware) if summary is not None else None,
    }
    hints = []
    if not checks["kvm_vmware_backdoor"]:
        hints.append(
            "Enable KVM VMware backdoor for patched VMVGA WDDM 2.0: "
            "echo 'options kvm enable_vmware_backdoor=1' | sudo tee /etc/modprobe.d/kvm-vmware-backdoor.conf "
            "and reload kvm/kvm_amd (or kvm_intel) or reboot."
        )
    if not checks["render_node_present"]:
        hints.append("No /dev/dri/renderD* device found. Check Linux GPU kernel driver and permissions.")
    if not checks["docker_available"]:
        hints.append("Install Docker to run dockurr/windows containers.")

    result = {
        "mode": "status",
        "checks": checks,
        "render_nodes": render_nodes,
        "vulkan_devices": devices,
        "vulkan_error": vulkan_error,
        "next_steps": hints,
    }
    if compose_path is not None:
        compose_path = Path(compose_path)
        if not compose_path.is_file():
            raise FileNotFoundError(f"Compose file not found: {compose_path}")
        lines = compose_path.read_text(encoding="utf-8").splitlines(keepends=True)
        state = _extract_state(lines, service)
        result["compose"] = {
            "path": str(compose_path),
            "service": service,
            "image": state["image"],
            "managed_environment": state["env_managed"],
            "managed_devices": state["dev_managed"],
            "journal_present": _journal_path(compose_path).is_file(),
        }
    return result


def run(args):
    if args.dockur_command == "status":
        return status(args.compose, args.service)
    if args.dockur_command == "restore":
        return edit(args.compose, service=args.service, apply=args.apply,
                    restore=True, stock_image=args.stock_image)
    image, env, devices = _desired_for_configure(args)
    return edit(args.compose, service=args.service, target_image=image,
                target_env=env, target_devices=devices, apply=args.apply, restore=False)
