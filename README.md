# XAMPP Control Panel for Linux

A native GTK 3 desktop app that gives **XAMPP for Linux** the control panel it
never shipped: a clean, Windows 11–style window to start and stop Apache,
MySQL/MariaDB and ProFTPD, watch their PIDs and ports, and jump straight to
logs, configuration files, phpMyAdmin and your `htdocs` folder.

![XAMPP Control Panel screenshot](screenshots/panel.png)

It runs the real XAMPP binaries from `/opt/lampp` (no Wine, no wrapper around
the Windows build) and works with any XAMPP for Linux installation.

## Features

- **One switch per service**, plus **Start all** and **Stop all**.
- **Live status** read from the process table, so MariaDB is detected correctly
  even when XAMPP's own `status` command cannot see it.
- **Uptime, PIDs and ports** for every module, refreshed every two seconds.
- **Console** with timestamped, colour-coded command output, Copy, Clear and
  a compact collapsed view.
- **Admin**, **Config** and **Logs** for each module.
- **Tools panel**: Netstat, Shell, MySQL console, phpMyAdmin, Explorer
  (localhost), Files and a Config menu.
- **Built-in updater** that downloads the latest **GitHub release**, validates
  it, backs up the installed copy, rolls back on failure and restarts the panel.
- **Flat Windows 11 design** with the real XAMPP logo, a personal greeting,
  hand-drawn line icons, the IBM Plex typeface, the design's responsive service
  table and subtle motion (pulsing status, animated switches, row flashes).
- **Light and dark themes**, remembered between launches.
- Remembers window size, debounces double-clicks, and locks a row while it is
  starting or stopping.
- Keyboard shortcuts: `F5` refresh, `Ctrl+L` clear console, `Ctrl+Q` quit.
- Installs a menu entry and a launcher; one command to install, one to remove.

## Requirements

- Linux with GTK 3 and PyGObject.
- XAMPP for Linux installed (default `/opt/lampp`; override with `XAMPP_ROOT`).
- `sudo`, and ideally `zenity` (graphical password prompt) and `acl`
  (`setfacl`, for writable `htdocs`/configs and readable logs).

Install the dependencies:

```sh
# Arch / CachyOS / Manjaro
sudo pacman -S python-gobject gtk3 zenity acl

# Debian / Ubuntu / Linux Mint
sudo apt install python3-gi gir1.2-gtk-3.0 zenity acl

# Fedora
sudo dnf install python3-gobject gtk3 zenity acl
```

Tested on CachyOS (Arch-based) with XAMPP 8.5.13, PHP 8.5 and MariaDB 10.11.

## Install

```sh
git clone https://github.com/Shahisha1/xampp-control-panel.git
cd xampp-control-panel
./install.sh
```

The installer:

1. copies the app, line icons and bundled IBM Plex fonts into `~/.local`,
2. creates `~/.local/bin/xampp-control-panel` and a desktop entry,
3. asks for your password once to allow passwordless start/stop of **only**
   the XAMPP service commands, and to grant your user access to `htdocs`,
   the configuration files and the logs.

Launch **XAMPP Control Panel** from your application menu, or run:

```sh
xampp-control-panel
```

### From a downloaded archive

```sh
tar -xzf xampp-control-panel-1.4.1.tar.gz
cd xampp-control-panel
chmod +x install.sh packaging/*.sh   # not needed after a git clone
./install.sh
```

### Try it without installing

```sh
./run.sh
```

### Install without the privileged step

```sh
./install.sh --no-privileges
```

The app will then show a graphical `sudo` prompt for every start/stop (requires
`zenity`). `htdocs` and the config files stay owned by root.

## Updating

No manual reinstall is needed:

```sh
xampp-control-panel-update
```

or click **Update** in the panel footer. The updater:

1. asks the GitHub API for the latest release;
2. downloads its `xampp-control-panel-X.Y.Z.zip` asset (falling back to the
   branch tarball if the release has no asset), or pulls when run inside a git
   checkout;
