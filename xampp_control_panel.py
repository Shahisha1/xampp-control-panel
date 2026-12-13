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
import time
from dataclasses import dataclass

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

__version__ = "1.2.1"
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

DEFAULT_WIDTH = 1040
DEFAULT_HEIGHT = 730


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

CSS = """
* {
    font-family: "Noto Sans", "Segoe UI", "Liberation Sans", sans-serif;
    font-size: 10pt;
    -gtk-icon-shadow: none;
}

window, window.background, .background {
    background-color: #f3f3f3;
    color: #1b1b1b;
}

headerbar {
    background-color: #f3f3f3;
    background-image: none;
    border-bottom: 1px solid #e1e1e1;
    box-shadow: none;
    min-height: 46px;
    padding: 0 6px;
}
headerbar label.titletext {
    font-size: 10.5pt;
    font-weight: 600;
    color: #1b1b1b;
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
    color: #1b1b1b;
    font-size: 10pt;
}
headerbar button.winbtn:hover { background-color: #e8e8e8; }
headerbar button.winbtn:active { background-color: #dcdcdc; }
headerbar button.winbtn.closebtn:hover { background-color: #c42b1c; }
headerbar button.winbtn.closebtn:hover label { color: #ffffff; }

viewport, scrolledwindow, scrolledwindow viewport {
    background-color: transparent;
}

frame.card {
    background-color: #ffffff;
    border: 1px solid #e4e4e4;
    border-radius: 8px;
}
frame.card > border { border: none; }

label.app-title {
    font-size: 14.5pt;
    font-weight: 700;
    color: #1b1b1b;
}
label.app-sub {
    font-size: 9.5pt;
    color: #6a6a6a;
}
label.pill {
    background-color: #eef4fb;
    color: #005fb8;
    border-radius: 11px;
    padding: 4px 13px;
    font-size: 9pt;
    font-weight: 600;
}
label.h1 {
    font-size: 12pt;
    font-weight: 700;
    color: #1b1b1b;
}
label.colhead {
    font-size: 8pt;
    font-weight: 700;
    color: #7a7a7a;
}
label.modname {
    font-size: 10.5pt;
    font-weight: 700;
    color: #1b1b1b;
}
label.modname.running { color: #0f7b0f; }
label.modsub {
    font-size: 9pt;
    color: #7a7a7a;
}
label.modsub.running { color: #0f7b0f; }
label.dot {
    font-size: 13pt;
    color: #b6b6b6;
}
label.dot.running { color: #0f7b0f; }
label.colval {
    font-size: 9pt;
    color: #4a4a4a;
}
label.colval.mono {
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 8.5pt;
}

button {
    background-image: none;
    background-color: #fbfbfb;
    border: 1px solid #d6d6d6;
    border-radius: 4px;
    min-height: 30px;
    padding: 2px 14px;
    color: #1b1b1b;
    box-shadow: none;
    text-shadow: none;
    font-weight: 500;
}
button:hover { background-color: #f2f2f2; border-color: #c9c9c9; }
button:active { background-color: #e6e6e6; }
button:disabled {
    background-color: #f7f7f7;
    border-color: #ededed;
    color: #a6a6a6;
}
button.suggested-action {
    background-color: #0067c0;
    border-color: #0067c0;
    color: #ffffff;
    font-weight: 600;
}
button.suggested-action:hover {
    background-color: #1975c5;
    border-color: #1975c5;
}
button.suggested-action:active {
    background-color: #005ba4;
    border-color: #005ba4;
}
button.suggested-action:disabled,
button.compact.suggested-action:disabled {
    background-color: #f7f7f7;
    border-color: #ededed;
    color: #a6a6a6;
}
button.compact {
    min-height: 28px;
    padding: 1px 10px;
    font-size: 9pt;
}
button.flatlink {
    background-color: transparent;
    border-color: transparent;
    color: #005fb8;
    padding: 5px 9px;
    min-height: 30px;
}
button.flatlink:hover {
    background-color: #eaf2fb;
    border-color: transparent;
}
button.menu-item {
    background-color: transparent;
    border-color: transparent;
    color: #1b1b1b;
    padding: 7px 12px;
    min-height: 30px;
    font-weight: 400;
}
button.menu-item:hover {
    background-color: #eaf2fb;
    border-color: transparent;
}

separator {
    background-color: #ededed;
    min-height: 1px;
    min-width: 1px;
}

popover.background, popover {
    background-color: transparent;
    border: none;
    box-shadow: none;
}
popover > contents {
    background-color: #ffffff;
    border: 1px solid #e2e2e2;
    border-radius: 8px;
    padding: 4px;
}

textview.console, textview.console text {
    background-color: #fbfbfb;
    color: #262626;
    font-family: "DejaVu Sans Mono", monospace;
    font-size: 9pt;
}
scrolledwindow.console-scroll {
    border: 1px solid #e9e9e9;
    border-radius: 6px;
    background-color: #fbfbfb;
}
"""


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

