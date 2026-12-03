#!/usr/bin/env python3
"""Container-side driver for the disposable Windows-in-KVM Yttrium/Venus lab."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import stat
import string
import struct
import subprocess
import sys
import tempfile
import time

LAB = Path("/lab")
SRC = LAB / "src"
RUN = LAB / "run"
VM = LAB / "vm"
OUT = LAB / "out"
OVMF_CODE = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
OVMF_VARS = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
RENDER = "/dev/dri/renderD128"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
PROBES = ("d3d11-probe.exe", "d3d11-present.exe")
QEMU_NAMES = ("qemu-system-x86_64", "qemu-system-x86_64.bin", "qemu-kvm")


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def safe_name(value):
    if not NAME.fullmatch(value) or value in {"base", "install"}:
        raise argparse.ArgumentTypeError("use a 1–40 character lowercase ASCII name, reserving base and install")
    return value


def trial_name(value):
    if safe_name(value) == "stage":
        raise argparse.ArgumentTypeError("stage is reserved for driver staging")
    return value


def seconds(value):
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value) or not 1 <= int(value) <= 86400:
        raise argparse.ArgumentTypeError("seconds must be an integer from 1 to 86400")
    return int(value)


def render_node(value):
    if not re.fullmatch(r"/dev/dri/renderD[0-9]{1,6}", value):
        raise argparse.ArgumentTypeError("expected /dev/dri/renderD followed by its decimal node number")
    return value


def hostmem_gib(value):
    size = seconds(value)
    if size & (size - 1) or size > 64:
        raise argparse.ArgumentTypeError("hostmem must be a power of two between 1 and 64 GiB")
    return size


def phase_script(args):
    expected = "stage.ps1" if args.name == "stage" else "trial.ps1"
    if args.script != expected:
        raise ValueError(f"{args.name} must use {expected}")


def regular_file(path):
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"expected a regular file at {path}")
    return path


def new_path(path):
    # lexists catches dangling symlinks too.
    if os.path.lexists(path):
        raise FileExistsError(f"{path} already exists")


@contextlib.contextmanager
def lab_lock():
    if LAB.resolve(strict=True) != LAB:
        raise ValueError("/lab must be a real directory")
    os.umask(0o077)
    for path in (RUN, VM, OUT):
        path.mkdir(exist_ok=True)
        if path.resolve(strict=True) != path or not path.is_dir():
            raise ValueError(f"{path} must be a real directory")
    flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(RUN / "vm.lock", flags, 0o600)) as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError("the lab lock must be a regular file")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("another container lab operation is active") from error
        yield


def build_payload(run, name, script=None):
    iso = run / "payload.iso"
    with tempfile.TemporaryDirectory(dir=run) as temp:
        stage = Path(temp)
        wvg = stage / "wvg"
        wvg.mkdir()
        if script is None:
            alphabet = string.ascii_letters + string.digits
            password = "".join(secrets.choice(alphabet) for _ in range(20)) + "!a1"
            text = regular_file(SRC / "payload/autounattend.xml.in").read_text(encoding="utf-8")
            (stage / "autounattend.xml").write_text(text.replace("@@PASSWORD@@", password), encoding="utf-8")
            for tool in ("firstlogon.ps1", "agent.ps1"):
                shutil.copyfile(regular_file(SRC / "payload" / tool), wvg / tool)
            shutil.copyfile(regular_file(SRC / "driver/VirtIOTestCert.cer"), wvg / "VirtIOTestCert.cer")
            label = "WVGINSTALL"
        else:
            (wvg / "phase.txt").write_text(name + "\n", encoding="ascii")
            shutil.copyfile(regular_file(SRC / "phases" / script), wvg / "phase.ps1")
            shutil.copyfile(regular_file(SRC / "phases/common.ps1"), wvg / "common.ps1")
            for tool in PROBES:
                shutil.copyfile(regular_file(SRC / "probe" / tool), wvg / tool)
            if script == "stage.ps1":
                regular_file(SRC / "driver/Win11/amd64/viogpu3d.inf")
                shutil.copytree(SRC / "driver/Win11", wvg / "driver/Win11", symlinks=True)
                if any(path.is_symlink() for path in (wvg / "driver").rglob("*")):
                    raise ValueError("stage a driver package without symlinks")
            label = "WVGPHASE"
        subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-J", "-joliet-long", "-R", "-V", label,
                        "-o", str(iso), str(stage)], check=True, timeout=60)
    return iso


def base_media():
    disk = regular_file(VM / "base.qcow2")
    vars_fd = regular_file(VM / "base_VARS.fd")
    if any(path.stat().st_nlink != 1 for path in (disk, vars_fd)):
        raise ValueError("base disk and firmware vars must be private to this lab")
    return disk, vars_fd


def check_media_destinations(name):
    disk, vars_fd = VM / f"{name}.qcow2", VM / f"{name}_VARS.fd"
    new_path(disk)
    new_path(vars_fd)
    return disk, vars_fd


def create_media(name, backing=None):
    disk, vars_fd = check_media_destinations(name)
    with tempfile.TemporaryDirectory(dir=VM) as temp:
        temp_disk, temp_vars = Path(temp) / "disk.qcow2", Path(temp) / "vars.fd"
        argv = ["qemu-img", "create", "-q", "-f", "qcow2"]
        if backing is None:
            argv += [str(temp_disk), "64G"]
            source_vars = OVMF_VARS
        else:
            source_disk, source_vars = backing
            argv += ["-F", "qcow2", "-b", str(source_disk), str(temp_disk)]
        subprocess.run(argv, check=True, timeout=60)
        shutil.copyfile(source_vars, temp_vars)
        os.link(temp_disk, disk)
        try:
            os.link(temp_vars, vars_fd)
        except OSError:
            disk.unlink()
            raise
    return disk, vars_fd


class QMP:
    def __init__(self, path, proc, deadline):
        self.sock = socket.socket(socket.AF_UNIX)
        self.buffer = b""
        try:
            while True:
                if proc.poll() is not None:
                    raise ProcessLookupError("QEMU exited before the QMP connection")
                try:
                    self.sock.settimeout(max(0.001, min(2, deadline - time.monotonic())))
                    self.sock.connect(str(path))
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("QMP socket did not become ready")
                    time.sleep(min(0.2, remaining))
            if "QMP" not in self.read(deadline):
                raise ValueError("invalid QMP greeting")
            reply = self.cmd("qmp_capabilities", deadline)
            if "error" in reply:
                raise ValueError(f"QMP capabilities rejected: {reply['error']}")
        except BaseException:
            self.close()
            raise

    def set_timeout(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("QMP deadline")
        self.sock.settimeout(remaining)

    def read(self, deadline):
        while b"\n" not in self.buffer:
            self.set_timeout(deadline)
            chunk = self.sock.recv(4096)
            if not chunk:
                raise EOFError("QMP disconnected")
            self.buffer += chunk
            if len(self.buffer) > 1_048_576:
                raise ValueError("oversized QMP message")
        line, _, self.buffer = self.buffer.partition(b"\n")
        return json.loads(line)

    def cmd(self, name, deadline, **arguments):
        self.set_timeout(deadline)
        self.sock.sendall((json.dumps({"execute": name, "arguments": arguments}) + "\n").encode())
        while True:
            reply = self.read(deadline)
            if "return" in reply or "error" in reply:
                return reply

    def close(self):
        self.sock.close()


def qemu_argv(disk, vars_fd, cdroms, render, qmp, install=False):
    argv = ["qemu-system-x86_64", "-no-user-config", "-nodefaults", "-name", "wvg-venus",
            "-accel", "kvm", "-cpu", "host", "-m", "6G", "-smp", "4,sockets=1,cores=4,threads=1"]
    if render:
        argv += ["-machine", "q35,memory-backend=pc.ram",
                 "-object", "memory-backend-memfd,id=pc.ram,size=6G,share=on",
                 "-vga", "none", "-device", "virtio-vga-gl,id=yttrium,blob=on,venus=on,hostmem=4G",
                 "-display", f"egl-headless,rendernode={render}"]
    else:
        argv += ["-machine", "q35", "-vga", "std", "-display", "none"]
    argv += ["-drive", f"if=pflash,unit=0,format=raw,readonly=on,file={OVMF_CODE}",
             "-drive", f"if=pflash,unit=1,format=raw,file={vars_fd}",
             "-drive", f"if=none,id=bootdisk,format=qcow2,discard=unmap,file={disk}",
             "-device", "ide-hd,bus=ide.0,drive=bootdisk,bootindex=1"]
    for index, iso in enumerate(cdroms):
        boot = ",bootindex=2" if install and index == 0 else ""
        argv += ["-drive", f"if=none,id=cd{index},media=cdrom,format=raw,readonly=on,file={iso}",
                 "-device", f"ide-cd,bus=ide.{index + 1},drive=cd{index}{boot}"]
    argv += ["-device", "qemu-xhci,id=xhci", "-device", "usb-tablet,bus=xhci.0", "-rtc", "base=localtime",
             "-nic", "none", "-serial", "none", "-parallel", "none", "-monitor", "none",
             "-qmp", f"unix:{qmp},server=on,wait=off"]
    return argv


def stop(proc):
    if proc.poll() is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)


def exit_status(code):
    return code if code >= 0 else 128 - code


def run_vm(run, media, cdroms, render, timeout, install=False, shot_every=30):
    qmp_path = run / "qmp"
    argv = qemu_argv(*media, cdroms, render, qmp_path, install)
    log("launch: " + " ".join(argv))
    started = time.monotonic()
    deadline = started + timeout
    with (run / "qemu.log").open("x") as errlog:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=errlog, stderr=subprocess.STDOUT,
                                start_new_session=True)
        qmp = None
        status = "exited"
        try:
            qmp = QMP(qmp_path, proc, min(deadline, started + 30))
            next_shot = started + shot_every
            while proc.poll() is None:
                now = time.monotonic()
                if now >= deadline:
                    status = "timeout"
                    break
                command_deadline = min(deadline, now + 3)
                if install and now - started < 40:
                    reply = qmp.cmd("send-key", command_deadline, keys=[{"type": "qcode", "data": "ret"}])
                    if "error" in reply:
                        raise ValueError(f"QMP send-key rejected: {reply['error']}")
                if now >= next_shot:
                    reply = qmp.cmd("screendump", command_deadline, filename=str(run / "latest.png"), format="png")
                    if "error" in reply:
                        log(f"screendump: {reply['error']}")
                    next_shot = now + shot_every
                time.sleep(max(0, min(0.5, deadline - time.monotonic())))
        except (OSError, ValueError, EOFError) as error:
            # QMP may disconnect just before a normal QEMU exit is reaped.
            try:
                proc.wait(timeout=max(0, min(0.5, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                status = "timeout" if time.monotonic() >= deadline else "qmp-error"
                log(f"{status}: {error}")
        finally:
            try:
                if qmp is not None:
                    qmp.close()
            finally:
                stop(proc)
                qmp_path.unlink(missing_ok=True)
    result = {"tag": run.name, "status": status, "returncode": proc.returncode,
              "elapsed_s": int(time.monotonic() - started), "disk": str(media[0])}
    print(json.dumps(result), flush=True)
    if status == "timeout":
        return 124
    return 1 if status == "qmp-error" else exit_status(proc.returncode)


def run_dir(name):
    run = RUN / name
    run.mkdir()
    return run


def cmd_install(args):
    check_media_destinations("base")
    source = regular_file(LAB / "iso/win11.iso")
    run = run_dir("install")
    payload = run / "payload.iso"
    try:
        build_payload(run, "install")
        return run_vm(run, create_media("base"), [source, payload], None, args.timeout, install=True)
    finally:
        payload.unlink(missing_ok=True)


def cmd_phase(args):
    phase_script(args)
    if (args.gpu, args.overlay) != ((False, False) if args.name == "stage" else (True, True)):
        raise ValueError("stage uses the base with standard VGA; trials require --gpu and --overlay")
    base = base_media()
    if args.overlay:
        check_media_destinations(args.name)
    run = run_dir(args.name)
    payload = build_payload(run, args.name, args.script)
    media = create_media(args.name, base) if args.overlay else base
    return run_vm(run, media, [payload], args.render_node if args.gpu else None, args.timeout,
                  shot_every=args.shot_every)


def cmd_payload(args):
    phase_script(args)
    print(build_payload(run_dir(args.name), args.name, args.script))
    return 0


def cmd_cli(args):
    base = base_media()
    check_media_destinations(args.name)
    run = run_dir(args.name)
    payload = build_payload(run, args.name, "trial.ps1")
    disk, vars_fd = create_media(args.name, base)
    prefix = ["winvm-graphics", "qemu"]
    display = ["--backend", "system", "--display", "egl-headless", "--render-node", args.render_node]
    argv = display + ["--disk", str(disk), "--disk-format", "qcow2", "--uefi-code", str(OVMF_CODE),
                      "--uefi-vars", str(vars_fd), "--cdrom", str(payload), "--persist", "--memory-gib", "6",
                      "--cpus", "4", "--hostmem-gib", str(args.hostmem)]
    with (run / "probe-sha256.txt").open("x") as report:
        subprocess.run(["sha256sum", *(str(SRC / "probe" / name) for name in PROBES)],
                       stdout=report, check=True, timeout=10)
    for command, options in (("preflight", display), ("plan", argv), ("launch", argv)):
        with (run / f"{command}.json").open("x") as output, (run / f"{command}.log").open("x") as errors:
            proc = subprocess.Popen(prefix + [command] + options, stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=errors, start_new_session=True)
            try:
                rc = exit_status(proc.wait(timeout=args.timeout if command == "launch" else 45))
            except subprocess.TimeoutExpired:
                log(f"packaged CLI {command} timed out")
                return 124
            finally:
                stop(proc)
        log(f"packaged CLI {command} exit={rc}")
        if rc:
            return rc
    return 0


def largest_gpt_partition(data, sector=512):
    """Return the byte offset and length of the largest GPT partition."""
    header = data[sector:2 * sector]
    if len(header) < 88 or header[:8] != b"EFI PART":
        raise ValueError("no GPT header")
    entries_lba, count, entry_size = struct.unpack_from("<QII", header, 72)
    start = entries_lba * sector
    if entry_size < 128 or not count or start < 2 * sector or start + count * entry_size > len(data):
        raise ValueError("invalid or incomplete GPT partition table")
    best = None
    for index in range(count):
        entry = data[start + index * entry_size:][:entry_size]
        if entry[:16] == bytes(16):
            continue
        first, last = struct.unpack_from("<QQ", entry, 32)
        if not first or last < first:
            raise ValueError("invalid GPT partition range")
        span = (first * sector, (last - first + 1) * sector)
        if best is None or span[1] > best[1]:
            best = span
    if best is None:
        raise ValueError("no GPT partitions")
    return best


def cmd_extract(args):
    r"""Copy C:\wvg through a read-only FUSE export of the Windows partition."""
    disk, dest = Path(args.disk), Path(args.dest)
    if disk != VM / disk.name or disk.suffix != ".qcow2":
        raise ValueError("expected a lab qcow2 under /lab/vm")
    if disk.stem != "base":
        trial_name(disk.stem)
    if dest != OUT / dest.name or not NAME.fullmatch(dest.name):
        raise ValueError("expected a new named directory under /lab/out")
    regular_file(disk)
    dest.mkdir()
    with tempfile.TemporaryDirectory(dir=RUN) as temp:
        head, mount = Path(temp) / "gpt-head.bin", Path(temp) / "windows.raw"
        subprocess.run(["qemu-img", "dd", "-f", "qcow2", "-O", "raw", f"if={disk}", f"of={head}",
                        "bs=1M", "count=2"], check=True, timeout=30)
        offset, size = largest_gpt_partition(head.read_bytes())
        mount.touch(exist_ok=False)
        daemon = subprocess.Popen([
            "qemu-storage-daemon",
            "--blockdev", f"driver=file,node-name=f0,filename={disk},read-only=on",
            "--blockdev", "driver=qcow2,node-name=q0,file=f0,read-only=on",
            "--blockdev", f"driver=raw,node-name=c0,file=q0,offset={offset},size={size},read-only=on",
            "--export", f"type=fuse,id=e0,node-name=c0,mountpoint={mount},writable=off"],
            start_new_session=True)
        try:
            deadline = time.monotonic() + 10
            while mount.stat().st_size != size:
                if daemon.poll() is not None or time.monotonic() >= deadline:
                    raise OSError("FUSE export did not become ready")
                time.sleep(0.1)
            subprocess.run(["7z", "x", "-y", "-tntfs", f"-o{dest}", str(mount), "wvg"],
                           check=True, timeout=120, stdout=subprocess.DEVNULL)
            if not (dest / "wvg").is_dir():
                raise ValueError("7-Zip did not extract the guest's wvg directory")
        finally:
            stop(daemon)
    print(dest)
    return 0


def cmd_sample(args):
    # Match the exact writable drive for this run, not a shared QEMU argv fragment.
    drive = f"file={VM / (args.name + '.qcow2')}".encode()
    pids = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if (proc / "exe").readlink().name.removesuffix(" (deleted)") not in QEMU_NAMES:
                continue
            argv = (proc / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            if any(drive in arg.split(b",") for option, arg in zip(argv, argv[1:]) if option == b"-drive"):
                pids.append(proc.name)
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    if len(pids) != 1:
        print(f"found {len(pids)} QEMU processes for {args.name}", file=sys.stderr)
        return 4 if not pids else 2
    sample = subprocess.run(["winvm-graphics", "sample", "--qemu-pid", pids[0], "--seconds", "5"],
                            capture_output=True, text=True, timeout=10)
    if sample.returncode == 2 and ("No per-client DRM engine counters" in sample.stderr
                                  or "must belong to a running" in sample.stderr):
        print(sample.stderr.strip(), file=sys.stderr)
        return 4
    if sample.returncode not in (0, 1):
        raise ValueError(f"winvm-graphics sample exit {sample.returncode}: {sample.stderr.strip()}")
    result = json.loads(sample.stdout)
    engines = result.get("engine_time_ns") if isinstance(result, dict) else None
    if not isinstance(engines, dict):
        raise ValueError("invalid sample engine counters")
    if not engines:
        print("no stable per-client engine counters in this sample", file=sys.stderr)
        return 4
    if {device.lower() for device in engines} != {args.pci}:
        print(f"sample PCI devices {sorted(engines)} do not match render-node PCI device {args.pci}",
              file=sys.stderr)
        return 3
    print(json.dumps(result, separators=(",", ":")))
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("install")
    p.add_argument("--timeout", type=seconds, default=6000)
    p.set_defaults(func=cmd_install)
    p = sub.add_parser("phase")
    p.add_argument("name", type=safe_name)
    p.add_argument("--script", choices=("stage.ps1", "trial.ps1"), required=True)
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--overlay", action="store_true")
    p.add_argument("--render-node", type=render_node, default=RENDER)
    p.add_argument("--timeout", type=seconds, default=1200)
    p.add_argument("--shot-every", type=seconds, default=30)
    p.set_defaults(func=cmd_phase)
    p = sub.add_parser("payload")
    p.add_argument("name", type=safe_name)
    p.add_argument("--script", choices=("stage.ps1", "trial.ps1"), required=True)
    p.set_defaults(func=cmd_payload)
    p = sub.add_parser("cli")
    p.add_argument("name", type=trial_name)
    p.add_argument("timeout", type=seconds)
    p.add_argument("hostmem", type=hostmem_gib, nargs="?", default=4)
    p.add_argument("render_node", type=render_node, nargs="?", default=RENDER)
    p.set_defaults(func=cmd_cli)
    p = sub.add_parser("extract")
    p.add_argument("disk")
    p.add_argument("dest")
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("sample")
    p.add_argument("name", type=trial_name)
    p.add_argument("pci")
    p.set_defaults(func=cmd_sample)
    args = parser.parse_args()
    try:
        if args.command == "sample":
            if not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", args.pci):
                raise ValueError("expected the render node's PCI address")
            return args.func(args)
        with lab_lock():
            return args.func(args)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    except subprocess.CalledProcessError as error:
        print(f"lab: {error}", file=sys.stderr)
        return exit_status(error.returncode)
    except subprocess.TimeoutExpired as error:
        print(f"lab: {error}", file=sys.stderr)
        return 124
    except (OSError, ValueError, KeyError) as error:
        print(f"lab: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
