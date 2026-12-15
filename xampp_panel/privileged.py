"""Running commands as root, with a graphical password prompt."""

import os
import shutil
import subprocess

from .config import ASKPASS
from .system import clean_output


def ask_password(title, text):
    """Ask for a password with zenity, returning None if unavailable."""
    zenity = shutil.which("zenity")
    if not zenity:
        return None
    try:
        proc = subprocess.run(
            [zenity, "--password", "--title", title, "--text", text],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.rstrip("\n")


def sudo_run(argv, timeout=300):
    """Run *argv* as root, using zenity askpass when sudo needs a password."""
    env = dict(os.environ)
    env["SUDO_ASKPASS"] = ASKPASS
    command = ["sudo", "-n"] + argv
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout,
            env=env, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, "Command timed out."
    except OSError as exc:
        return False, str(exc)

    error = (proc.stderr or "").lower()
    needs_auth = proc.returncode != 0 and any(
        needle in error for needle in (
            "password is required",
            "terminal is required",
            "no tty present",
            "askpass",
        )
    )
    if needs_auth:
        if not os.access(ASKPASS, os.X_OK):
            return False, "sudo needs a password but askpass.sh is missing."
        try:
            proc = subprocess.run(
                ["sudo", "-A"] + argv,
                capture_output=True, text=True, timeout=timeout,
                env=env, stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return False, "Authentication timed out."
        except OSError as exc:
            return False, str(exc)

    output = clean_output((proc.stdout or "") + (proc.stderr or ""))
    return proc.returncode == 0, output


def setup_script(app_dir):
    """Path to the privileged setup script, wherever it is installed."""
    for candidate in (
        os.path.join(app_dir, "setup-system.sh"),
        os.path.join(app_dir, "packaging", "setup-system.sh"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def repair_permissions(app_dir, xroot, timeout=300):
    """Re-run the privileged setup to restore passwordless service control."""
    script = setup_script(app_dir)
    if script is None:
        return False, "The setup script is missing \u2014 reinstall the panel."
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    if not user:
        return False, "Could not determine the current user."
    return sudo_run(["bash", script, user, xroot], timeout=timeout)


def run_user(argv, timeout=30, password=None):
    """Run a command as the current user, optionally with MYSQL_PWD."""
    env = dict(os.environ)
    if password is not None:
        env["MYSQL_PWD"] = password
    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, env=env,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, "Command timed out."
    except OSError as exc:
        return False, str(exc)
    return proc.returncode == 0, clean_output(
        (proc.stdout or "") + (proc.stderr or ""))