class ModuleRow:
    def __init__(self, module):
        self.module = module

        self.dot = Gtk.Label(label="\u25cf")
        self.dot.get_style_context().add_class("dot")
        self.dot.set_valign(Gtk.Align.CENTER)
        self.dot.set_margin_end(2)

        self.name = Gtk.Label(label=module.name, xalign=0)
        self.name.get_style_context().add_class("modname")
        self.status = Gtk.Label(label="Stopped", xalign=0)
        self.status.get_style_context().add_class("modsub")

        self.pid = Gtk.Label(label="\u2014", xalign=1)
        self.pid.get_style_context().add_class("colval")
        self.pid.get_style_context().add_class("mono")
        self.pid.set_width_chars(9)
        self.pid.set_valign(Gtk.Align.CENTER)

        self.ports = Gtk.Label(
            label=", ".join(str(port) for port in module.ports), xalign=1)
        self.ports.get_style_context().add_class("colval")
        self.ports.set_width_chars(8)
        self.ports.set_valign(Gtk.Align.CENTER)

        self.start_btn = self._button("Start", "suggested-action")
        self.stop_btn = self._button("Stop")
        self.admin_btn = self._button("Admin")
        self.config_btn = self._button("Config")
        self.logs_btn = self._button("Logs")

        self.actions = Gtk.Box(spacing=6)
        self.actions.set_halign(Gtk.Align.END)
        self.actions.set_valign(Gtk.Align.CENTER)
        for button in (self.start_btn, self.stop_btn, self.admin_btn,
                       self.config_btn, self.logs_btn):
            self.actions.pack_start(button, False, False, 0)

        self.names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.names.set_valign(Gtk.Align.CENTER)
        self.names.pack_start(self.name, False, False, 0)
        self.names.pack_start(self.status, False, False, 0)

        if module.admin:
            self.admin_btn.set_tooltip_text(f"Open {module.admin}")
        else:
            self.admin_btn.set_tooltip_text(
                "No web interface for this module")
        self.start_btn.set_tooltip_text(f"Start {module.name}")
        self.stop_btn.set_tooltip_text(f"Stop {module.name}")
        self.config_btn.set_tooltip_text(f"Edit {module.name} configuration")
        self.logs_btn.set_tooltip_text(f"Open {module.name} logs")

    @staticmethod
    def _button(label, css_class=None):
        button = Gtk.Button(label=label)
        button.get_style_context().add_class("compact")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        if css_class:
            button.get_style_context().add_class(css_class)
        return button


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
        self.rows = {}
        self.previous = {}
        self.first_refresh = True
        self._last_open = {}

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
        self.connect("destroy", self._on_destroy)

    # -- chrome ------------------------------------------------------------

    def _build(self):
        self.set_titlebar(self._build_titlebar())

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        content.set_margin_start(18)
        content.set_margin_end(18)
        content.set_margin_top(16)
        content.set_margin_bottom(16)
        content.pack_start(self._build_hero(), False, False, 0)
        content.pack_start(self._build_modules(), False, False, 0)
        content.pack_start(self._build_console(), True, True, 0)
        content.pack_start(self._build_footer(), False, False, 0)
        scroller.add(content)
        outer.pack_start(scroller, True, True, 0)
        self.add(outer)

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
        button.set_can_focus(False)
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

    def _on_destroy(self, _widget):
        width, height = self.get_size()
        if width <= 1 or height <= 1:
            return
        parser = load_settings()
        if not parser.has_section("window"):
            parser.add_section("window")
        parser.set("window", "width", str(width))
        parser.set("window", "height", str(height))
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
                parser.write(handle)
        except OSError:
            pass

    # -- sections ----------------------------------------------------------

    def _build_hero(self):
        frame = Gtk.Frame()
        frame.get_style_context().add_class("card")
        frame.set_shadow_type(Gtk.ShadowType.NONE)
        box = Gtk.Box(spacing=16)
        box.set_border_width(16)
        frame.add(box)

        icon = load_icon(46)
        if icon is not None:
            icon.set_valign(Gtk.Align.CENTER)
            box.pack_start(icon, False, False, 0)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        titles.set_valign(Gtk.Align.CENTER)
        version_text = (
            f"XAMPP for Linux {self.version}" if self.version
            else "XAMPP for Linux")
        title = Gtk.Label(label=version_text, xalign=0)
        title.get_style_context().add_class("app-title")
        subtitle = Gtk.Label(
            label="Apache  \u00b7  MariaDB  \u00b7  PHP  \u00b7  "
                  "ProFTPD  \u00b7  localhost",
            xalign=0,
        )
        subtitle.get_style_context().add_class("app-sub")
        titles.pack_start(title, False, False, 0)
        titles.pack_start(subtitle, False, False, 0)
        box.pack_start(titles, True, True, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right.set_valign(Gtk.Align.CENTER)
        self.pill = Gtk.Label(label="0 of 3 running")
        self.pill.get_style_context().add_class("pill")
        self.pill.set_halign(Gtk.Align.END)
        version = Gtk.Label(
            label=f"Control Panel v{__version__}", xalign=1)
        version.get_style_context().add_class("app-sub")
        right.pack_start(self.pill, False, False, 0)
        right.pack_start(version, False, False, 0)
        box.pack_end(right, False, False, 0)
        return frame

    def _build_modules(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Modules", xalign=0)
        heading.get_style_context().add_class("h1")
        heading.set_valign(Gtk.Align.CENTER)
        head.pack_start(heading, False, False, 0)

        self.stop_all_btn = Gtk.Button(label="Stop All")
        self.stop_all_btn.connect("clicked", lambda *_: self._stop_all())
        self.start_all_btn = Gtk.Button(label="Start All")
        self.start_all_btn.get_style_context().add_class("suggested-action")
        self.start_all_btn.connect("clicked", lambda *_: self._start_all())
        refresh_btn = Gtk.Button(label="\u27f3")
        refresh_btn.set_tooltip_text("Refresh status (F5)")
        refresh_btn.set_relief(Gtk.ReliefStyle.NONE)
        refresh_btn.set_focus_on_click(False)
        refresh_btn.set_can_focus(False)
        refresh_btn.connect("clicked", lambda *_: self._refresh())
        head.pack_end(self.start_all_btn, False, False, 0)
        head.pack_end(self.stop_all_btn, False, False, 0)
        head.pack_end(refresh_btn, False, False, 0)

        wrapper.pack_start(head, False, False, 0)

        frame = Gtk.Frame()
        frame.get_style_context().add_class("card")
        frame.set_shadow_type(Gtk.ShadowType.NONE)
        grid = Gtk.Grid(column_spacing=14, row_spacing=0)
        grid.set_margin_start(16)
        grid.set_margin_end(16)
        grid.set_margin_top(10)
        grid.set_margin_bottom(10)
        frame.add(grid)

        # column headings
        heads = [
            (1, "Module", Gtk.Align.START),
            (2, "Actions", Gtk.Align.END),
            (3, "PID(s)", Gtk.Align.END),
            (4, "Port(s)", Gtk.Align.END),
        ]
        for column, text, align in heads:
            label = Gtk.Label(label=text, xalign=0)
            label.get_style_context().add_class("colhead")
            label.set_halign(align)
            grid.attach(label, column, 0, 1, 1)

        row_index = 1
        for module in MODULES:
            row = ModuleRow(module)
            self.rows[module.key] = row

            if row_index > 1:
                separator = Gtk.Separator(
                    orientation=Gtk.Orientation.HORIZONTAL)
                separator.set_margin_start(0)
                separator.set_margin_top(0)
                separator.set_margin_bottom(0)
                grid.attach(separator, 0, row_index, 5, 1)
                row_index += 1

            grid.attach(row.dot, 0, row_index, 1, 1)
            grid.attach(row.names, 1, row_index, 1, 1)
            grid.attach(row.actions, 2, row_index, 1, 1)
            grid.attach(row.pid, 3, row_index, 1, 1)
            grid.attach(row.ports, 4, row_index, 1, 1)
            row.dot.set_margin_top(11)
            row.dot.set_margin_bottom(11)
            row.names.set_margin_top(11)
            row.names.set_margin_bottom(11)
            row.actions.set_margin_top(9)
            row.actions.set_margin_bottom(9)

            row.start_btn.connect(
                "clicked", lambda _b, m=module: self._start(m))
            row.stop_btn.connect(
                "clicked", lambda _b, m=module: self._stop(m))
            row.admin_btn.connect(
                "clicked", lambda _b, m=module: self._admin(m))
            row.config_btn.connect(
                "clicked", lambda _b, m=module: self._open_config(m))
            row.logs_btn.connect(
                "clicked", lambda _b, m=module: self._open_logs(m))
            row_index += 1

        wrapper.pack_start(frame, False, False, 0)
        return wrapper

    def _build_console(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        wrapper.set_vexpand(True)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Console", xalign=0)
        heading.get_style_context().add_class("h1")
        head.pack_start(heading, False, False, 0)
        clear_btn = Gtk.Button(label="Clear")
        clear_btn.get_style_context().add_class("flatlink")
        clear_btn.set_tooltip_text("Clear the console (Ctrl+L)")
        clear_btn.connect("clicked", lambda *_: self._clear_log())
        head.pack_end(clear_btn, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        frame = Gtk.Frame()
        frame.get_style_context().add_class("card")
        frame.set_shadow_type(Gtk.ShadowType.NONE)
        frame.set_vexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_border_width(12)
        frame.add(box)

        self.logview = Gtk.TextView()
        self.logview.set_editable(False)
        self.logview.set_cursor_visible(False)
        self.logview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.logview.set_left_margin(6)
        self.logview.set_right_margin(6)
        self.logview.set_top_margin(6)
        self.logview.set_bottom_margin(6)
        self.logview.get_style_context().add_class("console")
        self.logbuf = self.logview.get_buffer()
        self.logbuf.create_tag("ts", foreground="#8a8a8a")
        self.logbuf.create_tag("ok", foreground="#0f7b0f")
        self.logbuf.create_tag("err", foreground="#c42b1c")
        self.logview.set_size_request(-1, 120)

        scroller = Gtk.ScrolledWindow()
        scroller.get_style_context().add_class("console-scroll")
        scroller.set_policy(
            Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.add(self.logview)
        box.pack_start(scroller, True, True, 0)

        wrapper.pack_start(frame, True, True, 0)
        return wrapper

    def _build_footer(self):
        bar = Gtk.Box(spacing=2)

        bar.pack_start(self._build_config_menu(), False, False, 0)
        for text, callback, tip in (
            ("Netstat", self._show_netstat, "Show listening TCP ports"),
            ("Shell", self._open_shell,
             "Open a terminal with XAMPP's php/mysql tools on PATH"),
            ("MySQL", self._open_mysql_console,
             "Open the XAMPP MySQL console as root"),
            ("Explorer", lambda: self._open_web(
                "http://localhost/"),
             "Open your htdocs site in the browser (http://localhost/)"),
            ("Files", lambda: self._open_dir(
                os.path.join(XAMPP_ROOT, "htdocs")),
             "Open htdocs in the file manager to edit files"),
            ("phpMyAdmin", lambda: self._open_web(
                "http://127.0.0.1/phpmyadmin/"), "Open phpMyAdmin"),
            ("Update", self._open_updater,
             "Check for and install the latest version"),
        ):
            button = Gtk.Button(label=text)
            button.get_style_context().add_class("flatlink")
            button.set_tooltip_text(tip)
            button.connect("clicked", lambda _b, cb=callback: cb())
            bar.pack_start(button, False, False, 0)

        help_btn = Gtk.Button(label="Help")
        help_btn.get_style_context().add_class("flatlink")
        help_btn.set_tooltip_text("About this control panel")
        help_btn.connect("clicked", lambda *_: self._about())
        bar.pack_end(help_btn, False, False, 0)
        return bar

    def _build_config_menu(self):
        button = Gtk.MenuButton(label="Config  \u25be")
        button.get_style_context().add_class("flatlink")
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
        )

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
            self._run_async("Stopping MySQL", self._stop_mysql)
        else:
            self._run_async(
                f"Stopping {module.name}",
                lambda: sudo_run([XAMPP_CMD, module.stop_cmd]),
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
                              [XAMPP_CMD, module.start_cmd]))
        if steps:
            self._run_sequence(steps)

    def _stop_all(self):
        steps = []
        for module in MODULES:
            if not self._status(module)[0]:
                continue
            if module.key == "mysql":
                steps.append(("Stopping MySQL", None))
            else:
                steps.append((f"Stopping {module.name}",
                              [XAMPP_CMD, module.stop_cmd]))
        if steps:
            self._run_sequence(steps)

    def _set_busy(self, busy):
        self.busy = busy
        self._refresh()

    def _run_async(self, label, worker):
        if self.busy:
            return
        self._set_busy(True)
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
            for label, argv in steps:
                GLib.idle_add(self._log, f"{label}\u2026")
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
        for key, row in self.rows.items():
            running, pids = self._status(row.module)
            if running:
                running_count += 1

            dot_ctx = row.dot.get_style_context()
            name_ctx = row.name.get_style_context()
            status_ctx = row.status.get_style_context()
            if running:
                dot_ctx.add_class("running")
                name_ctx.add_class("running")
                status_ctx.add_class("running")
                row.status.set_text("Running")
                if pids:
                    row.pid.set_text(str(primary_pid(pids)))
                    row.pid.set_tooltip_text(
                        "Processes: " + ", ".join(str(pid) for pid in pids))
                else:
                    row.pid.set_text("\u2014")
                    row.pid.set_tooltip_text(None)
            else:
                dot_ctx.remove_class("running")
                name_ctx.remove_class("running")
                status_ctx.remove_class("running")
                row.status.set_text("Stopped")
                row.pid.set_text("\u2014")
                row.pid.set_tooltip_text(None)

            row.start_btn.set_sensitive(not running and not self.busy)
            row.stop_btn.set_sensitive(running and not self.busy)
            row.admin_btn.set_sensitive(
                running and row.module.admin is not None)

            changed = self.previous.get(key) != running
            if changed and not initial and key in self.previous:
                if running:
                    self._log(f"{row.module.name} started.", "ok")
                else:
                    self._log(f"{row.module.name} stopped.", "err")
            self.previous[key] = running

        total = len(self.rows)
        self.pill.set_text(f"{running_count} of {total} running")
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
            self._log("Use Start / Stop to manage the services.")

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
        self.logview.scroll_to_iter(
            self.logbuf.get_end_iter(), 0.0, False, 0, 0)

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

    def _apply_css(self):
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-application-prefer-dark-theme", False)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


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