3. validates it — Python compile, unit tests and shell syntax;
4. backs up the installed copy, runs `install.sh --no-privileges`, and restores
   the backup if anything fails;
5. restarts the panel if it was running.

Options:

```sh
xampp-control-panel-update --check        # only report available versions
xampp-control-panel-update --source DIR   # install from a local tree
xampp-control-panel-update -y --no-restart
```

The repository is private, so the updater authenticates through `gh auth login`
or a `GITHUB_TOKEN` environment variable. Without either, download a new
archive and run `./install.sh` once.

Updates do not touch the privileged configuration (sudoers/helpers). If a
release changes those, run `./install.sh` once from the new tree.

Updates also remove the old **XAMPP localhost** menu entry that earlier
versions installed. The panel's **Explorer** button does the same job.

## Releasing

The version lives in `__version__` inside `xampp_control_panel.py`. To publish
a release, bump it, commit, then push a matching tag:

```sh
git tag v1.4.1
git push origin v1.4.1
```

`.github/workflows/main.yml` checks the tag against `__version__`, runs the
tests, builds `xampp-control-panel-1.4.1.zip` and `.tar.gz` from the tagged
tree, writes `SHA256SUMS.txt`, and publishes them as a GitHub release. The
workflow can also be started manually from the Actions tab with a version
number.

## Usage

| Action | What it does |
| --- | --- |
| **Switch** | Starts or stops that service through `/opt/lampp/xampp`. |
| **Start all / Stop all** | Applies the action to every module that needs it. |
| **localhost / phpMyAdmin / FTP** | Opens the module's web interface. |
| **Config** | Opens the module's configuration file in your editor. |
| **Logs** | Opens the newest log file for that module. |
| **Config ▾** | Opens `httpd.conf`, `php.ini`, `my.cnf` or phpMyAdmin's config. |
| **Netstat** | Lists listening TCP sockets. |
| **Shell** | Opens a terminal with XAMPP's `php`/`mysql` tools on `PATH`. |
| **MySQL** | Opens the XAMPP MySQL client as `root` in a terminal. |
| **Explorer** | Opens `http://localhost/` in your browser. |
| **Files** | Opens `htdocs` in your file manager for editing. |
| **phpMyAdmin** | Opens `http://127.0.0.1/phpmyadmin/`. |
| **Update** | Checks for and installs the latest version. |

The editor is chosen from the `editor` setting in
`~/.config/xampp-control-panel/settings.ini` (for example `code` or `kate`),
falling back to `$EDITOR`, then common editors and finally `xdg-open`.

The greeting changes with the clock — **Good morning** until noon,
**Good afternoon** until 17:00, **Good evening** until 21:00 and **Good
night** after that — and updates while the window stays open. It uses the
`nickname` setting from the same file, defaults to `coder`; set it to your
name, `programmer` or anything else:

```ini
[general]
nickname = programmer
```

## Why the panel does not rely on `xampp status`

XAMPP 8.x ships **MariaDB**, whose daemon is named `mariadbd`, but XAMPP's
`status` and `startmysql` checks look for a process called `mysqld`. As a
result:

- `xampp status` may say “MySQL is not running” while MariaDB is running.
- `xampp startmysql` can start a **second** server when one is already running;
  the duplicate cannot bind port 3306 and may delete the shared PID file.

The control panel avoids both problems: it reads the process table for status,
refuses to start a service that is already running, and stops MySQL gracefully
with `mysqladmin` (or the installed helper) instead of trusting the PID file.
You can keep using `xampp` from a terminal; just be aware of the quirk above.

## Opening `.php` files

PHP is executed by Apache, so pages must be opened through the web server:

```
http://localhost/            # your htdocs site
http://localhost/phpmyadmin/ # phpMyAdmin
```

The **Admin** buttons and the **Explorer** button use these addresses.

