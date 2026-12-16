<div align="center">

<img src="assets/xampp.svg" width="88" alt="XAMPP logo">

# XAMPP Control Panel for Linux

A native GTK 3 panel to start, stop and watch your XAMPP services.<br>
Soft neumorphic design, in light and dark.

<table align="center">
  <tr>
    <td align="center">
      <a href="#install">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="assets/readme/panel-install-dark.svg">
          <img src="assets/readme/panel-install-light.svg" width="150" alt="Install">
        </picture>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/Shahisha1/xampp-control-panel/releases">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="assets/readme/panel-releases-dark.svg">
          <img src="assets/readme/panel-releases-light.svg" width="150" alt="Releases">
        </picture>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/Shahisha1/xampp-control-panel/issues">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="assets/readme/panel-issues-dark.svg">
          <img src="assets/readme/panel-issues-light.svg" width="150" alt="Issues">
        </picture>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/Shahisha1/xampp-control-panel">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="assets/readme/panel-source-dark.svg">
          <img src="assets/readme/panel-source-light.svg" width="150" alt="Source">
        </picture>
      </a>
    </td>
  </tr>
</table>

<p><sub>LINUX &nbsp;·&nbsp; GTK 3 &nbsp;·&nbsp; PYTHON &nbsp;·&nbsp; <a href="LICENSE">MIT LICENSE</a></sub></p>

<img src="screenshots/panel.png" width="760" alt="The panel in its light theme with Apache, MySQL and ProFTPD running, showing ports, uptime, PIDs, tools and the console">

</div>

It runs the real XAMPP binaries from `/opt/lampp`, with no Wine.

## Features

| Area | What you get |
| --- | --- |
| **Services** | One switch each for Apache, MySQL/MariaDB and ProFTPD, plus **Start all** and **Stop all** |
| **Live status** | State, ports, uptime and PIDs |
| **Start problems** | Warns when a port is already in use, and offers **View log** when a service does not start |
| **Logs** | Built-in viewer with search, follow mode and open in your editor |
| **Tools** | Netstat, shell, MySQL console, phpMyAdmin, localhost and htdocs |
| **Console** | Timestamped messages with copy, clear and collapse |
| **Alerts** | Desktop notification when a service stops by itself |
| **Updates** | Daily check, one-click update and rollback if it fails |
| **Personal** | Light or dark theme, four accent colours, nickname and console text size |

## Install

```sh
git clone https://github.com/Shahisha1/xampp-control-panel.git
cd xampp-control-panel
./install.sh
```

Then open **XAMPP Control Panel** from your app menu, or run `xampp-control-panel`.

The installer copies the app to `~/.local` and asks for your password once. This
allows passwordless start and stop of only the XAMPP services, and gives your
user access to `htdocs`, the config files and the logs.

From a release archive, extract it and run `./install.sh` inside the folder.

### Requirements

- Linux with GTK 3 and PyGObject
- XAMPP in `/opt/lampp` (override with `XAMPP_ROOT`)
- `sudo`; `zenity` and `acl` are recommended

| Distribution | Command |
| --- | --- |
| Arch, CachyOS | `sudo pacman -S python-gobject gtk3 zenity acl` |
| Debian, Ubuntu | `sudo apt install python3-gi gir1.2-gtk-3.0 zenity acl` |
| Fedora | `sudo dnf install python3-gobject gtk3 zenity acl` |

Tested on CachyOS with XAMPP 8.5.13.

<details>
<summary>Install without the privileged step</summary>

```sh
./install.sh --no-privileges
```

Service switches then ask for a password each time (requires `zenity`).

</details>

## Use

Each row controls one service. The switch starts or stops it. **Admin**,
**Config** and **Logs** open its page, configuration file and newest log.

The same actions work from a terminal:

```sh
xampp-control-panel status
xampp-control-panel start apache
xampp-control-panel stop mysql
xampp-control-panel start all
```

`status` exits with 0 when every service is running.

| Shortcut | Action |
| --- | --- |
| <kbd>F5</kbd> | Refresh status |
| <kbd>Ctrl</kbd> + <kbd>L</kbd> | Clear the console |
| <kbd>Ctrl</kbd> + <kbd>Q</kbd> | Quit |

## Settings

Click **Settings** in the footer to change the nickname, editor, theme, accent
colour, console text size, XAMPP folder and update checks.

**Repair service setup** re-runs the privileged installer step. Use it if the
switches start asking for a password or fail after a system change.

<details>
<summary>Edit the settings file by hand</summary>

The same values live in `~/.config/xampp-control-panel/settings.ini`:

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
```

| Key | Values |
| --- | --- |
| `theme` | `light` or `dark` |
| `accent` | `blue`, `teal`, `violet` or `rose` |
| `console_size` | `small`, `medium` or `large` |
| `nickname` | Name shown in the greeting |
| `editor` | Program used by the **Config** buttons, such as `code` or `kate` |
| `xampp_root` | XAMPP installation directory |

</details>

## Updating

The panel looks for a new release once a day. When one exists, choose
**Update now** to install it, or **Later** to hide it until the next release.

You can also click **Update** in the footer, or run:

```sh
xampp-control-panel-update           # install the latest release
xampp-control-panel-update --check   # only report whether one exists
```

The updater validates the download, backs up your copy, rolls back on failure
and restarts the panel.

## Uninstall

```sh
./uninstall.sh
```

This removes the app, menu entry and privileged helpers. XAMPP is not touched.

<details>
<summary>Code layout</summary>

```text
xampp-control-panel/
├── xampp_control_panel.py   # Launcher
├── xampp_panel/
│   ├── app.py               # Application and command line
│   ├── window.py            # Main window
│   ├── widgets.py           # Switch and service rows
│   ├── theme.py             # Colours and styles
│   ├── settings_dialog.py   # Settings window
│   ├── logview.py           # Log viewer
│   └── ...
├── packaging/               # Privileged helpers and desktop entry
└── tests/
```

</details>

## License

MIT. See [LICENSE](LICENSE).

The bundled IBM Plex fonts are © IBM Corp. Manrope and JetBrains Mono are
licensed under the SIL Open Font License 1.1. See
[`assets/fonts/`](assets/fonts/) for the licence files.

XAMPP is a trademark of Apache Friends. This project is independent and not
affiliated with or endorsed by Apache Friends.
