#!/usr/bin/env python3
"""XAMPP Control Panel - a Windows-style manager for XAMPP for Linux.

A small GTK 3 application that starts and stops Apache, MySQL/MariaDB and
ProFTPD, shows their PIDs and ports, and opens logs, configuration files and
local web tools. It is designed to feel like the classic XAMPP Control Panel
from Windows, with a Windows 11 inspired light theme.

Licensed under the MIT license. Not affiliated with Apache Friends.
"""

from __future__ import annotations

import configparser
import glob
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
from string import Template
import time
import warnings
from dataclasses import dataclass

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

__version__ = "1.3.2"
APP_NAME = "XAMPP Control Panel"
APP_ID = "io.github.shahisha1.XamppControlPanel"

APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _find_icon():
    for candidate in (
        os.path.join(APP_DIR, "xampp.svg"),
        os.path.join(APP_DIR, "assets", "xampp.svg"),
        os.path.join(APP_DIR, "..", "assets", "xampp.svg"),
    ):
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return os.path.join(APP_DIR, "xampp.svg")


ICON_PATH = _find_icon()
ASKPASS = os.path.join(APP_DIR, "askpass.sh")
MYSQL_STOP_HELPER = "/usr/local/lib/xampp-control-panel/stop-mysql"

CONFIG_HOME = os.environ.get(
    "XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
SETTINGS_DIR = os.path.join(CONFIG_HOME, "xampp-control-panel")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "settings.ini")
DEVNULL = subprocess.DEVNULL

DEFAULT_WIDTH = 1000
DEFAULT_HEIGHT = 840


# ---------------------------------------------------------------------------
# settings & paths
# ---------------------------------------------------------------------------

def load_settings():
    parser = configparser.ConfigParser()
    try:
        parser.read(SETTINGS_PATH)
    except (configparser.Error, OSError):
        pass
    return parser


SETTINGS = load_settings()


def setting(section, option, fallback=""):
    try:
        return SETTINGS.get(section, option, fallback=fallback)
    except (configparser.Error, ValueError):
        return fallback


def int_setting(section, option, fallback):
    try:
        return int(setting(section, option, str(fallback)))
    except (TypeError, ValueError):
        return fallback


def greeting_text():
    """A small personal hello for the top of the window."""
    hour = time.localtime().tm_hour
    if 5 <= hour < 12:
        part = "Good morning"
    elif 12 <= hour < 18:
        part = "Good afternoon"
    else:
        part = "Good evening"
    name = setting("general", "nickname", "").strip()
    if not name:
        name = "coder"
    return f"{part}, {name}"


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


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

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


