#!/usr/bin/env bash
# Uninstall the XAMPP Control Panel for the current user.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
SETTINGS="$CONFIG_HOME/xampp-control-panel/settings.ini"

SKIP_PRIVILEGES=0
for arg in "$@"; do
    case "$arg" in
        --no-privileges) SKIP_PRIVILEGES=1 ;;
        -h|--help)
            echo "Usage: ./uninstall.sh [--no-privileges]"
            exit 0
            ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

XROOT=""
if [ -f "$SETTINGS" ]; then
    XROOT="$(python3 - "$SETTINGS" <<'PY' 2>/dev/null || true
import configparser
import sys

parser = configparser.ConfigParser()
parser.read(sys.argv[1])
print(parser.get("general", "xampp_root", fallback=""))
PY
)"
fi
[ -n "$XROOT" ] || XROOT=/opt/lampp

echo "==> Removing user files"
rm -rf "$DATA_HOME/xampp-control-panel"
rm -f "$HOME/.local/bin/xampp-control-panel"
rm -f "$HOME/.local/bin/xampp-control-panel-update"
rm -f "$HOME/.local/bin/xampp-mysql"
rm -f "$DATA_HOME/applications/xampp-control-panel.desktop"
rm -f "$DATA_HOME/applications/xampp-localhost.desktop"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/xampp-control-panel.svg"
rm -rf "$DATA_HOME/fonts/xampp-control-panel"
for size in 16 24 32 48 64 128 256; do
    rm -f "$DATA_HOME/icons/hicolor/${size}x${size}/apps/xampp-control-panel.png"
done
rm -rf "$CONFIG_HOME/xampp-control-panel"

gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true

if [ "$SKIP_PRIVILEGES" -eq 0 ]; then
    echo "==> Removing privileged configuration"
    if ! sudo bash "$HERE/packaging/remove-system.sh" "$USER" "$XROOT"; then
        echo "warning: could not remove the sudoers rule. Remove these manually:" >&2
        echo "  /etc/sudoers.d/xampp-control-panel" >&2
        echo "  /usr/local/lib/xampp-control-panel" >&2
    fi
fi

echo "Uninstalled. XAMPP itself was not touched."
