"""Reading the XAMPP installation and the state of its processes."""

import os
import re
import socket
import subprocess
import time

from .settings import setting


def pid_uptime(pid):
    """Seconds this process has been alive, or None if it disappeared."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8",
                  errors="replace") as handle:
            raw = handle.read()
        rest = raw[raw.rfind(")") + 2:].split()
        started = int(rest[19]) / os.sysconf("SC_CLK_TCK")
        with open("/proc/uptime", encoding="utf-8") as handle:
            now = float(handle.read().split()[0])
        return max(0.0, now - started)
    except (OSError, ValueError, IndexError):
        return None


def human_duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, _ = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def detect_xampp_root():
    """Find the XAMPP installation directory."""
    candidates = []
    env_root = os.environ.get("XAMPP_ROOT")
    if env_root:
        candidates.append(env_root)
    configured = setting("general", "xampp_root")
    if configured:
        candidates.append(configured)
    candidates.extend((
        "/opt/lampp",
        "/opt/xampp",
        "/usr/local/xampp",
        "/usr/local/lampp",
    ))
    for path in candidates:
        if path and os.path.isfile(os.path.join(path, "xampp")):
            return path
    return "/opt/lampp"


XAMPP_ROOT = detect_xampp_root()
XAMPP_CMD = os.path.join(XAMPP_ROOT, "xampp")


def xampp_version():
    try:
        with open(os.path.join(XAMPP_ROOT, "properties.ini"),
                  encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("base_stack_version="):
                    value = line.split("=", 1)[1].strip()
                    return re.sub(r"-\d+$", "", value)
    except OSError:
        pass
    return ""


def mysql_socket():
    """Read the MySQL socket path from my.cnf, with a sane fallback."""
    config = os.path.join(XAMPP_ROOT, "etc", "my.cnf")
    try:
        with open(config, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                match = re.match(r"\s*socket\s*=\s*(\S+)", line)
                if match:
                    return match.group(1)
    except OSError:
        pass
    return os.path.join(XAMPP_ROOT, "var", "mysql", "mysql.sock")


def clean_output(text):
    """Strip wrapper noise from XAMPP command output."""
    lines = []
    for line in text.replace("\r", "").splitlines():
        if "no version information available" in line:
            continue
        if "egrep: warning: egrep is obsolescent" in line:
            continue
        lines.append(line.rstrip())
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


def read_pids(markers):
    """Return PIDs whose command line contains one of *markers*."""
    if isinstance(markers, str):
        markers = (markers,)
    try:
        output = subprocess.run(
            ["ps", "-eo", "pid=,args="],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pids = []
    for line in output.splitlines():
        match = re.match(r"\s*(\d+)\s+(.*)$", line)
        if not match:
            continue
        pid, args = int(match.group(1)), match.group(2)
        if any(marker in args for marker in markers):
            pids.append(pid)
    return pids


def primary_pid(pids):
    return min(pids) if pids else None


def wait_for_exit(running, timeout=15.0):
    """Wait until running() returns False, polling at a relaxed interval."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not running():
            return True
        time.sleep(0.4)
    return not running()


def port_open(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            return sock.connect_ex(("127.0.0.1", port)) == 0
    except OSError:
        return False
