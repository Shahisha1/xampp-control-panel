#!/bin/sh
# Run the control panel straight from a source checkout.
exec python3 "$(dirname "$0")/xampp_control_panel.py" "$@"
