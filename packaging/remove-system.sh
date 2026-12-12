#!/usr/bin/env bash
# Remove the privileged parts of the XAMPP Control Panel installation.
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "This script must be run as root." >&2
    exit 1
fi

TARGET_USER="${1:-${SUDO_USER:-}}"
XROOT="${2:-/opt/lampp}"

if [ -z "$TARGET_USER" ]; then
    echo "A target user is required." >&2
    exit 1
fi

SUDOERS_FILE=/etc/sudoers.d/xampp-control-panel
HELPER_DIR=/usr/local/lib/xampp-control-panel

rm -f "$SUDOERS_FILE"
rm -rf "$HELPER_DIR"

if command -v setfacl >/dev/null 2>&1 && [ -d "$XROOT" ]; then
    for path in "$XROOT/htdocs" "$XROOT/etc" "$XROOT/logs"; do
        [ -e "$path" ] || continue
        setfacl -R -x "u:${TARGET_USER}" "$path" 2>/dev/null || true
    done
    [ -e "$XROOT/logs" ] && \
        setfacl -d -x "u:${TARGET_USER}" "$XROOT/logs" 2>/dev/null || true
    [ -f "$XROOT/phpmyadmin/config.inc.php" ] && \
        setfacl -x "u:${TARGET_USER}" "$XROOT/phpmyadmin/config.inc.php" \
        2>/dev/null || true
    [ -d "$XROOT/var/mysql" ] && \
        setfacl -x "u:${TARGET_USER}" "$XROOT/var" "$XROOT/var/mysql" \
        2>/dev/null || true
    find "$XROOT/var/mysql" -maxdepth 1 -name '*.err' \
        -exec setfacl -x "u:${TARGET_USER}" {} + 2>/dev/null || true
fi

echo "Removed XAMPP Control Panel privileged configuration."
