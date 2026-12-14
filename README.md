# XAMPP Control Panel for Linux

A native GTK 3 control panel for XAMPP on Linux. Start and stop Apache,
MySQL/MariaDB and ProFTPD, watch PIDs, ports and uptime, and open logs,
configs, phpMyAdmin and `htdocs`.

![XAMPP Control Panel screenshot](screenshots/panel.png)

It runs the real XAMPP binaries from `/opt/lampp` — no Wine — with light and
dark themes.

## Code layout

`xampp_control_panel.py` is the launcher. The code itself lives in
`xampp_panel/`: `window.py` (the main window), `widgets.py`, `theme.py`,
`system.py`, `launchers.py`, `modules.py`, `settings.py`, `config.py`,
`privileged.py`, `icons.py` and `app.py`.

## Features

- One switch per service, plus **Start all** and **Stop all**.
- Live status, uptime, PIDs and ports.
- Console with timestamps, Copy, Clear and a collapsed peek.
- **Admin**, **Config** and **Logs** for every service.
- Tools: Netstat, Shell, MySQL console, phpMyAdmin, localhost and Files.
- Built-in updater with validation, backup, rollback and restart.
- Remembers theme and window size. Shortcuts: `F5` refresh, `Ctrl+L` clear,
  `Ctrl+Q` quit.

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

## Settings

Settings live in `~/.config/xampp-control-panel/settings.ini`:

```ini
[general]
theme = dark
nickname = coder
editor = code
```

`theme` is `light` or `dark`. `nickname` is the name in the greeting. `editor`
sets the program used by the Config buttons, for example `code` or `kate`.

The greeting follows the clock: morning until noon, afternoon until 17:00,
evening until 21:00, night after that. It updates while the window stays open.

## Updating

Click **Update** in the footer, or run:

```sh
xampp-control-panel-update
```

The updater downloads the latest GitHub release, validates it, backs up the
installed copy, rolls back on failure and restarts the panel. The repository is
private, so it needs `gh auth login` or `GITHUB_TOKEN`; otherwise install a new
archive once.

`xampp-control-panel-update --check` only reports whether a newer version
exists.

## Uninstall

```sh
./uninstall.sh
```

Removes the app, menu entry and privileged helpers. XAMPP is not touched.

## License

MIT. See [LICENSE](LICENSE).

The bundled IBM Plex fonts are © IBM Corp., licensed under the SIL Open Font
License 1.1; see [`assets/fonts/OFL.txt`](assets/fonts/OFL.txt).

XAMPP is a trademark of Apache Friends. This project is independent and not
affiliated with or endorsed by Apache Friends.
