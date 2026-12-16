#!/usr/bin/env bash
# Install the XAMPP Control Panel for the current user.
#
# The per-user files are installed into ~/.local. A short privileged step
# (sudo) grants passwordless start/stop of the XAMPP services and makes the
# web root, configuration files and logs accessible to your user.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
APP_DIR="$DATA_HOME/xampp-control-panel"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
FONT_DIR="$DATA_HOME/fonts/xampp-control-panel"
SETTINGS_DIR="$CONFIG_HOME/xampp-control-panel"
SETTINGS="$SETTINGS_DIR/settings.ini"

SKIP_PRIVILEGES=0

usage() {
    cat <<'EOF'
Usage: ./install.sh [--no-privileges]

  --no-privileges   Install only the user files. Service start/stop will
                    ask for your sudo password through a graphical prompt
                    every time (or fail if zenity is missing).
EOF
}

for arg in "$@"; do
    case "$arg" in
        --no-privileges) SKIP_PRIVILEGES=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; usage >&2; exit 2 ;;
    esac
done

say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

detect_xampp() {
    local candidate
    for candidate in "${XAMPP_ROOT:-}" /opt/lampp /opt/xampp \
                     /usr/local/xampp /usr/local/lampp; do
        if [ -n "$candidate" ] && [ -x "$candidate/xampp" ]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

say "Checking requirements"
command -v python3 >/dev/null 2>&1 \
    || die "python3 is required (install the 'python' package)."
python3 - <<'PY' || die "PyGObject with GTK 3 is required (python-gobject, gtk3)."
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, GdkPixbuf
PY

command -v zenity >/dev/null 2>&1 || warn \
    "zenity is not installed; graphical sudo/MySQL password prompts are unavailable."
command -v sudo >/dev/null 2>&1 || warn "sudo is not installed."
command -v setfacl >/dev/null 2>&1 || warn \
    "setfacl is not installed; htdocs/config files will stay root-owned."
command -v xdg-open >/dev/null 2>&1 || warn \
    "xdg-open is not installed; opening files and URLs may not work."

XROOT="$(detect_xampp)" || die \
    "XAMPP was not found. Install it first (https://www.apachefriends.org/) or set XAMPP_ROOT."
say "Found XAMPP at $XROOT"

say "Installing application files to $APP_DIR"
install -d -m 0755 "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR" \
    "$SETTINGS_DIR" "$FONT_DIR"
install -m 0755 "$HERE/xampp_control_panel.py" \
    "$APP_DIR/xampp_control_panel.py"
rm -rf "$APP_DIR/xampp_panel"
install -d -m 0755 "$APP_DIR/xampp_panel"
install -m 0644 "$HERE/xampp_panel/"*.py "$APP_DIR/xampp_panel/"
install -m 0644 "$HERE/assets/xampp.svg" "$APP_DIR/xampp.svg"
rm -rf "$APP_DIR/assets"
install -d "$APP_DIR/assets"
cp -a "$HERE/assets/icons" "$APP_DIR/assets/icons"
install -m 0644 "$HERE/assets/fonts/"*.ttf "$FONT_DIR/"
fc-cache -f "$FONT_DIR" >/dev/null 2>&1 || true
install -m 0644 "$HERE/assets/xampp.svg" \
    "$ICON_DIR/xampp-control-panel.svg"

# Also ship PNG sizes: some launchers and taskbars do not load SVG icons
# from the hicolor theme, even though the scalable one exists.
python3 - "$HERE/assets/xampp.svg" "$DATA_HOME/icons/hicolor" <<'PY' || true
import os
import sys

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

source, root = sys.argv[1], sys.argv[2]
for size in (16, 24, 32, 48, 64, 128, 256):
    directory = os.path.join(root, f"{size}x{size}", "apps")
    os.makedirs(directory, exist_ok=True)
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
        source, size, size, True)
    pixbuf.savev(
        os.path.join(directory, "xampp-control-panel.png"), "png", [], [])
PY
install -m 0755 "$HERE/packaging/askpass.sh" "$APP_DIR/askpass.sh"
install -m 0755 "$HERE/packaging/xampp-mysql.sh" "$BIN_DIR/xampp-mysql"
install -m 0755 "$HERE/update.sh" "$APP_DIR/update.sh"
# Keep the privileged setup next to the app so the settings dialog can
# repair missing sudo rules without the original source tree.
install -m 0644 "$HERE/packaging/setup-system.sh" "$APP_DIR/setup-system.sh"
install -m 0755 "$HERE/packaging/stop-mysql.sh" "$APP_DIR/stop-mysql.sh"

