"""Application object and the command line entry point."""

import os
import sys

from . import __version__
from .config import APP_ID, APP_NAME, ICON_PATH
from .gtk import Gio, GLib, Gtk
from .window import Panel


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
