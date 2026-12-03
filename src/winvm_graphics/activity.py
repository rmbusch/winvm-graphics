"""Measure Linux DRM engine time attributed to one running VM."""

from pathlib import Path
import re
import time


def processes(vmx, proc, qemu_pid=None):
    parents, roots = {}, set()
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / "stat").read_bytes().rsplit(b") ", 1)[1].split()
            pid = int(entry.name)
            parents[pid] = int(fields[1])
            try:
                exe = (entry / "exe").readlink().name.removesuffix(" (deleted)")
            except PermissionError:
                exe = (entry / "comm").read_text().strip()
            if qemu_pid is not None:
                if pid == qemu_pid and exe in ("qemu-system-x86_64", "qemu-system-x86_64.bin", "qemu-kvm"):
                    roots.add(pid)
                continue
            if not exe.startswith("vmware-vmx"):
                continue
            args = (entry / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            for arg in args[1:]:
                if arg.lower().endswith(b".vmx"):
                    target = (entry / "cwd" / arg.decode(errors="surrogateescape")).resolve()
                    if target == vmx:
                        roots.add(pid)
        except (OSError, ValueError, IndexError):
            continue
    if len(roots) != 1:
        if qemu_pid is not None:
            raise ValueError("The supplied PID must belong to a running x86-64 QEMU process visible to this user.")
        raise ValueError("Could not identify one running vmware-vmx for this VMX under the current user.")
    tree = roots.copy()
    while True:
        children = {pid for pid, parent in parents.items() if parent in tree}
        if children <= tree:
            return tree
        tree.update(children)


def read_engines(raw):
    client = re.search(r"(?m)^drm-client-id:\s*(\d+)\s*$", raw)
    device = re.search(r"(?m)^drm-pdev:\s*(\S+)\s*$", raw)
    if not client or not device:
        return {}
    return {(device[1], client[1], engine): int(value) for engine, value in
            re.findall(r"(?m)^drm-engine-([\w-]+):\s*(\d+) ns\s*$", raw)}


def counters(vmx, proc, qemu_pid):
    result = {}
    for pid in processes(vmx, proc, qemu_pid):
        try:
            for item in (proc / str(pid) / "fdinfo").iterdir():
                try:
                    for key, ns in read_engines(item.read_text(errors="replace")).items():
                        result[key] = max(ns, result.get(key, 0))
                except OSError:
                    continue
        except OSError:
            continue
    return result


def sample(vmx, seconds, qemu_pid=None, proc=Path("/proc")):
    if (vmx is None) == (qemu_pid is None):
        raise ValueError("Specify one Workstation VMX or --qemu-pid.")
    if vmx is not None:
        vmx = vmx.resolve(strict=True)
    start = time.monotonic()
    before = counters(vmx, proc, qemu_pid)
    time.sleep(seconds)
    after = counters(vmx, proc, qemu_pid)
    if not before and not after:
        raise ValueError("No per-client DRM engine counters available for this VM and driver.")
    totals = {}
    for device, client, engine in before.keys() & after.keys():
        key = device, client, engine
        delta = after[key] - before[key]
        if delta >= 0:
            engines = totals.setdefault(device, {})
            engines[engine] = engines.get(engine, 0) + delta
    return {"elapsed_seconds": round(time.monotonic() - start, 3), "engine_time_ns": totals,
            "new_clients": len({k[:2] for k in after} - {k[:2] for k in before}),
            "closed_clients": len({k[:2] for k in before} - {k[:2] for k in after}),
            "activity_observed": any(v > 0 for engines in totals.values() for v in engines.values()),
            "graphics_activity_observed": any(
                ns > 0 and re.fullmatch(r"(?:gfx|render|rcs|3d)\d*", engine, re.I)
                for engines in totals.values() for engine, ns in engines.items())}
