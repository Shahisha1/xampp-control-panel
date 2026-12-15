"""Application object and the command line entry point."""

import os
import sys

from . import __version__, updates
from .config import APP_ID, APP_NAME, ICON_PATH
from .gtk import Gio, GLib, Gtk
from .modules import MODULES
from .privileged import sudo_run
from .system import (
    XAMPP_CMD, human_duration, pid_uptime, primary_pid, read_pids,
)
from .window import Panel

ALIASES = {
    "apache": "apache",
    "httpd": "apache",
    "mysql": "mysql",
    "mariadb": "mysql",
    "proftpd": "proftpd",
    "ftp": "proftpd",
    "all": "all",
}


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


# -- command line ----------------------------------------------------------

def select_modules(names):
    """Map service names to modules; raise ValueError for unknown ones."""
    if not names:
        return list(MODULES)
    selected = []
    unknown = []
    for name in names:
        key = ALIASES.get(name.strip().lower())
        module = next((item for item in MODULES if item.key == key), None)
        if key == "all":
            selected = list(MODULES)
        elif module is None:
            unknown.append(name)
        elif module not in selected:
            selected.append(module)
    if unknown:
        raise ValueError(
            "Unknown service: " + ", ".join(unknown)
            + ". Use apache, mysql, proftpd or all.")
    return selected


def cli_status():
    """Print one line per service; exit 0 when all of them are running."""
    everything = True
    for module in MODULES:
        pids = read_pids(module.markers)
        if not pids:
            everything = False
            print(f"{module.name:<8}  stopped")
            continue
        pid = primary_pid(pids)
        details = [f"pid {pid}" if pid is not None else ""]
        seconds = pid_uptime(pid) if pid is not None else None
        if seconds is not None:
            details.append("up " + human_duration(seconds))
        print(f"{module.name:<8}  running  " + "  ".join(
            part for part in details if part))
    return 0 if everything else 1


def cli_action(command, names):
    try:
        modules = select_modules(names)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    failed = 0
    for module in modules:
        running = bool(read_pids(module.markers))
        if command == "start" and running:
            print(f"{module.name}: already running")
            continue
        if command == "stop" and not running:
            print(f"{module.name}: already stopped")
            continue
        action = module.start_cmd if command == "start" else module.stop_cmd
        ok, output = sudo_run([XAMPP_CMD, action])
        for line in (output or "").splitlines():
            print(f"  {line}")
        if ok:
            print(f"{module.name}: {'started' if command == 'start' else 'stopped'}")
        else:
            failed += 1
            print(f"{module.name}: failed to {command}", file=sys.stderr)
    return 1 if failed else 0


def cli_check_updates():
    """Report release status without opening a window."""
    info = updates.check_for_update()
    if info is None:
        print("Could not reach GitHub. Check your connection.")
        return 2
    if info.get("newer"):
        print(f"Update available: {info['current']} -> {info['version']}")
        return 1
    print(f"Up to date ({info['current']}).")
    return 0


def print_help():
    print(
        f"{APP_NAME} {__version__}\n\n"
        "A Windows-style control panel for XAMPP for Linux.\n\n"
        "Usage:\n"
        "  xampp-control-panel                 open the window\n"
        "  xampp-control-panel status          print the service states\n"
        "  xampp-control-panel start [SERVICE] start all or one service\n"
        "  xampp-control-panel stop [SERVICE]  stop all or one service\n"
        "  xampp-control-panel --check-updates look for a newer release\n"
        "  xampp-control-panel --version       print the version\n\n"
        "SERVICE is apache, mysql, proftpd or all.\n\n"
        "Set XAMPP_ROOT to point at a non-default XAMPP installation."
    )


def main():
    args = sys.argv[1:]
    if "--version" in args:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--help" in args or "-h" in args:
        print_help()
        return 0
    if "--check-updates" in args:
        return cli_check_updates()
    if args and args[0] in ("status", "start", "stop"):
        if args[0] == "status":
            return cli_status()
        return cli_action(args[0], args[1:])

    GLib.set_prgname("xampp-control-panel")
    GLib.set_application_name(APP_NAME)
    if os.path.exists(ICON_PATH):
        try:
            Gtk.Window.set_default_icon_from_file(ICON_PATH)
        except GLib.Error:
            pass
    app = Application()
    return app.run(sys.argv)