def ask_password(title, text):
    """Ask for a password with zenity, returning None if unavailable."""
    zenity = shutil.which("zenity")
    if not zenity:
        return None
    try:
        proc = subprocess.run(
            [zenity, "--password", "--title", title, "--text", text],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.rstrip("\n")


def sudo_run(argv, timeout=300):
    """Run *argv* as root, using zenity askpass when sudo needs a password."""
    env = dict(os.environ)
    env["SUDO_ASKPASS"] = ASKPASS
    command = ["sudo", "-n"] + argv
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
            env=env, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, "Command timed out."
    except OSError as exc:
        return False, str(exc)

    error = (proc.stderr or "").lower()
    needs_auth = proc.returncode != 0 and any(
        needle in error for needle in (
            "password is required",
            "terminal is required",
            "no tty present",
            "askpass",
        )
    )
    if needs_auth:
        if not os.access(ASKPASS, os.X_OK):
            return False, "sudo needs a password but askpass.sh is missing."
        try:
            proc = subprocess.run(
                ["sudo", "-A"] + argv,
                capture_output=True, text=True, timeout=timeout,
                env=env, stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return False, "Authentication timed out."
        except OSError as exc:
            return False, str(exc)

    output = clean_output((proc.stdout or "") + (proc.stderr or ""))
    return proc.returncode == 0, output


def run_user(argv, timeout=30, password=None):
    """Run a command as the current user, optionally with MYSQL_PWD."""
    env = dict(os.environ)
    if password is not None:
        env["MYSQL_PWD"] = password
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, env=env,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, "Command timed out."
    except OSError as exc:
        return False, str(exc)
    return proc.returncode == 0, clean_output(
        (proc.stdout or "") + (proc.stderr or ""))


def open_url(url):
    try:
        subprocess.Popen(
            ["xdg-open", url], stdout=DEVNULL, stderr=DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def _desktop_command(desktop_id):
    """Return the Exec command from a .desktop file, without field codes."""
    if not desktop_id:
        return None
    data_home = os.environ.get(
        "XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    for directory in (os.path.join(data_home, "applications"),
                      "/usr/local/share/applications",
                      "/usr/share/applications"):
        path = os.path.join(directory, desktop_id)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                in_entry = False
                for line in handle:
                    line = line.strip()
                    if line.startswith("["):
                        in_entry = line == "[Desktop Entry]"
                    elif in_entry and line.startswith("Exec="):
                        command = shlex.split(line[5:])
                        return [part for part in command
                                if not part.startswith("%")]
        except OSError:
            continue
    return None


def open_file_manager(path):
    """Open a directory in a desktop file manager, never a web browser."""
    if not os.path.isdir(path):
        return False
    for name in ("nautilus", "thunar", "dolphin", "nemo", "caja",
                 "pcmanfm", "krusader"):
        executable = shutil.which(name)
        if executable is None:
            continue
        try:
            subprocess.Popen(
                [executable, path], stdout=DEVNULL, stderr=DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            continue

    # No known file manager on PATH. Use the desktop handler, but skip it if
    # the association points at a browser (that is the file:// loop).
    try:
        handler = subprocess.run(
            ["xdg-mime", "query", "default", "inode/directory"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    browsers = ("firefox", "chrom", "brave", "edge", "opera", "vivaldi")
    if not handler or any(name in handler.lower() for name in browsers):
        return False
    command = _desktop_command(handler)
    if not command:
        return False
    try:
        subprocess.Popen(
            command + [path], stdout=DEVNULL, stderr=DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def open_path(path):
    if os.path.isdir(path):
        open_file_manager(path)
        return
    editor = setting("general", "editor").strip()
    if editor:
        command = [editor, "--reuse-window", path]
        if os.path.basename(editor) not in (
                "code", "codium", "code-insiders"):
            command = [editor, path]
    else:
        editor = next(
            (cmd for cmd in ("code", "codium", "gedit", "kate", "xdg-open")
             if shutil.which(cmd)), None)
        if editor is None:
            editor = "xdg-open"
        command = [editor, path]
        if os.path.basename(editor) in ("code", "codium"):
            command.insert(1, "--reuse-window")
    try:
        subprocess.Popen(
            command, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True,
        )
    except OSError:
        pass


def mysql_console_command():
    """Command that opens XAMPP's own MySQL client with its socket config."""
    client = os.path.join(XAMPP_ROOT, "bin", "mysql")
    defaults = os.path.join(XAMPP_ROOT, "etc", "my.cnf")
    return " ".join((shlex.quote(client),
                     f"--defaults-file={shlex.quote(defaults)}",
                     "-u", "root"))


def open_terminal(cwd, command=None):
    """Open a terminal in *cwd*, optionally running *command*.

    XAMPP's bin directory is prepended to PATH so ``php``, ``mysql`` and the
    other bundled tools resolve to the XAMPP versions inside that terminal.
    """
    quoted = shlex.quote(cwd)
    if command:
        shell_cmd = (f"cd {quoted} && {command}; "
                     "exec \"${SHELL:-sh}\"")
    else:
        shell_cmd = f"cd {quoted} && exec \"${{SHELL:-sh}}\""

    env = dict(os.environ)
    env["PATH"] = (os.path.join(XAMPP_ROOT, "bin") + os.pathsep
                   + env.get("PATH", ""))

    candidates = []
    env_terminal = os.environ.get("TERMINAL")
    if env_terminal and not command:
        candidates.append([env_terminal, "--working-directory", cwd])
    candidates.extend([
        ["kitty", "--directory", cwd, "sh", "-c", shell_cmd],
        ["alacritty", "--working-directory", cwd,
         "-e", "sh", "-c", shell_cmd],
        ["foot", "--working-directory", cwd, "sh", "-c", shell_cmd],
        ["gnome-terminal", "--working-directory", cwd,
         "--", "sh", "-c", shell_cmd],
        ["konsole", "--workdir", cwd, "-e", "sh", "-c", shell_cmd],
        ["xfce4-terminal", "--working-directory", cwd,
         "-e", f"sh -c {shlex.quote(shell_cmd)}"],
        ["x-terminal-emulator", "-e", "sh", "-c", shell_cmd],
        ["xterm", "-e", "sh", "-c", shell_cmd],
    ])
    for candidate in candidates:
        if shutil.which(candidate[0]):
            try:
                subprocess.Popen(
                    candidate, stdout=DEVNULL, stderr=DEVNULL,
                    env=env, start_new_session=True,
                )
                return True
            except OSError:
                continue
    return False


def load_icon(size):
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            ICON_PATH, size, size, True)
    except GLib.Error:
        return None
    return Gtk.Image.new_from_pixbuf(pixbuf)


def asset_icon(name, theme="light", size=20):
    """Load one of the small line icons shipped with the panel."""
    for candidate_theme in (theme, "light", "dark"):
        path = os.path.join(
            APP_DIR, "assets", "icons", candidate_theme, name + ".svg")
        if os.path.isfile(path):
            try:
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    path, size, size, True)
            except GLib.Error:
                continue
    return None


# ---------------------------------------------------------------------------
# module model
# ---------------------------------------------------------------------------

@dataclass
class Module:
    key: str
    name: str
    markers: tuple
    ports: tuple
    start_cmd: str
    stop_cmd: str
    admin: str | None
    config: str | None
    logs: tuple


def build_modules():
    root = XAMPP_ROOT
    return [
        Module(
            "apache", "Apache",
            (os.path.join(root, "bin", "httpd"),),
            (80, 443),
            "startapache", "stopapache",
            "http://127.0.0.1/",
            os.path.join(root, "etc", "httpd.conf"),
            (
                os.path.join(root, "logs", "error_log"),
                os.path.join(root, "logs", "access_log"),
            ),
        ),
        Module(
            "mysql", "MySQL",
            (
                os.path.join(root, "sbin", "mariadbd"),
                os.path.join(root, "sbin", "mysqld"),
            ),
            (3306,),
            "startmysql", "stopmysql",
            "http://127.0.0.1/phpmyadmin/",
            os.path.join(root, "etc", "my.cnf"),
            (os.path.join(root, "var", "mysql", "*.err"),),
        ),
        Module(
            "proftpd", "ProFTPD",
            # ProFTPD rewrites its argv to "proftpd: (accepting connections)",
            # so the full path disappears from the command line.
            (os.path.join(root, "sbin", "proftpd"), "proftpd: ("),
            (21,),
            "startftp", "stopftp",
            None,
            os.path.join(root, "etc", "proftpd.conf"),
            (
                os.path.join(root, "logs", "proftpd.log"),
                os.path.join(root, "var", "proftpd", "start.err"),
            ),
        ),
    ]


MODULES = build_modules()


def module_log_paths(module):
    paths = []
    for pattern in module.logs:
        if any(char in pattern for char in "*?["):
            paths.extend(sorted(
                glob.glob(pattern), key=os.path.getmtime, reverse=True))
        else:
            paths.append(pattern)
    return paths


# ---------------------------------------------------------------------------
# theme
# ---------------------------------------------------------------------------

PALETTES = {
    "light": {
        "bg": "#f1f5fa", "panel": "#fcfeff", "panel2": "#ecf1f7",
        "ink": "#172232", "ink2": "#4e5969",
        "line": "rgba(23, 34, 50, 0.13)", "line_strong": "rgba(23, 34, 50, 0.26)",
        "accent": "#085dc7", "accent_hover": "#0a52ac",
        "accent_soft": "#e6eefb", "on_accent": "#ffffff",
        "ok": "#006b39", "bad": "#b32322",
        "switch_off": "#e8edf3", "slider_off": "#4e5969",
        "con_bg": "#121d2d", "con_ink": "#e0e5ed",
        "con_dim": "#99a6b8", "con_ok": "#6ad895", "con_bad": "#ff958a",
        "flash_ok": "#e2f2e9", "flash_err": "#fbe7e5",
        "row_hover": "#f5f8fc",
    },
    "dark": {
        "bg": "#0e141d", "panel": "#19212c", "panel2": "#232d3c",
        "ink": "#e7ebf2", "ink2": "#abb5c5",
        "line": "rgba(231, 235, 242, 0.11)", "line_strong": "rgba(231, 235, 242, 0.22)",
        "accent": "#76acfc", "accent_hover": "#8fbcfd",
        "accent_soft": "#1d2a3c", "on_accent": "#0e141d",
        "ok": "#6cd092", "bad": "#ff958a",
        "switch_off": "#232d3c", "slider_off": "#abb5c5",
        "con_bg": "#060b14", "con_ink": "#e0e5ed",
        "con_dim": "#8b97a8", "con_ok": "#6cd092", "con_bad": "#ff958a",
        "flash_ok": "#1b3327", "flash_err": "#3a2222",
        "row_hover": "#1f2834",
    },
}

CSS_TEMPLATE = Template("""
* {
    font-family: "IBM Plex Sans", "Noto Sans", "Segoe UI", sans-serif;
    font-size: 10.5pt;
    -gtk-icon-shadow: none;
}

window, window.background, .background {
    background-color: $bg;
    color: $ink;
}

headerbar {
    background-color: $bg;
    background-image: none;
    border-bottom: 1px solid $line;
    box-shadow: none;
    min-height: 44px;
    padding: 0 6px;
}
headerbar label.titletext {
    font-size: 10.5pt;
    font-weight: 600;
    color: $ink;
}
headerbar button.winbtn {
    background: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    min-width: 42px;
    min-height: 30px;
    padding: 0;
    margin: 0 1px;
    border-radius: 4px;
    color: $ink;
    font-size: 10pt;
}
headerbar button.winbtn:hover { background-color: $panel2; }
headerbar button.winbtn:active { background-color: $line; }
headerbar button.winbtn.closebtn:hover { background-color: #c42b1c; }
headerbar button.winbtn.closebtn:hover label { color: #ffffff; }

viewport, scrolledwindow, scrolledwindow viewport {
    background-color: transparent;
}

frame.panel, box.panel {
    background-color: $panel;
    border: 1px solid $line;
    border-radius: 16px;
    box-shadow: 0 2px 6px rgba(23, 34, 50, 0.06);
}
frame.panel > border { border: none; }
box.panel.tools {
    padding: 6px;
    border-radius: 14px;
}

/* -- typography --------------------------------------------------------- */

label.greeting {
    font-size: 9.5pt;
    color: $ink2;
}
label.page-title {
    font-size: 17pt;
    font-weight: 600;
    color: $ink;
}
label.summary {
    font-size: 10pt;
    color: $ink2;
}
label.summary-strong {
    font-size: 10pt;
    font-weight: 600;
    color: $ink;
}
label.summary-up {
    font-size: 10pt;
    color: $ink2;
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    margin-left: 8px;
}
label.h2 {
    font-size: 11.25pt;
    font-weight: 600;
    color: $ink;
}
label.k {
    font-size: 9pt;
    color: $ink2;
}
label.v {
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.5pt;
    font-weight: 500;
    color: $ink;
}
label.v.muted { color: $ink2; }
label.version {
    font-size: 9.75pt;
    color: $ink2;
}
box.foot {
    border-top: 1px solid $line;
    padding-top: 10px;
}
label.svc-name {
    font-size: 13pt;
    font-weight: 600;
    color: $ink;
}
label.svc-state {
    font-size: 9.5pt;
    font-weight: 500;
    color: $ink2;
}
label.svc-state.running { color: $ok; }
label.svc-state.busy { color: $accent; }
label.svc-state.error { color: $bad; }
label.state-glyph {
    font-size: 9pt;
    color: $ink2;
}
label.state-glyph.running { color: $ok; }
label.state-glyph.busy { color: $accent; }
label.state-glyph.error { color: $bad; }
label.summary-glyph {
    font-size: 9pt;
    color: $ink2;
}
label.summary-glyph.running { color: $ok; }
label.summary-glyph.partial { color: $ink2; }

/* -- buttons ------------------------------------------------------------ */

button.btn {
    background-image: none;
    background-color: $panel;
    border: 1px solid $line_strong;
    border-radius: 9px;
    min-height: 36px;
    padding: 0 15px;
    color: $ink;
    font-weight: 500;
    box-shadow: none;
    text-shadow: none;
    transition: background-color 140ms ease, border-color 140ms ease;
}
button.btn:hover { background-color: $panel2; }
button.btn:active { background-color: $panel2; }
button.btn.primary {
    background-color: $accent;
    border-color: $accent;
    color: $on_accent;
    font-weight: 600;
}
button.btn.primary:hover { background-color: $accent_hover; border-color: $accent_hover; }
button.btn:disabled {
    background-color: $panel2;
    border-color: $line;
    color: $ink2;
}
button.btn.sm {
    min-height: 30px;
    padding: 0 12px;
    font-size: 9.75pt;
}
button.btn.icon {
    min-width: 36px;
    min-height: 36px;
    padding: 0;
    font-size: 12pt;
}
button.btn.lg {
    min-height: 38px;
    padding: 0 22px;
    font-size: 11.25pt;
}
button.btn.ghost {
    background-color: transparent;
    border-color: transparent;
    color: $accent;
    padding: 0 8px;
    min-height: 30px;
    font-size: 9.75pt;
}
button.btn.ghost:hover { background-color: $accent_soft; }

button.tool {
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 8px;
    min-height: 46px;
    padding: 0 13px;
    color: $ink;
    box-shadow: none;
    transition: background-color 140ms ease;
}
button.tool:hover { background-color: $panel2; }
button.tool:active { background-color: $line; }
image.toolicon { color: $accent; -gtk-icon-style: symbolic; }
label.tool { font-size: 10.5pt; }

button.footlink {
    background-color: transparent;
    background-image: none;
    border-color: transparent;
    color: $accent;
    min-height: 28px;
    padding: 0 8px;
    font-size: 9.75pt;
    transition: background-color 140ms ease;
}
button.footlink:hover { background-color: $accent_soft; }

/* -- services ----------------------------------------------------------- */

eventbox.svcrow {
    background-color: transparent;
    border-radius: 0;
    transition: background-color 700ms ease;
}
eventbox.svcrow:hover { background-color: $row_hover; }
eventbox.svcrow.flash-ok { background-color: $flash_ok; }
eventbox.svcrow.flash-err { background-color: $flash_err; }

switch {
    background-color: $switch_off;
    border: 1px solid $line_strong;
    border-radius: 13px;
    min-width: 46px;
    min-height: 26px;
    transition: background-color 180ms ease, border-color 180ms ease;
}
switch:checked {
    background-color: $accent;
    border-color: $accent;
}
switch slider {
    background-color: $slider_off;
    border: 1px solid transparent;
    border-radius: 10px;
    min-width: 18px;
    min-height: 18px;
    margin: 2px;
}
switch:checked slider {
    background-color: $on_accent;
}

/* -- console ------------------------------------------------------------ */

textview.console, textview.console text {
    background-color: transparent;
    color: $con_ink;
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.75pt;
}
scrolledwindow.console-scroll {
    background-color: $con_bg;
    border: 1px solid $line;
    border-radius: 14px;
    box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.25);
}
frame.peekbar, eventbox.peekbar {
    background-color: $con_bg;
    border: 1px solid $line;
    border-radius: 10px;
}
label.peek {
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.75pt;
    color: $con_ink;
}
label.peek-dim { color: $con_dim; }

/* -- misc --------------------------------------------------------------- */

separator.hairline {
    background-color: $line;
    min-height: 1px;
}

popover.background, popover {
    background-color: transparent;
    border: none;
    box-shadow: none;
}
popover > contents {
    background-color: $panel;
    border: 1px solid $line_strong;
    border-radius: 10px;
    padding: 4px;
}
button.menu-item {
    background-color: transparent;
    border-color: transparent;
    color: $ink;
    padding: 7px 12px;
    min-height: 30px;
    font-weight: 400;
}
button.menu-item:hover {
    background-color: $accent_soft;
    border-color: transparent;
}
""")

CSS = CSS_TEMPLATE.safe_substitute(PALETTES["light"])


def build_css(theme="light"):
    palette = PALETTES.get(theme, PALETTES["light"])
    return CSS_TEMPLATE.safe_substitute(palette)



# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

class ModuleRow:
    """One service row: name and state, live values, actions and a switch."""

    def __init__(self, module, theme="light"):
        self.module = module
        self.theme = theme
        self.running = False
        self.busy = False

        self.glyph = Gtk.Image()
        pixbuf = asset_icon("minus", theme, 16)
        if pixbuf is not None:
            self.glyph.set_from_pixbuf(pixbuf)
        self.glyph.get_style_context().add_class("state-glyph")
        self.spinner = Gtk.Spinner()
        self.spinner.set_valign(Gtk.Align.CENTER)

        self.badge = Gtk.Stack()
        self.badge.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.badge.set_transition_duration(160)
        self.badge.add_named(self.glyph, "glyph")
        self.badge.add_named(self.spinner, "busy")
        self.badge.set_valign(Gtk.Align.CENTER)
        self.badge.set_size_request(16, -1)

        self.name = Gtk.Label(label=module.name, xalign=0)
        self.name.get_style_context().add_class("svc-name")

        self.state = Gtk.Label(label="Stopped", xalign=0)
        self.state.get_style_context().add_class("svc-state")

        statebox = Gtk.Box(spacing=6)
        statebox.set_valign(Gtk.Align.CENTER)
        statebox.pack_start(self.badge, False, False, 0)
        statebox.pack_start(self.state, False, False, 0)

        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        names.set_valign(Gtk.Align.CENTER)
        names.pack_start(self.name, False, False, 0)
        names.pack_start(statebox, False, False, 0)

        self.ports, self.ports_kv = self._kv("Ports")
        self.uptime, self.uptime_kv = self._kv("Uptime")
        self.pid, self.pid_kv = self._kv("PID")

        meta = Gtk.Box(spacing=18)
        meta.set_valign(Gtk.Align.CENTER)
        meta.pack_start(self.ports_kv, False, False, 0)
        meta.pack_start(self.uptime_kv, False, False, 0)
        meta.pack_start(self.pid_kv, False, False, 0)

        self.admin_btn = Gtk.Button()
        admin_box = Gtk.Box(spacing=6)
        admin_text = Gtk.Label(label="Admin")
        admin_box.pack_start(admin_text, False, False, 0)
        self.admin_image = Gtk.Image()
        pixbuf = asset_icon("external", theme, 14)
        if pixbuf is not None:
            self.admin_image.set_from_pixbuf(pixbuf)
        admin_box.pack_start(self.admin_image, False, False, 0)
        self.admin_btn.add(admin_box)
        self.admin_btn.get_style_context().add_class("btn")
        self.admin_btn.get_style_context().add_class("sm")
        self.admin_btn.get_style_context().add_class("trail")
        self.admin_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.admin_btn.set_focus_on_click(False)
        self.admin_btn.set_valign(Gtk.Align.CENTER)
        self.admin_btn.set_tooltip_text(
            f"Open {module.name} admin page" if module.admin
            else f"{module.name} has no admin page")
        self.admin_btn.set_sensitive(False)

        self.config_btn = self._link("Config")
        self.logs_btn = self._link("Logs")
        self.config_btn.set_tooltip_text(
            f"Edit {module.name} configuration")
        self.logs_btn.set_tooltip_text(f"Open {module.name} logs")

        actions = Gtk.Box(spacing=2)
        actions.set_valign(Gtk.Align.CENTER)
        actions.pack_start(self.admin_btn, False, False, 0)
        actions.pack_start(self.config_btn, False, False, 0)
        actions.pack_start(self.logs_btn, False, False, 0)

        self.switch = Gtk.Switch()
        self.switch.set_valign(Gtk.Align.CENTER)
        self.switch.set_tooltip_text(f"Start or stop {module.name}")

        inner = Gtk.Box(spacing=14)
        inner.set_margin_top(14)
        inner.set_margin_bottom(14)
        inner.set_margin_start(26)
        inner.set_margin_end(22)
        inner.pack_start(names, True, True, 0)
        inner.pack_start(meta, False, False, 0)
        inner.pack_start(actions, False, False, 0)
        inner.pack_start(self.switch, False, False, 0)

        self.box = Gtk.EventBox()
        self.box.get_style_context().add_class("svcrow")
        self.box.set_visible_window(True)
        self.box.add(inner)

        self._flash_source = None

    @staticmethod
    def _kv(title):
        key = Gtk.Label(label=title, xalign=1)
        key.get_style_context().add_class("k")
        value = Gtk.Label(label="\u2014", xalign=1)
        value.get_style_context().add_class("v")
        value.set_width_chars(6)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.pack_start(key, False, False, 0)
        box.pack_start(value, False, False, 0)
        return value, box

    @staticmethod
    def _link(label):
        button = Gtk.Button(label=label)
        button.get_style_context().add_class("btn")
        button.get_style_context().add_class("sm")
        button.get_style_context().add_class("ghost")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_valign(Gtk.Align.CENTER)
        return button

    # -- state -------------------------------------------------------------

    def set_state(self, running, ports, uptime, pid):
        self.running = running
        context = self.state.get_style_context()
        if running:
            context.add_class("running")
        else:
            context.remove_class("running")
        if not self.busy:
            self.state.set_text("Running" if running else "Stopped")
            self._set_glyph()
            self.badge.set_visible_child_name("glyph")

        self.ports.set_text(ports if running else "\u2014")
        self.uptime.set_text(uptime if running else "\u2014")
        self.pid.set_text(pid if running else "\u2014")

    def set_admin(self, enabled):
        self.admin_btn.set_sensitive(bool(self.module.admin) and enabled)

    def _set_glyph(self):
        pixbuf = asset_icon(
            "check" if self.running else "minus", self.theme, 16)
        if pixbuf is not None:
            self.glyph.set_from_pixbuf(pixbuf)

    def set_theme(self, theme):
        self.theme = theme
        self._set_glyph()
        pixbuf = asset_icon("external", theme, 14)
        if pixbuf is not None:
            self.admin_image.set_from_pixbuf(pixbuf)

    def set_busy(self, text):
        self.busy = True
        self.state.set_text(text)
        context = self.state.get_style_context()
        context.remove_class("running")
        context.add_class("busy")
        self.spinner.start()
        self.badge.set_visible_child_name("busy")
        self.switch.set_sensitive(False)
        self.admin_btn.set_sensitive(False)

    def clear_busy(self):
        if not self.busy:
            return
        self.busy = False
        self.spinner.stop()
        self.badge.set_visible_child_name("glyph")
        self.state.get_style_context().remove_class("busy")

    def flash(self, ok):
        context = self.box.get_style_context()
        good, bad = "flash-ok", "flash-err"
        context.remove_class(good)
        context.remove_class(bad)
        context.add_class(good if ok else bad)
        if self._flash_source is not None:
            GLib.source_remove(self._flash_source)

        def settle():
            context.remove_class(good)
            context.remove_class(bad)
            self._flash_source = None
            return False

        self._flash_source = GLib.timeout_add(950, settle)


# ---------------------------------------------------------------------------
# main window
# ---------------------------------------------------------------------------

class Panel(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(
            application=application,
            title=f"{APP_NAME} v{__version__}",
        )
        self.set_default_size(
            int_setting("window", "width", DEFAULT_WIDTH),
            int_setting("window", "height", DEFAULT_HEIGHT),
        )
        self.set_size_request(900, 620)
        self.version = xampp_version()
        self.busy = False
        self._syncing = False
        self.rows = {}
        self.previous = {}
        self.first_refresh = True
        self._last_open = {}
        self.theme = setting("general", "theme", "light")
        if self.theme not in PALETTES:
            self.theme = "light"
        self._css_provider = None
        self.console_collapsed = False
        self.tool_icons = []
        self.state_running = False
        self._page_margin = 44

        if os.path.exists(ICON_PATH):
            try:
                self.set_icon_from_file(ICON_PATH)
            except GLib.Error:
                pass

        self._apply_css()
        self._build()
        self.show_all()
        # Do not paint a focus rectangle until the keyboard is actually used.
        self.set_focus_visible(False)
        self._refresh(initial=True)
        GLib.timeout_add_seconds(2, self._tick)

        self.connect("key-press-event", self._on_key)
        self.connect("window-state-event", self._on_window_state)
        self.connect("size-allocate", self._on_size_allocate)
        self.connect("destroy", self._on_destroy)

    # -- chrome ------------------------------------------------------------

    def _build(self):
        self.set_titlebar(self._build_titlebar())

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=32)
        content.get_style_context().add_class("page")
        content.set_margin_start(self._page_margin)
        content.set_margin_end(self._page_margin)
        content.set_margin_top(20)
        content.set_margin_bottom(0)
        self.page = content
        content.pack_start(self._build_header(), False, False, 0)
        content.pack_start(self._build_modules(), False, False, 0)
        content.pack_start(self._build_tools(), False, False, 0)
        content.pack_start(self._build_console(), True, True, 0)
        content.pack_start(self._build_footer(), False, False, 0)
        scroller.add(content)
        outer.pack_start(scroller, True, True, 0)
        self.add(outer)

    def _build_header(self):
        box = Gtk.Box(spacing=16)
        box.set_margin_top(4)
        box.set_margin_bottom(2)

        icon = load_icon(48)
        if icon is not None:
            icon.set_valign(Gtk.Align.CENTER)
            box.pack_start(icon, False, False, 0)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        titles.set_valign(Gtk.Align.CENTER)

        greet = Gtk.Label(label=greeting_text(), xalign=0)
        greet.get_style_context().add_class("greeting")

        version_text = (
            f"XAMPP for Linux {self.version}" if self.version
            else "XAMPP for Linux")
        title = Gtk.Label(label=version_text, xalign=0)
        title.get_style_context().add_class("page-title")

        state = Gtk.Box(spacing=7)
        state.set_valign(Gtk.Align.CENTER)

        self.state_glyph = Gtk.Image()
        pixbuf = asset_icon("minus", self.theme, 16)
        if pixbuf is not None:
            self.state_glyph.set_from_pixbuf(pixbuf)
        self.state_glyph.get_style_context().add_class("summary-glyph")
        self.state_spinner = Gtk.Spinner()
        self.state_badge = Gtk.Stack()
        self.state_badge.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.state_badge.set_transition_duration(160)
        self.state_badge.add_named(self.state_glyph, "glyph")
        self.state_badge.add_named(self.state_spinner, "busy")
        self.state_badge.set_valign(Gtk.Align.CENTER)

        self.state_label = Gtk.Label(label="Checking\u2026", xalign=0)
        self.state_label.get_style_context().add_class("summary-strong")
        self.uptime_label = Gtk.Label(label="", xalign=0)
        self.uptime_label.get_style_context().add_class("summary-up")

        state.pack_start(self.state_badge, False, False, 0)
        state.pack_start(self.state_label, False, False, 0)
        state.pack_start(self.uptime_label, False, False, 0)

        titles.pack_start(greet, False, False, 0)
        titles.pack_start(title, False, False, 0)
        titles.pack_start(state, False, False, 0)
        box.pack_start(titles, True, True, 0)

        actions = Gtk.Box(spacing=8)
        actions.set_valign(Gtk.Align.CENTER)

        self.theme_btn = Gtk.Button()
        self.theme_image = Gtk.Image()
        pixbuf = asset_icon("moon", self.theme, 18)
        if pixbuf is not None:
            self.theme_image.set_from_pixbuf(pixbuf)
        self.theme_btn.set_image(self.theme_image)
        self.theme_btn.get_accessible().set_name("Toggle light or dark theme")
        self.theme_btn.get_style_context().add_class("btn")
        self.theme_btn.get_style_context().add_class("icon")
        self.theme_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.theme_btn.set_focus_on_click(False)
        self.theme_btn.connect("clicked", lambda *_: self._toggle_theme())

        refresh = Gtk.Button()
        refresh_image = Gtk.Image()
        pixbuf = asset_icon("refresh", self.theme, 18)
        if pixbuf is not None:
            refresh_image.set_from_pixbuf(pixbuf)
        self.refresh_image = refresh_image
        self.tool_icons.append((refresh_image, "refresh", 18))
        refresh.set_image(refresh_image)
        refresh.get_style_context().add_class("btn")
        refresh.get_style_context().add_class("icon")
        refresh.set_relief(Gtk.ReliefStyle.NONE)
        refresh.set_focus_on_click(False)
        refresh.set_tooltip_text("Refresh service status (F5)")
        refresh.get_accessible().set_name("Refresh service status")
        refresh.connect("clicked", lambda *_: self._refresh())

        self.stop_all_btn = Gtk.Button(label="Stop all")
        self.stop_all_btn.get_style_context().add_class("btn")
        self.stop_all_btn.get_style_context().add_class("lg")
        self.stop_all_btn.set_tooltip_text("Stop Apache, MySQL and ProFTPD")
        self.stop_all_btn.set_focus_on_click(False)
        self.stop_all_btn.connect("clicked", lambda *_: self._stop_all())

        self.start_all_btn = Gtk.Button(label="Start all")
        self.start_all_btn.get_style_context().add_class("btn")
        self.start_all_btn.get_style_context().add_class("lg")
        self.start_all_btn.get_style_context().add_class("primary")
        self.start_all_btn.set_tooltip_text(
            "Start Apache, MySQL and ProFTPD")
        self.start_all_btn.set_focus_on_click(False)
        self.start_all_btn.connect("clicked", lambda *_: self._start_all())

        actions.pack_start(self.theme_btn, False, False, 0)
        actions.pack_start(refresh, False, False, 0)
        actions.pack_start(self.stop_all_btn, False, False, 0)
        actions.pack_start(self.start_all_btn, False, False, 0)
        box.pack_end(actions, False, False, 0)
        self._update_theme_button()
        return box

    @staticmethod
    def _hairline():
        line = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        line.get_style_context().add_class("hairline")
        return line

    def _build_titlebar(self):
        header = Gtk.HeaderBar()
        header.set_show_close_button(False)
        header.set_decoration_layout("")
        header.set_title(APP_NAME)

        title_box = Gtk.Box(spacing=10)
        icon = load_icon(20)
        if icon is not None:
            title_box.pack_start(icon, False, False, 0)
        label = Gtk.Label(label=f"{APP_NAME} v{__version__}")
        label.get_style_context().add_class("titletext")
        title_box.pack_start(label, False, False, 0)
        header.set_custom_title(title_box)

        self.max_btn = self._win_button(
            "\u25a1", None, self._toggle_max, "Maximize")
        close_btn = self._win_button(
            "\u2715", "closebtn", self.close, "Close")
        min_btn = self._win_button(
            "\u2500", None, self.iconify, "Minimize")
        header.pack_end(close_btn)
        header.pack_end(self.max_btn)
        header.pack_end(min_btn)

        header.connect("button-press-event", self._on_header_press)
        return header

    @staticmethod
    def _win_button(glyph, css_class, callback, tip):
        button = Gtk.Button(label=glyph)
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_tooltip_text(tip)
        button.get_style_context().add_class("winbtn")
        if css_class:
            button.get_style_context().add_class(css_class)
        button.connect("clicked", lambda *_: callback())
        return button

    def _on_header_press(self, _widget, event):
        if (event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS
                and event.button == 1):
            self._toggle_max()
            return True
        return False

    def _toggle_max(self):
        if self.is_maximized():
            self.unmaximize()
        else:
            self.maximize()

    def _on_window_state(self, _widget, event):
        if event.changed_mask & Gdk.WindowState.MAXIMIZED:
            maximized = bool(event.new_window_state & Gdk.WindowState.MAXIMIZED)
            self.max_btn.set_label("\u2750" if maximized else "\u25a1")
            self.max_btn.set_tooltip_text(
                "Restore" if maximized else "Maximize")

    def _on_key(self, _widget, event):
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if event.keyval == Gdk.KEY_F5:
            self._refresh()
            return True
        if ctrl and event.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.close()
            return True
        if ctrl and event.keyval in (Gdk.KEY_l, Gdk.KEY_L):
            self._clear_log()
            return True
        return False

    def _on_size_allocate(self, _widget, allocation):
        base = max(20, min(44, allocation.width // 20))
        extra = max(0, allocation.width - 980)
        margin = base + extra // 2
        if margin == self._page_margin:
            return
        self._page_margin = margin
        self.page.set_margin_start(margin)
        self.page.set_margin_end(margin)

    def _on_destroy(self, _widget):
        width, height = self.get_size()
        if width <= 1 or height <= 1:
            return
        parser = load_settings()
        if not parser.has_section("window"):
            parser.add_section("window")
        parser.set("window", "width", str(width))
        parser.set("window", "height", str(height))
        if not parser.has_section("general"):
            parser.add_section("general")
        parser.set("general", "theme", self.theme)
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
                parser.write(handle)
        except OSError:
            pass

    def _build_modules(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Services", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.get_style_context().add_class("panel")

        for index, module in enumerate(MODULES):
            row = ModuleRow(module, self.theme)
            self.rows[module.key] = row

            if index:
                line = self._hairline()
                panel.pack_start(line, False, False, 0)

            panel.pack_start(row.box, False, False, 0)

            row.admin_btn.connect(
                "clicked", lambda _b, m=module: self._admin(m))
            row.config_btn.connect(
                "clicked", lambda _b, m=module: self._open_config(m))
            row.logs_btn.connect(
                "clicked", lambda _b, m=module: self._open_logs(m))
            row.switch.connect("state-set", self._on_switch, module)

        wrapper.pack_start(panel, False, False, 0)
        return wrapper

    def _build_tools(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Tools", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)
        head.pack_end(self._build_config_menu(), False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        panel = Gtk.Box(spacing=2)
        panel.set_homogeneous(True)
        panel.get_style_context().add_class("panel")
        panel.get_style_context().add_class("tools")

        specs = (
            ("Netstat", "netstat", self._show_netstat,
             "Show listening TCP ports"),
            ("Shell", "shell", self._open_shell,
             "Open a terminal with XAMPP's php and mysql tools on PATH"),
            ("MySQL", "mysql", self._open_mysql_console,
             "Open the XAMPP MySQL console as root"),
            ("phpMyAdmin", "phpmyadmin",
             lambda: self._open_web("http://127.0.0.1/phpmyadmin/"),
             "Open phpMyAdmin"),
            ("Explorer", "explorer",
             lambda: self._open_web("http://localhost/"),
             "Open your htdocs site in the browser (http://localhost/)"),
            ("Files", "files",
             lambda: self._open_dir(
                 os.path.join(XAMPP_ROOT, "htdocs")),
             "Open htdocs in the file manager to edit files"),
        )
        for label, icon, callback, tip in specs:
            panel.pack_start(
                self._tool_button(label, icon, callback, tip),
                True, True, 0)

        wrapper.pack_start(panel, False, False, 0)
        return wrapper

    def _tool_button(self, label, icon, callback, tip):
        button = Gtk.Button()
        button.get_style_context().add_class("tool")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_tooltip_text(tip)

        content = Gtk.Box(spacing=11)
        content.set_valign(Gtk.Align.CENTER)
        content.set_halign(Gtk.Align.START)
        image = self._asset_image(icon, 20)
        if image is not None:
            content.pack_start(image, False, False, 0)
        text = Gtk.Label(label=label)
        text.get_style_context().add_class("tool")
        content.pack_start(text, False, False, 0)
        # Gtk.Alignment keeps tile content flush left like the design.  It is
        # marked deprecated for GTK 4 portability, but still the correct tool
        # for a GTK 3 button child here.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            align = Gtk.Alignment.new(0.0, 0.5, 1.0, 0.0)
        align.add(content)
        button.add(align)
        button.connect("clicked", lambda *_: callback())
        return button

    def _build_console(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        wrapper.set_vexpand(True)

        head = Gtk.Box(spacing=6)
        heading = Gtk.Label(label="Console", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)

        self.clear_btn = Gtk.Button(label="Clear")
        self.clear_btn.get_style_context().add_class("btn")
        self.clear_btn.get_style_context().add_class("sm")
        self.clear_btn.get_style_context().add_class("ghost")
        self.clear_btn.get_style_context().add_class("quiet")
        self.clear_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.clear_btn.set_focus_on_click(False)
        self.clear_btn.set_tooltip_text("Clear the console (Ctrl+L)")
        self.clear_btn.connect("clicked", lambda *_: self._clear_log())
        head.pack_start(self.clear_btn, False, False, 0)

        self.collapse_btn = Gtk.Button()
        self.collapse_image = Gtk.Image()
        pixbuf = asset_icon("chevron-down", self.theme, 14)
        if pixbuf is not None:
            self.collapse_image.set_from_pixbuf(pixbuf)
        self.collapse_btn.set_image(self.collapse_image)
        self.collapse_btn.get_style_context().add_class("btn")
        self.collapse_btn.get_style_context().add_class("sm")
        self.collapse_btn.get_style_context().add_class("icon")
        self.collapse_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.collapse_btn.set_focus_on_click(False)
        self.collapse_btn.set_tooltip_text("Hide console output")
        self.collapse_btn.connect("clicked", lambda *_: self._toggle_console())

        self.copy_btn = Gtk.Button()
        copy_box = Gtk.Box(spacing=7)
        copy_box.set_valign(Gtk.Align.CENTER)
        copy_image = self._asset_image("copy", 14)
        if copy_image is not None:
            copy_box.pack_start(copy_image, False, False, 0)
        self.copy_label = Gtk.Label(label="Copy")
        copy_box.pack_start(self.copy_label, False, False, 0)
        self.copy_btn.add(copy_box)
        self.copy_btn.get_style_context().add_class("btn")
        self.copy_btn.get_style_context().add_class("sm")
        self.copy_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.copy_btn.set_focus_on_click(False)
        self.copy_btn.set_tooltip_text("Copy the console text")
        self.copy_btn.connect("clicked", lambda *_: self._copy_log())

        head.pack_end(self.collapse_btn, False, False, 0)
        head.pack_end(self.copy_btn, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        self.logview = Gtk.TextView()
        self.logview.set_editable(False)
        self.logview.set_cursor_visible(False)
        self.logview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.logview.set_left_margin(16)
        self.logview.set_right_margin(16)
        self.logview.set_top_margin(14)
        self.logview.set_bottom_margin(14)
        self.logview.get_style_context().add_class("console")
        self.logbuf = self.logview.get_buffer()
        self.log_tags = {}
        for name in ("ts", "ok", "err"):
            self.log_tags[name] = self.logbuf.create_tag(name)
        self._style_log_tags()
        self.logview.set_size_request(-1, 120)

        self.console_scroller = Gtk.ScrolledWindow()
        self.console_scroller.get_style_context().add_class("console-scroll")
        self.console_scroller.set_policy(
            Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.console_scroller.set_vexpand(True)
        self.console_scroller.set_size_request(-1, 178)
        self.console_scroller.add(self.logview)
        wrapper.pack_start(self.console_scroller, True, True, 0)

        self.peekbar = Gtk.EventBox()
        self.peekbar.get_style_context().add_class("peekbar")
        self.peekbar.set_visible_window(True)
        peek = Gtk.Box(spacing=10)
        peek.set_margin_start(16)
        peek.set_margin_end(16)
        peek.set_margin_top(10)
        peek.set_margin_bottom(10)
        self.peek_time = Gtk.Label(label="", xalign=0)
        self.peek_time.get_style_context().add_class("peek")
        self.peek_time.get_style_context().add_class("peek-dim")
        self.peek_text = Gtk.Label(label="No output yet", xalign=0)
        self.peek_text.get_style_context().add_class("peek")
        self.peek_text.set_ellipsize(3)
        peek.pack_start(self.peek_time, False, False, 0)
        peek.pack_start(self.peek_text, True, True, 0)
        self.peekbar.add(peek)
        self.peekbar.set_no_show_all(True)
        wrapper.pack_start(self.peekbar, False, False, 0)

        return wrapper

    def _build_footer(self):
        bar = Gtk.Box(spacing=6)
        bar.get_style_context().add_class("foot")
        bar.set_margin_top(0)
        bar.set_margin_bottom(10)

        version = Gtk.Label(label=f"Version {__version__}", xalign=0)
        version.get_style_context().add_class("version")
        bar.pack_start(version, False, False, 0)

        quit_btn = Gtk.Button(label="Quit")
        quit_btn.get_style_context().add_class("footlink")
        quit_btn.set_relief(Gtk.ReliefStyle.NONE)
        quit_btn.set_focus_on_click(False)
        quit_btn.set_tooltip_text("Close the control panel")
        quit_btn.connect("clicked", lambda *_: self.close())

        help_btn = Gtk.Button(label="Help")
        help_btn.get_style_context().add_class("footlink")
        help_btn.set_relief(Gtk.ReliefStyle.NONE)
        help_btn.set_focus_on_click(False)
        help_btn.set_tooltip_text("About this control panel")
        help_btn.connect("clicked", lambda *_: self._about())

        update_btn = Gtk.Button(label="Update")
        update_btn.get_style_context().add_class("footlink")
        update_btn.set_relief(Gtk.ReliefStyle.NONE)
        update_btn.set_focus_on_click(False)
        update_btn.set_tooltip_text(
            "Check for and install the latest version")
        update_btn.connect("clicked", lambda *_: self._open_updater())

        bar.pack_end(quit_btn, False, False, 0)
        bar.pack_end(help_btn, False, False, 0)
        bar.pack_end(update_btn, False, False, 0)
        return bar

    def _toggle_console(self):
        self.console_collapsed = not self.console_collapsed
        if self.console_collapsed:
            self._update_peek()
            self.console_scroller.hide()
            self.peekbar.show_all()
            self.collapse_btn.set_tooltip_text("Show console output")
            self.collapse_btn.get_accessible().set_name("Show console output")
        else:
            self.peekbar.hide()
            self.console_scroller.show()
            self.collapse_btn.set_tooltip_text("Hide console output")
            self.collapse_btn.get_accessible().set_name("Hide console output")
        self._update_collapse_icon()

    def _update_peek(self):
        text = self.logbuf.get_text(
            self.logbuf.get_start_iter(), self.logbuf.get_end_iter(), True)
        lines = text.rstrip("\n").splitlines()
        if not lines:
            self.peek_time.set_text("")
            self.peek_text.set_text("No output yet")
            return
        last = lines[-1]
        stamp = ""
        if last.startswith("["):
            end = last.find("]")
            if end > 0:
                stamp = last[1:end]
                last = last[end + 1:].strip()
        self.peek_time.set_text(stamp)
        self.peek_text.set_text(last)

    def _style_log_tags(self):
        if not hasattr(self, "log_tags"):
            return
        palette = PALETTES[self.theme]
        self.log_tags["ts"].set_property("foreground", palette["con_dim"])
        self.log_tags["ok"].set_property("foreground", palette["con_ok"])
        self.log_tags["err"].set_property("foreground", palette["con_bad"])

    def _asset_image(self, name, size):
        pixbuf = asset_icon(name, self.theme, size)
        if pixbuf is None:
            return None
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        self.tool_icons.append((image, name, size))
        return image

    def _refresh_tool_icons(self):
        for image, name, size in self.tool_icons:
            pixbuf = asset_icon(name, self.theme, size)
            if pixbuf is not None:
                image.set_from_pixbuf(pixbuf)
        self._update_collapse_icon()

    def _update_collapse_icon(self):
        name = "chevron-up" if self.console_collapsed else "chevron-down"
        pixbuf = asset_icon(name, self.theme, 14)
        if pixbuf is not None:
            self.collapse_image.set_from_pixbuf(pixbuf)

    def _update_state_glyph(self):
        pixbuf = asset_icon(
            "check" if self.state_running else "minus", self.theme, 16)
        if pixbuf is not None:
            self.state_glyph.set_from_pixbuf(pixbuf)

    def _update_theme_button(self):
        name = "sun" if self.theme == "dark" else "moon"
        pixbuf = asset_icon(name, self.theme, 18)
        if pixbuf is not None:
            self.theme_image.set_from_pixbuf(pixbuf)
        pixbuf = asset_icon("refresh", self.theme, 18)
        if pixbuf is not None:
            self.refresh_image.set_from_pixbuf(pixbuf)
        if self.theme == "dark":
            self.theme_btn.set_tooltip_text("Switch to light theme")
        else:
            self.theme_btn.set_tooltip_text("Switch to dark theme")

    def _toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self._apply_css()
        self._update_theme_button()
        self._refresh_tool_icons()
        for row in self.rows.values():
            row.set_theme(self.theme)
        self._update_state_glyph()
        parser = load_settings()
        if not parser.has_section("general"):
            parser.add_section("general")
        parser.set("general", "theme", self.theme)
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
                parser.write(handle)
        except OSError:
            pass

    def _build_config_menu(self):
        button = Gtk.MenuButton(label="Config  \u25be")
        button.get_style_context().add_class("btn")
        button.get_style_context().add_class("sm")
        button.get_style_context().add_class("trail")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_tooltip_text("Open configuration files")

        popover = Gtk.Popover.new(button)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_border_width(4)
        entries = [
            ("Apache \u2014 httpd.conf",
             os.path.join(XAMPP_ROOT, "etc", "httpd.conf")),
            ("PHP \u2014 php.ini",
             os.path.join(XAMPP_ROOT, "etc", "php.ini")),
            ("MySQL \u2014 my.cnf",
             os.path.join(XAMPP_ROOT, "etc", "my.cnf")),
            ("phpMyAdmin \u2014 config.inc.php",
             os.path.join(XAMPP_ROOT, "phpmyadmin", "config.inc.php")),
        ]
        for text, path in entries:
            item = Gtk.Button(label=text)
            item.get_style_context().add_class("menu-item")
            item.set_relief(Gtk.ReliefStyle.NONE)
            item.set_focus_on_click(False)
            item.connect(
                "clicked",
                lambda _b, p=path, pop=popover: (
                    pop.popdown(), self._open_file(p)))
            box.pack_start(item, False, False, 0)
        popover.add(box)
        button.set_popover(popover)
        return button

    # -- actions -----------------------------------------------------------

    def _apache_running(self):
        return bool(read_pids(MODULES[0].markers))

    def _start(self, module):
        if self._status(module)[0]:
            self._log(f"{module.name} is already running.", "ok")
            self._refresh()
            return
        self._run_async(
            f"Starting {module.name}",
            lambda: self._start_module(module),
            module=module,
        )

    def _on_switch(self, switch, _state, module):
        if self._syncing or self.busy:
            return False
        if switch.get_active():
            self._start(module)
        else:
            self._stop(module)
        return False

    @staticmethod
    def _start_module(module):
        # XAMPP's own MySQL check looks for a process named "mysqld" and does
        # not see MariaDB's "mariadbd", so calling startmysql twice starts a
        # second server that aborts and removes the PID file. Re-check right
        # before starting to close that race.
        if module.key == "mysql" and read_pids(module.markers):
            return True, "MySQL is already running."
        return sudo_run([XAMPP_CMD, module.start_cmd])

    def _stop(self, module):
        if module.key == "mysql":
            self._run_async("Stopping MySQL", self._stop_mysql, module=module)
        else:
            self._run_async(
                f"Stopping {module.name}",
                lambda: sudo_run([XAMPP_CMD, module.stop_cmd]),
                module=module,
            )

    def _stop_mysql(self):
        """Stop MySQL even when XAMPP's PID bookkeeping is stale."""
        output = []
        running = lambda: bool(read_pids(MODULES[1].markers))  # noqa: E731

        if os.access(MYSQL_STOP_HELPER, os.X_OK):
            ok, text = sudo_run([MYSQL_STOP_HELPER], timeout=120)
            output.append(text)
            if ok and not running():
                return True, "\n".join(filter(None, output))

        mysqladmin = os.path.join(XAMPP_ROOT, "bin", "mysqladmin")
        socket_path = mysql_socket()
        ok, text = run_user([
            mysqladmin, "--protocol=socket", "-u", "root",
            "-S", socket_path, "shutdown",
        ], timeout=60)
        output.append(text)
        if wait_for_exit(running):
            return True, "\n".join(filter(None, output))

        ok, text = sudo_run([XAMPP_CMD, "stopmysql"], timeout=120)
        output.append(text)
        if not running():
            return True, "\n".join(filter(None, output))

        password = ask_password(
            APP_NAME,
            "MySQL is still running. Enter the MySQL root password "
            "to shut it down:",
        )
        if password is not None:
            ok, text = run_user([
                mysqladmin, "--protocol=socket", "-u", "root",
                "-S", socket_path, "shutdown",
            ], timeout=60, password=password)
            output.append(text)
            if not running():
                return True, "\n".join(filter(None, output))

        return False, "\n".join(filter(None, output))

    def _start_all(self):
        steps = []
        for module in MODULES:
            if not self._status(module)[0]:
                steps.append((f"Starting {module.name}",
                              [XAMPP_CMD, module.start_cmd], module))
        if steps:
            self._run_sequence(steps)

    def _stop_all(self):
        steps = []
        for module in MODULES:
            if not self._status(module)[0]:
                continue
            if module.key == "mysql":
                steps.append(("Stopping MySQL", None, module))
            else:
                steps.append((f"Stopping {module.name}",
                              [XAMPP_CMD, module.stop_cmd], module))
        if steps:
            self._run_sequence(steps)

    def _set_busy(self, busy):
        self.busy = busy
        if not busy:
            for row in self.rows.values():
                row.clear_busy()
        self._refresh()

    def _mark_busy(self, module, text):
        row = self.rows.get(module.key)
        if row is not None:
            row.set_busy(text)

    def _run_async(self, label, worker, module=None):
        if self.busy:
            return
        self._set_busy(True)
        if module is not None:
            busy_text = ("Starting\u2026" if label.startswith("Starting")
                         else "Stopping\u2026")
            self._mark_busy(module, busy_text)
        self._log(f"{label}\u2026")

        def run():
            try:
                ok, output = worker()
            except Exception as exc:  # keep the UI alive on any failure
                ok, output = False, str(exc)
            GLib.idle_add(self._done, label, ok, output)

        threading.Thread(target=run, daemon=True).start()

    def _done(self, label, ok, output):
        self._log_output(output)
        self._log(f"{label}: {'done' if ok else 'failed'}",
                  "ok" if ok else "err")
        self._set_busy(False)
        self._refresh_soon()
        return False

    def _run_sequence(self, steps):
        if self.busy:
            return
        self._set_busy(True)

        def run():
            results = []
            for label, argv, module in steps:
                GLib.idle_add(self._log, f"{label}\u2026")
                GLib.idle_add(
                    self._mark_busy, module,
                    "Starting\u2026" if label.startswith("Starting")
                    else "Stopping\u2026")
                if argv is None:
                    ok, output = self._stop_mysql()
                else:
                    ok, output = sudo_run(argv)
                results.append((label, ok))
                if output:
                    for line in output.splitlines():
                        GLib.idle_add(self._log_output, line)
            GLib.idle_add(self._done_sequence, results)

        threading.Thread(target=run, daemon=True).start()

    def _done_sequence(self, results):
        failed = [label for label, ok in results if not ok]
        if failed:
            self._log("Finished with errors: " + ", ".join(failed), "err")
        else:
            self._log("All operations completed.", "ok")
        self._set_busy(False)
        self._refresh_soon()
        return False

    def _refresh_soon(self):
        GLib.timeout_add(700, self._delayed_refresh)
        GLib.timeout_add(2000, self._delayed_refresh)

    def _delayed_refresh(self):
        self._refresh()
        return False

    # -- status ------------------------------------------------------------

    def _tick(self):
        self._refresh()
        return True

    def _status(self, module):
        pids = read_pids(module.markers)
        return bool(pids), pids

    def _refresh(self, initial=False):
        running_count = 0
        longest_uptime = None
        self._syncing = True
        for key, row in self.rows.items():
            running, pids = self._status(row.module)
            if running:
                running_count += 1

            ports_text = ", ".join(str(port) for port in row.module.ports)
            uptime_text = "\u2014"
            pid_text = "\u2014"
            if running:
                if pids:
                    pid = primary_pid(pids)
                    if pid is not None:
                        pid_text = str(pid)
                        row.pid.set_tooltip_text(
                            "Processes: "
                            + ", ".join(str(item) for item in pids))
                    seconds = [pid_uptime(item) for item in pids]
                    seconds = [value for value in seconds
                               if value is not None]
                    if seconds:
                        longest = max(seconds)
                        longest_uptime = max(longest_uptime or 0, longest)
                        uptime_text = human_duration(longest)
            else:
                row.pid.set_tooltip_text(None)

            row.set_state(running, ports_text, uptime_text, pid_text)
            row.set_admin(running and not self.busy and not row.busy)
            row.switch.set_sensitive(not self.busy and not row.busy)
            if not row.busy and row.switch.get_active() != running:
                row.switch.set_active(running)

            changed = self.previous.get(key) != running
            if changed and not initial and key in self.previous:
                row.flash(running)
                if running:
                    self._log(f"{row.module.name} started.", "ok")
                else:
                    self._log(f"{row.module.name} stopped.", "err")
            self.previous[key] = running
        self._syncing = False

        total = len(self.rows)
        busy = self.busy or any(row.busy for row in self.rows.values())
        if busy:
            text = "Updating services\u2026"
        elif running_count == total:
            text = "All services running"
        elif running_count == 0:
            text = "All services stopped"
        else:
            text = f"{running_count} of {total} running"
        if self.state_label.get_text() != text:
            self.state_label.set_text(text)

        if running_count and longest_uptime:
            up_text = "Up " + human_duration(longest_uptime)
        else:
            up_text = ""
        if self.uptime_label.get_text() != up_text:
            self.uptime_label.set_text(up_text)

        if busy:
            self.state_spinner.start()
            self.state_badge.set_visible_child_name("busy")
        else:
            self.state_spinner.stop()
            self.state_badge.set_visible_child_name("glyph")
        self.state_running = running_count == total
        self._update_state_glyph()

        self.start_all_btn.set_sensitive(
            not self.busy and running_count < total)
        self.stop_all_btn.set_sensitive(
            not self.busy and running_count > 0)

        if initial or self.first_refresh:
            self.first_refresh = False
            self._log(f"{APP_NAME} ready.")
            for key, row in self.rows.items():
                running = self.previous.get(key, False)
                self._log(
                    f"  {row.module.name}: "
                    f"{'running' if running else 'stopped'}",
                    "ok" if running else "info")
            self._log("Flip a switch to start or stop a service.")

    # -- opening things ----------------------------------------------------

    def _debounced(self, key):
        now = time.monotonic()
        last = self._last_open.get(key, 0)
        if now - last < 0.8:
            return True
        self._last_open[key] = now
        return False

    def _open_dir(self, path):
        if self._debounced(("dir", path)):
            return
        if not os.path.isdir(path):
            self._log(f"Not found: {path}", "err")
        elif open_file_manager(path):
            self._log(f"Opened {path}")
        else:
            self._log("No file manager found.", "err")

    def _open_file(self, path):
        if self._debounced(("file", path)):
            return
        if os.path.exists(path):
            open_path(path)
            self._log(f"Opened {path}")
        else:
            self._log(f"File not found: {path}", "err")

    def _open_web(self, url):
        if self._debounced(("url", url)):
            return
        if not self._apache_running():
            self._log("Apache is not running \u2014 start it first.", "err")
            return
        open_url(url)
        self._log(f"Opened {url}")

    def _admin(self, module):
        if not module.admin:
            return
        if not self._apache_running():
            self._log("Apache is not running \u2014 start it first.", "err")
            return
        self._open_web(module.admin)

    def _open_chip(self, module):
        if module.admin:
            self._admin(module)
            return
        if not self._status(module)[0]:
            self._log(f"{module.name} is not running.", "err")
            return
        open_url("ftp://localhost/")
        self._log("Opened ftp://localhost/")

    def _open_config(self, module):
        if module.config:
            self._open_file(module.config)

    def _open_logs(self, module):
        if self._debounced(("logs", module.key)):
            return
        for path in module_log_paths(module):
            if os.path.isfile(path):
                open_path(path)
                self._log(f"Opened {path}")
                return
        self._log(f"No log file yet for {module.name}.", "err")
        self._open_dir(os.path.join(XAMPP_ROOT, "logs"))

    def _open_shell(self):
        if os.path.isdir(XAMPP_ROOT) and open_terminal(XAMPP_ROOT):
            self._log(f"Opened a terminal in {XAMPP_ROOT}")
        else:
            self._log("Could not find a terminal emulator.", "err")

    @staticmethod
    def _mysql_needs_password():
        client = os.path.join(XAMPP_ROOT, "bin", "mysql")
        defaults = os.path.join(XAMPP_ROOT, "etc", "my.cnf")
        try:
            probe = subprocess.run(
                [client, f"--defaults-file={defaults}", "-u", "root",
                 "-e", "SELECT 1"],
                stdout=DEVNULL, stderr=DEVNULL, timeout=4,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return probe.returncode != 0

    def _open_mysql_console(self):
        mysql = next((m for m in MODULES if m.key == "mysql"), None)
        if mysql is not None and not self._status(mysql)[0]:
            self._log("MySQL is not running \u2014 start it first.", "err")
            return
        command = mysql_console_command()
        if self._mysql_needs_password():
            command += " -p"
        if open_terminal(XAMPP_ROOT, command):
            self._log("Opened the MySQL console (XAMPP client, user root).")
        else:
            self._log("Could not find a terminal emulator.", "err")

    def _open_updater(self):
        updater = os.path.join(APP_DIR, "update.sh")
        if not os.path.isfile(updater):
            self._log("Updater not found \u2014 reinstall the panel.", "err")
            return
        if open_terminal(XAMPP_ROOT, shlex.quote(updater)):
            self._log("Opened the updater in a terminal.")
        else:
            self._log("Could not find a terminal emulator.", "err")

    def _show_netstat(self):
        tool = shutil.which("ss")
        command = [tool, "-tln"] if tool else ["netstat", "-tln"]
        try:
            output = subprocess.run(
                command, capture_output=True, text=True, timeout=5,
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            output = f"Could not read sockets: {exc}"

        dialog = Gtk.Dialog(
            title="Netstat \u2014 listening TCP ports",
            transient_for=self, modal=True)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.set_default_size(620, 380)
        dialog.set_border_width(10)
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_monospace(True)
        view.get_buffer().set_text(output.strip() or "No listening sockets.")
        scroller = Gtk.ScrolledWindow()
        scroller.add(view)
        dialog.get_content_area().pack_start(scroller, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def _about(self):
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name(APP_NAME)
        dialog.set_version(__version__)
        dialog.set_comments(
            "A Windows-style control panel for XAMPP for Linux.\n\n"
            "Start and stop Apache, MySQL and ProFTPD, open their logs and "
            "configuration files, and jump straight to localhost, "
            "phpMyAdmin or your htdocs folder.\n\n"
            "Backend: "
            + (f"XAMPP for Linux {self.version}" if self.version
               else XAMPP_ROOT)
            + "\nShortcuts: F5 refresh \u00b7 Ctrl+L clear \u00b7 Ctrl+Q quit"
        )
        dialog.set_website(
            "https://github.com/Shahisha1/xampp-control-panel")
        dialog.set_website_label("Project on GitHub")
        dialog.set_license_type(Gtk.License.MIT_X11)
        if os.path.exists(ICON_PATH):
            try:
                dialog.set_logo(GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    ICON_PATH, 96, 96, True))
            except GLib.Error:
                pass
        dialog.run()
        dialog.destroy()

    # -- console -----------------------------------------------------------

    def _log(self, message, kind="info"):
        timestamp = time.strftime("%H:%M:%S")
        end = self.logbuf.get_end_iter()
        self.logbuf.insert_with_tags_by_name(end, f"[{timestamp}] ", "ts")
        if kind in ("ok", "err"):
            self.logbuf.insert_with_tags_by_name(
                self.logbuf.get_end_iter(), message + "\n", kind)
        else:
            self.logbuf.insert(self.logbuf.get_end_iter(), message + "\n")
        if not self.console_collapsed:
            self.logview.scroll_to_iter(
                self.logbuf.get_end_iter(), 0.0, False, 0, 0)
        has_text = self.logbuf.get_char_count() > 0
        self.copy_btn.set_sensitive(has_text)
        self.clear_btn.set_sensitive(has_text)
        if self.console_collapsed:
            self._update_peek()

    def _log_output(self, text):
        if not text:
            return
        for line in text.splitlines():
            lowered = line.lower()
            if any(word in lowered for word in (
                    "fail", "error", "denied", "not running")):
                kind = "err"
            elif any(word in lowered for word in (
                    "ok.", "done", "started", "running")):
                kind = "ok"
            else:
                kind = "info"
            self._log("   " + line, kind)

    def _clear_log(self):
        self.logbuf.set_text("")
        self.copy_btn.set_sensitive(False)
        self.clear_btn.set_sensitive(False)
        if self.console_collapsed:
            self._update_peek()

    def _copy_log(self):
        start = self.logbuf.get_start_iter()
        end = self.logbuf.get_end_iter()
        text = self.logbuf.get_text(start, end, True)
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.copy_label.set_text("Copied")
        GLib.timeout_add(1600, self._reset_copy_label)
        self._log("Console copied to clipboard.")

    def _reset_copy_label(self):
        self.copy_label.set_text("Copy")
        return False

    def _apply_css(self):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", False)
        screen = Gdk.Screen.get_default()
        if self._css_provider is None:
            self._css_provider = Gtk.CssProvider()
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen, self._css_provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._css_provider.load_from_data(
            build_css(self.theme).encode("utf-8"))
        if screen is not None:
            Gtk.StyleContext.reset_widgets(screen)
        self._style_log_tags()


# ---------------------------------------------------------------------------
# application
# ---------------------------------------------------------------------------

class Application(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )

    def do_activate(self):
        window = self.props.active_window
        if window is None:
            window = Panel(self)
        window.present()


def main():
    if "--version" in sys.argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--help" in sys.argv or "-h" in sys.argv:
        print(
            f"{APP_NAME} {__version__}\n\n"
            "A Windows-style control panel for XAMPP for Linux.\n\n"
            "Usage: xampp-control-panel [--version]\n\n"
            "Set XAMPP_ROOT to point at a non-default XAMPP installation.\n"
        )
        return 0

    GLib.set_prgname("xampp-control-panel")
    GLib.set_application_name(APP_NAME)
    if os.path.exists(ICON_PATH):
        try:
            Gtk.Window.set_default_icon_from_file(ICON_PATH)
        except GLib.Error:
            pass
    app = Application()
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
