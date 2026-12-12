#!/bin/sh
# sudo askpass helper used by the XAMPP Control Panel.
# Prints the entered password to stdout for sudo -A.
ZENITY="$(command -v zenity 2>/dev/null || true)"
if [ -z "$ZENITY" ]; then
    echo "zenity is required for the graphical password prompt" >&2
    exit 1
fi
exec "$ZENITY" --password --title="XAMPP Control Panel" \
    --text="Administrator privileges are required to start or stop XAMPP services.

Enter your password:"
