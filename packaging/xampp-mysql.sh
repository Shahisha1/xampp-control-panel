#!/usr/bin/env bash
# Open the MySQL client shipped with XAMPP.
#
# The system "mysql"/"mariadb" client points at /run/mysqld/mysqld.sock, so it
# cannot reach the server started by XAMPP, which listens on
# /opt/lampp/var/mysql/mysql.sock. This wrapper uses XAMPP's client and its
# my.cnf, so the socket is always correct.
set -euo pipefail

XROOT="${XAMPP_ROOT:-/opt/lampp}"
CLIENT="$XROOT/bin/mysql"
DEFAULTS="$XROOT/etc/my.cnf"

if [ ! -x "$CLIENT" ]; then
    echo "xampp-mysql: no MySQL client at $CLIENT (set XAMPP_ROOT)" >&2
    exit 1
fi

# Default to root, like phpMyAdmin and the control panel. XAMPP's root account
# normally has no password, so pressing Enter at the prompt is enough.
user_given=0
for arg in "$@"; do
    case "$arg" in
        -u|--user|--user=*|-u*) user_given=1 ;;
    esac
done

if [ "$user_given" -eq 0 ]; then
    set -- -u root "$@"
fi

exec "$CLIENT" --defaults-file="$DEFAULTS" "$@"
