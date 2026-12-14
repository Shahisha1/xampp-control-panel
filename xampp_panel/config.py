"""Names, paths and defaults shared by the whole application."""

import os
import subprocess

APP_NAME = "XAMPP Control Panel"
APP_ID = "io.github.shahisha1.XamppControlPanel"

# The package sits next to the launcher, so its parent is the app
# directory that also holds assets/, update.sh and askpass.sh.
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(PACKAGE_DIR)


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
