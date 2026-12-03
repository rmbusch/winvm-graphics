import argparse
from importlib.resources import files
import json
from pathlib import Path
import shutil
import subprocess
import sys

from . import activity, dockur, host, media, qemu, vmx


def main(argv=None):
    parser = argparse.ArgumentParser(description="Shared graphics for Windows virtual machines")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check Linux Workstation host prerequisites")
    for name in ("configure", "restore"):
        cmd = commands.add_parser(name, help=f"preview or apply a Workstation VMX {name} operation")
        cmd.add_argument("vmx", type=Path)
        cmd.add_argument("--apply", action="store_true", help="write the previewed changes")
        if name == "configure":
            cmd.add_argument("--radv-log", type=Path, metavar="MKS_LOG",
                             help="opt in to the per-VM Vulkan compatibility override for a recorded RADV rejection")
    cmd = commands.add_parser("renderer", help="inspect the guest 3D capability in the VM's vmware.log")
    cmd.add_argument("log", type=Path)
    cmd = commands.add_parser("sample", help="measure Linux GPU engine time for one running VM and its renderers")
    target = cmd.add_mutually_exclusive_group(required=True)
    target.add_argument("vmx", type=Path, nargs="?", help="Workstation VMX")
    target.add_argument("--qemu-pid", type=int, help="PID of the guest's qemu-system-x86_64 process")
    cmd.add_argument("--seconds", type=int, default=3, choices=range(1, 61), metavar="1..60")
    cmd = commands.add_parser("export-probe", help="copy the bundled D3D11 verifier for use inside Windows")
    cmd.add_argument("destination", type=Path)
    cmd.add_argument("--presentation", action="store_true", help="export the visible frame-pacing benchmark")
    media.add_parser(commands)
    qemu.add_parser(commands)
    dockur.add_parser(commands)
    args = parser.parse_args(argv)
    status = 0
    try:
        if args.command == "qemu":
            result = qemu.run(args)
        elif args.command == "dockur":
            result = dockur.run(args)
        elif args.command == "guest-media":
            result = media.run(args)
        elif args.command == "doctor":
            result = host.doctor()
            status = 0 if all(result["checks"].values()) else 1
        elif args.command in ("configure", "restore"):
            evidence = getattr(args, "radv_log", None)
            if evidence and not host.rejected_radv(evidence.read_text(errors="replace")):
                raise ValueError("Log lacks a presentation-capable RADV device refused by the Workstation Vulkan allowlist.")
            changes = vmx.edit(args.vmx, apply=args.apply, restore=args.command == "restore", radv=bool(evidence))
            result = {"mode": "apply" if args.apply else "preview", "changes": changes}
        elif args.command == "renderer":
            result = host.renderer(args.log.read_text(errors="replace"))
            status = 0 if result["status"] == "3d-advertised" else 1
        elif args.command == "sample":
            result = activity.sample(args.vmx, args.seconds, args.qemu_pid)
            status = 0 if result["graphics_activity_observed"] else 1
        else:
            name = "d3d11-present.exe" if args.presentation else "d3d11-probe.exe"
            payload = files("winvm_graphics").joinpath("data").joinpath(name)
            if not payload.is_file():
                raise ValueError("Install a built wheel to export its compiled guest verifier.")
            with payload.open("rb") as source, args.destination.open("xb") as target:
                shutil.copyfileobj(source, target)
            result = {"written": str(args.destination)}
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return status
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"winvm-graphics: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