Never open a PHP file with `file:///opt/lampp/htdocs/...`: the browser cannot run
PHP from disk, and if the desktop is set to open `.php` files with a browser it
can download/reopen the same file in a loop. **No Apache or XAMPP setting can
change this — it must be opened through `http://localhost/`.**

For editing, associate `.php` with a text editor. `install.sh` does this
automatically when no editor (or a browser) is configured:

```sh
xdg-mime default com.microsoft.VSCode.desktop text/x-php
# or the desktop file of your editor, e.g. org.gnome.TextEditor.desktop
```

In GNOME Files you can also right-click a `.php` file → **Open With** → choose
your editor → **Set as Default**.

In Firefox, if PHP files download endlessly, open **Settings → Applications**,
find the PHP entry and choose **Save File** (not “Open with Firefox”). Firefox
can otherwise be configured to *open PHP downloads with Firefox itself*: every
download launches another one, which is the “infinite loop”. Switching that
entry to **Save File** stops it. The same fix lives in `about:settings`
(Applications) and applies to all Firefox profiles.

## MySQL command line

XAMPP runs its own MySQL/MariaDB server, with the socket at
`/opt/lampp/var/mysql/mysql.sock`. The distribution's `mysql` command uses
`/run/mysqld/mysqld.sock` instead, so this fails:

```sh
mysql -u root -p
# ERROR 2002 (HY000): Can't connect to local server through socket ...
```

Use the client that ships with XAMPP:

```sh
xampp-mysql                    # installed by install.sh, defaults to -u root
/opt/lampp/bin/mysql -u root   # equivalent
```

Or keep the system client and point it at XAMPP's socket:

```sh
mysql --socket=/opt/lampp/var/mysql/mysql.sock --skip-ssl -u root
```

`--skip-ssl` is required because the distribution client insists on TLS while
XAMPP's MariaDB build has SSL disabled.

XAMPP's `root` account has **no password** by default, so press Enter at the
prompt. If you set one, both commands ask for it.

The panel's **MySQL** button opens the correct client in a terminal, and
**Shell** opens a terminal whose `PATH` starts with `/opt/lampp/bin`, so
`mysql`, `php`, `phpize` and friends resolve to the XAMPP versions.

## Uninstall

```sh
./uninstall.sh
```

This removes the user files, desktop entry and the privileged configuration.
XAMPP itself is not touched.

## Files installed

| Path | Purpose |
| --- | --- |
| `~/.local/share/xampp-control-panel/` | Application code and icon |
| `~/.local/bin/xampp-control-panel` | Launcher |
| `~/.local/bin/xampp-control-panel-update` | Updater launcher |
| `~/.local/bin/xampp-mysql` | MySQL client wrapper for XAMPP's socket |
| `~/.local/share/applications/xampp-control-panel.desktop` | Menu entry |
| `~/.config/xampp-control-panel/settings.ini` | Settings and window size |
| `/etc/sudoers.d/xampp-control-panel` | Passwordless service control |
| `/usr/local/lib/xampp-control-panel/stop-mysql` | Graceful MariaDB stop helper |

## Development

```sh
./run.sh                                       # run from the checkout
python3 -m unittest discover -s tests -v       # unit tests
python3 xampp_control_panel.py --version
```

The code is a single, dependency-light file (`xampp_control_panel.py`); the
installer scripts live in `packaging/`.

## License

MIT. See [LICENSE](LICENSE).

The bundled IBM Plex Sans and IBM Plex Mono fonts are Copyright © IBM Corp.
and licensed under the SIL Open Font License 1.1; see
[`assets/fonts/OFL.txt`](assets/fonts/OFL.txt).

XAMPP is a trademark of Apache Friends. This project is an independent
front-end and is not affiliated with or endorsed by Apache Friends. The
bundled logo is XAMPP's own mark, taken from the XAMPP dashboard and used
only to identify the software this panel controls.
