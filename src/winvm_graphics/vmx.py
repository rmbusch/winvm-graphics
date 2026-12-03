"""Edit only the requested ASCII VMX properties, preserving other bytes."""

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ENABLE = "mks.enable3d"
ALLOW = "mks.vk.allowUnsupportedDevices"
KEYS = (ENABLE, ALLOW)


class ConfigError(ValueError):
    pass


def field(data, key):
    name = re.escape(key.encode("ascii"))
    starts = re.findall(rb"(?im)^[ \t]*" + name + rb"[ \t]*=", data)
    pattern = rb'(?im)^([ \t]*' + name + rb'[ \t]*=[ \t]*")([^"\r\n]*)("[ \t]*(?:#[^\r\n]*)?)(\r?\n|$)'
    matches = list(re.finditer(pattern, data))
    if len(starts) > 1 or len(starts) != len(matches):
        raise ConfigError(f"Ambiguous or malformed VMX field {key}")
    return matches[0] if matches else None


def value(data, key):
    match = field(data, key)
    try:
        return match[2].decode("ascii") if match else None
    except UnicodeDecodeError as error:
        raise ConfigError(f"Expected an ASCII value for {key}") from error


def write_field(data, key, requested):
    match = field(data, key)
    if match:
        if requested is None:
            return data[:match.start()] + data[match.end():]
        return data[:match.start(2)] + requested.encode("ascii") + data[match.end(2):]
    if requested is None:
        return data
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    if data and not data.endswith(b"\n"):
        data += newline
    return data + f'{key} = "{requested}"'.encode("ascii") + newline


def powered_off(path, data):
    if any(path.parent.glob("*.lck")):
        raise ConfigError("The VM is locked. Shut down Windows and close its Workstation tab.")
    if field(data, "encryption.data"):
        raise ConfigError("This VMX contains encrypted settings. Use Workstation's Display settings to enable 3D.")
    checkpoint = field(data, "checkpoint.vmState")
    if checkpoint and checkpoint[2]:
        raise ConfigError("The VM has a saved state. Resume it and shut down Windows first.")
    if value(data, "config.version") != "8" or not re.match(
        r"^(?:windows|win(?:vista|[0-9]))", value(data, "guestOS") or "", re.I
    ):
        raise ConfigError("Expected a readable VMware Windows VMX with config.version 8.")


def ensure_idle(path):
    vmrun = shutil.which("vmrun")
    if vmrun:
        result = subprocess.run([vmrun, "-T", "ws", "list"], capture_output=True,
                                text=True, errors="replace", timeout=30)
        if result.returncode:
            raise ConfigError("vmrun could not list running VMs. Check Workstation and retry.")
        if any(Path(line.strip()).resolve() == path.resolve() for line in result.stdout.splitlines()
               if line.strip().lower().endswith(".vmx")):
            raise ConfigError("This VM is running. Shut down Windows first.")


def atomic_write(path, data, preserve=False):
    fd, temporary = tempfile.mkstemp(prefix=".winvm-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if preserve:
            attrs = path.stat()
            if os.name == "posix" and os.stat(temporary).st_gid != attrs.st_gid:
                os.chown(temporary, attrs.st_uid, attrs.st_gid)
            shutil.copystat(path, temporary)
            os.utime(temporary, None)
        os.replace(temporary, path)
        if os.name == "posix":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextlib.contextmanager
def exclusive(path):
    # flock is released by the kernel when a writer exits, including on crash.
    import fcntl
    with open(path, "a+b", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW, 0o600)) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def edit(path, *, apply, restore=False, radv=False):
    path = Path(path).absolute()
    if path.suffix.lower() != ".vmx" or path.is_symlink() or not path.is_file():
        raise ConfigError("Specify a regular .vmx file.")
    if apply and os.name != "posix":
        raise ConfigError("Apply changes from Linux. Preview is available on other hosts.")
    prefix = path.with_name(path.name + ".winvm-graphics")
    journal = Path(str(prefix) + ".json")
    lock = exclusive(str(prefix) + ".lock") if apply else contextlib.nullcontext()
    with lock:
        data = path.read_bytes()
        powered_off(path, data)
        attrs = path.stat()
        if apply and (attrs.st_uid != os.geteuid() or attrs.st_nlink != 1):
            raise ConfigError("Run as the owner of a VMX file with a single hard link.")
        if journal.is_symlink():
            raise ConfigError("Unexpected symlink at the settings journal.")
        try:
            original = json.loads(journal.read_text("utf-8")) if journal.exists() else {}
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ConfigError("Unreadable settings journal. Inspect it before continuing.") from error
        if not isinstance(original, dict) or any(
            k not in KEYS or v is not None and
            (not isinstance(v, str) or v.lower() not in ("true", "false", "0", "1"))
            for k, v in original.items()
        ):
            raise ConfigError("Invalid settings journal.")
        if restore and not original:
            if apply:
                journal.unlink(missing_ok=True)
            return {}
        desired = original.copy() if restore else {ENABLE: "TRUE"}
        if radv and not restore:
            desired[ALLOW] = "TRUE"
        updated = data
        changes = {}
        for key, target in desired.items():
            current = value(data, key)
            if current is not None and current.lower() not in ("true", "false", "0", "1"):
                raise ConfigError(f"Unrecognized boolean value in {key}")
            if (key in original and (current or "").lower() != (original[key] or "").lower()
                    and (current or "").lower() not in ("true", "1")):
                raise ConfigError(f"{key} changed outside winvm-graphics. Resolve it before continuing.")
            if current == target or (target == "TRUE" and (current or "").lower() in ("true", "1")):
                continue
            original.setdefault(key, current)
            changes[key] = {"from": current, "to": target}
            updated = write_field(updated, key, target)
        if apply:
            if updated != data:
                ensure_idle(path)
                if not restore:
                    atomic_write(journal, json.dumps(original, indent=2).encode())
                latest = path.read_bytes()
                powered_off(path, latest)
                if latest != data:
                    raise ConfigError("The VMX changed during configuration. Close Workstation and retry.")
                atomic_write(path, updated, preserve=True)
            if restore:
                journal.unlink(missing_ok=True)
        return changes
