#!/bin/sh
# Gracefully stop the XAMPP MariaDB/MySQL server.
# Installed as root and called by the control panel through sudo.
set -u

XROOT="@XROOT@"
PIDFILE="$XROOT/var/mysql/$(hostname).pid"

pids=""
if [ -r "$PIDFILE" ]; then
    pid="$(cat "$PIDFILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        pids="$pid"
    fi
fi

if [ -z "$pids" ]; then
    pids="$(pgrep -f "$XROOT/sbin/(mariadbd|mysqld)" 2>/dev/null | tr '\n' ' ' || true)"
fi

has=0
for pid in $pids; do
    has=1
done
[ "$has" -eq 1 ] || exit 0

kill -TERM $pids 2>/dev/null || true

i=0
while [ "$i" -lt 60 ]; do
    alive=0
    for pid in $pids; do
        if kill -0 "$pid" 2>/dev/null; then
            alive=1
        fi
    done
    [ "$alive" -eq 0 ] && break
    i=$((i + 1))
    sleep 0.5
done

# Stop the mysqld_safe wrapper if it is still running.
for pid in $(pgrep -f "^/bin/sh $XROOT/bin/mysqld_safe" 2>/dev/null || true); do
    kill -TERM "$pid" 2>/dev/null || true
done

# Last resort for processes that ignored SIGTERM.
for pid in $pids; do
    if kill -0 "$pid" 2>/dev/null; then
        kill -KILL "$pid" 2>/dev/null || true
    fi
done

exit 0