say "Writing settings"
if [ -f "$SETTINGS" ]; then
    python3 - "$SETTINGS" "$XROOT" <<'PY'
import configparser
import sys

path, root = sys.argv[1], sys.argv[2]
parser = configparser.ConfigParser()
parser.read(path)
if not parser.has_section("general"):
    parser.add_section("general")
# Keep every value the user chose, including the nickname that the update
# flow used to overwrite with an empty default.
if not parser.has_option("general", "xampp_root") \
        or not parser.get("general", "xampp_root").strip():
    parser.set("general", "xampp_root", root)
if not parser.has_option("general", "editor"):
    parser.set("general", "editor", "")
if not parser.has_section("window"):
    parser.add_section("window")
    parser.set("window", "width", "1040")
    parser.set("window", "height", "730")
with open(path, "w", encoding="utf-8") as handle:
    parser.write(handle)
PY
else
    cat > "$SETTINGS" <<EOF
[general]
xampp_root = $XROOT
editor =

[window]
width = 1040
height = 730
EOF
fi

say "Creating launcher and desktop entry"
cat > "$BIN_DIR/xampp-control-panel" <<EOF
#!/bin/sh
exec python3 "$APP_DIR/xampp_control_panel.py" "\$@"
EOF
chmod 0755 "$BIN_DIR/xampp-control-panel"

cat > "$BIN_DIR/xampp-control-panel-update" <<EOF
#!/bin/sh
exec "$APP_DIR/update.sh" "\$@"
EOF
chmod 0755 "$BIN_DIR/xampp-control-panel-update"

sed -e "s|@EXEC@|$BIN_DIR/xampp-control-panel|g" \
    -e "s|@ICON@|xampp-control-panel|g" \
    -e "s|@WMCLASS@|xampp-control-panel|g" \
    "$HERE/packaging/xampp-control-panel.desktop.in" \
    > "$DESKTOP_DIR/xampp-control-panel.desktop"
chmod 0644 "$DESKTOP_DIR/xampp-control-panel.desktop"
rm -f "$DESKTOP_DIR/xampp-localhost.desktop"

gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true

say "Configuring .php file associations"
if command -v xdg-mime >/dev/null 2>&1; then
    current_handler="$(xdg-mime query default text/x-php 2>/dev/null || true)"
    case "$current_handler" in
        ""|firefox*.desktop|chromium*.desktop|google-chrome*.desktop|\
        brave*.desktop|microsoft-edge*.desktop|org.gnome.Epiphany.desktop)
            php_editor=""
            for candidate in \
                code.desktop com.microsoft.VSCode.desktop codium.desktop \
                org.gnome.TextEditor.desktop org.kde.kate.desktop \
                org.gnome.gedit.desktop gedit.desktop; do
                if [ -f "/usr/share/applications/$candidate" ] || \
                   [ -f "$HOME/.local/share/applications/$candidate" ]; then
                    php_editor="$candidate"
                    break
                fi
            done
            if [ -n "$php_editor" ]; then
                xdg-mime default "$php_editor" text/x-php \
                    application/x-httpd-php application/x-php
                say "  .php files open in $php_editor for editing (not a browser)"
            else
                warn "No text editor found for .php files. Set one in your file"
                warn "manager to avoid the browser download loop."
            fi
            ;;
        *)
            say "  Keeping your existing .php handler: $current_handler"
            ;;
    esac
fi

if [ "$SKIP_PRIVILEGES" -eq 0 ]; then
    say "Requesting administrator rights for service control"
    if ! sudo bash "$HERE/packaging/setup-system.sh" "$USER" "$XROOT"; then
        warn "Privileged setup failed. You can rerun it later with:"
        warn "  sudo bash $HERE/packaging/setup-system.sh \"$USER\" \"$XROOT\""
    fi
fi

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "$BIN_DIR is not in your PATH; use the application menu or the"
       warn "full path $BIN_DIR/xampp-control-panel" ;;
esac

say "Done. Launch \"XAMPP Control Panel\" from your app menu"
say "or run: xampp-control-panel"
