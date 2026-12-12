#!/usr/bin/env bash
# Privileged part of the XAMPP Control Panel installation.
# Run through sudo by install.sh.
set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "This script must be run as root." >&2
    exit 1
fi

TARGET_USER="${1:-${SUDO_USER:-}}"
XROOT="${2:-/opt/lampp}"

if [ -z "$TARGET_USER" ] || ! id "$TARGET_USER" >/dev/null 2>&1; then
    echo "A valid target user is required." >&2
    exit 1
fi

if [ ! -x "$XROOT/xampp" ]; then
    echo "XAMPP was not found at $XROOT." >&2
    exit 1
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUDOERS_FILE=/etc/sudoers.d/xampp-control-panel
HELPER_DIR=/usr/local/lib/xampp-control-panel
HELPER="$HELPER_DIR/stop-mysql"

echo "==> Installing the MySQL stop helper"
install -d -m 0755 "$HELPER_DIR"
sed "s|@XROOT@|$XROOT|g" "$HERE/stop-mysql.sh" > "$HELPER.tmp"
install -m 0755 "$HELPER.tmp" "$HELPER"
rm -f "$HELPER.tmp"

echo "==> Configuring passwordless service control"
{
    echo "# XAMPP Control Panel: passwordless start/stop of local XAMPP services."
    echo "# Installed by xampp-control-panel/install.sh."
    printf '%s ALL=(root) NOPASSWD: \\\n' "$TARGET_USER"
    for action in startapache stopapache startmysql stopmysql startftp stopftp; do
        printf '    %s/xampp %s, \\\n' "$XROOT" "$action"
    done
    printf '    %s\n' "$HELPER"
} > "$SUDOERS_FILE"
chmod 0440 "$SUDOERS_FILE"

if ! visudo -cf "$SUDOERS_FILE" >/dev/null; then
    rm -f "$SUDOERS_FILE"
    echo "Could not create a valid sudoers rule; nothing was changed." >&2
    exit 1
fi

if command -v setfacl >/dev/null 2>&1; then
    echo "==> Granting access to htdocs, configs and logs"
    # Web root and configuration files: read/write for the desktop user.
    setfacl -R -m "u:${TARGET_USER}:rwX" "$XROOT/htdocs" "$XROOT/etc"
    if [ -f "$XROOT/phpmyadmin/config.inc.php" ]; then
        setfacl -m "u:${TARGET_USER}:rw" "$XROOT/phpmyadmin/config.inc.php"
    fi

    # Logs: read-only, including files created later by the daemons.
    setfacl -R -m "u:${TARGET_USER}:rX" "$XROOT/logs"
    setfacl -d -m "u:${TARGET_USER}:rX" "$XROOT/logs"

    # The MySQL directory has to be listable so *.err can be found; the data
    # files themselves stay unreadable.
    setfacl -m "u:${TARGET_USER}:rX" "$XROOT/var" "$XROOT/var/mysql"
    find "$XROOT/var/mysql" -maxdepth 1 -name '*.err' \
        -exec setfacl -m "u:${TARGET_USER}:r" {} + 2>/dev/null || true
else
    echo "warning: setfacl not found; skipped file permissions." >&2
fi

echo "OK: $TARGET_USER can start and stop XAMPP services without a password."
echo "OK: $XROOT/htdocs and $XROOT/etc are writable by $TARGET_USER."
