# XAMPP Control Panel for Linux

A native GTK 3 control panel for XAMPP on Linux. Start and stop Apache,
MySQL/MariaDB and ProFTPD, watch PIDs, ports and uptime, and open logs,
configs, phpMyAdmin and `htdocs`.

![XAMPP Control Panel screenshot](screenshots/panel.png)

It runs the real XAMPP binaries from `/opt/lampp` — no Wine — with a soft
neumorphic design in light and dark.

## Code layout

```text
project/
├── xampp_control_panel.py  # Launcher
└── xampp_panel/
    ├── __init__.py
    ├── app.py
    ├── config.py
    ├── icons.py
    ├── launchers.py
    ├── logs.py
    ├── logview.py
    ├── modules.py
    ├── privileged.py
    ├── settings.py
    ├── settings_dialog.py
    ├── system.py
    ├── theme.py
    ├── updates.py
    ├── widgets.py
    └── window.py            # Main window
```




## Features

- One switch per service, plus **Start all** and **Stop all**.
- Live status, uptime, PIDs and ports.
- Console with timestamps, Copy, Clear and a collapsed peek.
- **Admin**, **Config** and **Logs** for every service. Logs open in a viewer
  with search, follow mode and an option to use your editor.
- Tools: Netstat, Shell, MySQL console, phpMyAdmin, localhost and htdocs.
- A daily update check. A newer release shows an **Update now** notice; the
  updater validates, backs up, rolls back on failure and restarts the panel.
- Settings dialog for nickname, editor, theme, accent colour, console text
  size, XAMPP folder, updates and a **Repair service setup** button.
- A desktop notice when a service stops by itself.
- Remembers theme, accent, console size and window size. Shortcuts: `F5`
  refresh, `Ctrl+L` clear, `Ctrl+Q` quit.

## Requirements

- Linux with GTK 3 and PyGObject.
- XAMPP in `/opt/lampp` (override with `XAMPP_ROOT`).
- `sudo`; `zenity` and `acl` recommended.

```sh
sudo pacman -S python-gobject gtk3 zenity acl             # Arch / CachyOS
sudo apt install python3-gi gir1.2-gtk-3.0 zenity acl     # Debian / Ubuntu
sudo dnf install python3-gobject gtk3 zenity acl          # Fedora
```

Tested on CachyOS with XAMPP 8.5.13.

## Install

```sh
git clone https://github.com/Shahisha1/xampp-control-panel.git
cd xampp-control-panel
./install.sh
```

The installer copies the app, icons and fonts to `~/.local`, adds a menu entry,
and asks for your password once. That allows passwordless start and stop of only
the XAMPP services, and gives your user access to `htdocs`, the config files and
the logs.

Launch **XAMPP Control Panel** from your menu, or run:

```sh
xampp-control-panel
```

To skip the privileged step:

```sh
./install.sh --no-privileges
```

Service switches then ask for a password each time (requires `zenity`).

From a release archive, extract it and run `./install.sh` inside the folder.

## Use

Each row controls one service. The switch starts or stops it; **Admin**,
**Config** and **Logs** open its page, configuration file and newest log. The
tools row opens Netstat, a XAMPP shell, the MySQL client, phpMyAdmin, localhost
and `htdocs`.

The same actions work from a terminal:

```sh
xampp-control-panel status
xampp-control-panel start apache
xampp-control-panel stop mysql
xampp-control-panel start all
```

`status` exits with 0 when every service is running. `--check-updates` reports
whether a newer release exists without opening the window.

## Settings

Click **Settings** in the footer to change the nickname, editor, theme, accent
colour, console text size, XAMPP folder and update checks. The same values live
in `~/.config/xampp-control-panel/settings.ini`:

```ini
[general]
theme = dark
accent = blue
console_size = medium
nickname = coder
editor = code
xampp_root = /opt/lampp

[updates]
enabled = yes
last_check = 1797313678
skipped = 1.4.4
```

`theme` is `light` or `dark`. `accent` is `blue`, `teal`, `violet` or `rose`.
`console_size` is `small`, `medium` or `large`. `nickname` is the name in the
greeting. `editor` sets the program used by the Config buttons, for example
`code` or `kate`.

The greeting follows the clock: morning until noon, afternoon until 17:00,
evening until 21:00, night after that. It updates while the window stays open.

**Repair service setup** re-runs the privileged installer step with a password
prompt. Use it when the switches ask for a password or fail after a system
change.

## Updating

The panel looks for a new release once a day. When one exists, a notice appears
above the services with **Update now** and **Later**. **Later** hides that
release until a newer one is published.

You can also click **Update** in the footer, or run:

```sh
xampp-control-panel-update
xampp-control-panel --check-updates
```

The updater downloads the latest GitHub release, validates it, backs up the
installed copy, rolls back on failure and restarts the panel.

`xampp-control-panel-update --check` only reports whether a newer version
exists.

## Uninstall

```sh
./uninstall.sh
```

Removes the app, menu entry and privileged helpers. XAMPP is not touched.

## License

MIT. See [LICENSE](LICENSE).

The bundled IBM Plex fonts are © IBM Corp., and Manrope and JetBrains Mono are
licensed under the SIL Open Font License 1.1. See
[`assets/fonts/`](assets/fonts/) for the licence files.

XAMPP is a trademark of Apache Friends. This project is independent and not
affiliated with or endorsed by Apache Friends.
