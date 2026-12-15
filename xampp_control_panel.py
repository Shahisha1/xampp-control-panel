#!/usr/bin/env python3
"""XAMPP Control Panel - a Windows-style manager for XAMPP for Linux.

The application itself lives in the ``xampp_panel`` package next to this
file. This launcher keeps the command name, the installed path and the old
single-module API working.

Licensed under the MIT license. Not affiliated with Apache Friends.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from xampp_panel import __version__
from xampp_panel.app import Application, main
from xampp_panel.config import (
    APP_DIR, APP_ID, APP_NAME, ASKPASS, DEFAULT_HEIGHT, DEFAULT_WIDTH,
    DEVNULL, ICON_PATH, MYSQL_STOP_HELPER, PACKAGE_DIR, SETTINGS_DIR,
    SETTINGS_PATH,
)
from xampp_panel.icons import asset_icon, load_icon
from xampp_panel.launchers import (
    mysql_console_command, open_file_manager, open_path, open_terminal,
    open_url,
)
from xampp_panel.modules import (
    MODULES, Module, build_modules, module_log_paths,
)
from xampp_panel.privileged import ask_password, run_user, sudo_run
from xampp_panel.settings import (
    greeting_part, greeting_text, int_setting, load_settings, setting,
)
from xampp_panel.system import (
    XAMPP_CMD, XAMPP_ROOT, clean_output, detect_xampp_root, human_duration,
    mysql_socket, pid_uptime, port_open, primary_pid, read_pids,
    wait_for_exit, xampp_version,
)
from xampp_panel.theme import CSS, PALETTES, build_css
from xampp_panel.widgets import (
    ModuleRow, ToggleSwitch, layout_mode_for_width, page_margin_for_width,
)
from xampp_panel.window import Panel


if __name__ == "__main__":
    sys.exit(main())
