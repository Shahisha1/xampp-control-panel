"""Opening URLs, files, folders, terminals and the MySQL client."""

import os
import shlex
import shutil
import subprocess

from .config import DEVNULL
from .settings import setting
from .system import XAMPP_ROOT


def open_url(url):
    try:
        subprocess.Popen(
            ["xdg-open", url], stdout=DEVNULL, stderr=DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


def notify(title, body, icon=None):
    """Show a desktop notification when the system offers one."""
    command = shutil.which("notify-send")
    if command is None:
        return False
    argv = [command, "-a", "XAMPP Control Panel"]
    if icon:
        argv.extend(("-i", icon))
    argv.extend((title, body))
    try:
        subprocess.Popen(
            argv, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def _desktop_command(desktop_id):
    """Return the Exec command from a .desktop file, without field codes."""
    if not desktop_id:
        return None
    data_home = os.environ.get(
        "XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    for directory in (os.path.join(data_home, "applications"),
                      "/usr/local/share/applications",
                      "/usr/share/applications"):
        path = os.path.join(directory, desktop_id)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                in_entry = False
                for line in handle:
                    line = line.strip()
                    if line.startswith("["):
                        in_entry = line == "[Desktop Entry]"
                    elif in_entry and line.startswith("Exec="):
                        command = shlex.split(line[5:])
                        return [part for part in command
                                if not part.startswith("%")]
        except OSError:
            continue
    return None


def open_file_manager(path):
    """Open a directory in a desktop file manager, never a web browser."""
    if not os.path.isdir(path):
        return False
    for name in ("nautilus", "thunar", "dolphin", "nemo", "caja",
                 "pcmanfm", "krusader"):
        executable = shutil.which(name)
        if executable is None:
            continue
        try:
            subprocess.Popen(
                [executable, path], stdout=DEVNULL, stderr=DEVNULL,
                start_new_session=True,
            )
            return True
        except OSError:
            continue

    # No known file manager on PATH. Use the desktop handler, but skip it if
    # the association points at a browser (that is the file:// loop).
    try:
        handler = subprocess.run(
            ["xdg-mime", "query", "default", "inode/directory"],
            capture_output=True, text=True, timeout=3,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    browsers = ("firefox", "chrom", "brave", "edge", "opera", "vivaldi")
    if not handler or any(name in handler.lower() for name in browsers):
        return False
    command = _desktop_command(handler)
    if not command:
        return False
    try:
        subprocess.Popen(
            command + [path], stdout=DEVNULL, stderr=DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def open_path(path):
    if os.path.isdir(path):
        open_file_manager(path)
        return
    editor = setting("general", "editor").strip()
    if editor:
        command = [editor, "--reuse-window", path]
        if os.path.basename(editor) not in (
                "code", "codium", "code-insiders"):
            command = [editor, path]
    else:
        editor = next(
            (cmd for cmd in ("code", "codium", "gedit", "kate", "xdg-open")
             if shutil.which(cmd)), None)
        if editor is None:
            editor = "xdg-open"
        command = [editor, path]
        if os.path.basename(editor) in ("code", "codium"):
            command.insert(1, "--reuse-window")
    try:
        subprocess.Popen(
            command, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True,
        )
    except OSError:
        pass


def mysql_console_command():
    """Command that opens XAMPP's own MySQL client with its socket config."""
    client = os.path.join(XAMPP_ROOT, "bin", "mysql")
    defaults = os.path.join(XAMPP_ROOT, "etc", "my.cnf")
    return " ".join((shlex.quote(client),
                     f"--defaults-file={shlex.quote(defaults)}",
                     "-u", "root"))


def open_terminal(cwd, command=None):
    """Open a terminal in *cwd*, optionally running *command*.

    XAMPP's bin directory is prepended to PATH so ``php``, ``mysql`` and the
    other bundled tools resolve to the XAMPP versions inside that terminal.
    """
    quoted = shlex.quote(cwd)
    if command:
        shell_cmd = (f"cd {quoted} && {command}; "
                     "exec \"${SHELL:-sh}\"")
    else:
        shell_cmd = f"cd {quoted} && exec \"${{SHELL:-sh}}\""

    env = dict(os.environ)
    env["PATH"] = (os.path.join(XAMPP_ROOT, "bin") + os.pathsep
                   + env.get("PATH", ""))

    candidates = []
    env_terminal = os.environ.get("TERMINAL")
    if env_terminal and not command:
        candidates.append([env_terminal, "--working-directory", cwd])
    candidates.extend([
        ["kitty", "--directory", cwd, "sh", "-c", shell_cmd],
        ["alacritty", "--working-directory", cwd,
         "-e", "sh", "-c", shell_cmd],
        ["foot", "--working-directory", cwd, "sh", "-c", shell_cmd],
        ["gnome-terminal", "--working-directory", cwd,
         "--", "sh", "-c", shell_cmd],
        ["konsole", "--workdir", cwd, "-e", "sh", "-c", shell_cmd],
        ["xfce4-terminal", "--working-directory", cwd,
         "-e", f"sh -c {shlex.quote(shell_cmd)}"],
        ["x-terminal-emulator", "-e", "sh", "-c", shell_cmd],
        ["xterm", "-e", "sh", "-c", shell_cmd],
    ])
    for candidate in candidates:
        if shutil.which(candidate[0]):
            try:
                subprocess.Popen(
                    candidate, stdout=DEVNULL, stderr=DEVNULL,
                    env=env, start_new_session=True,
                )
                return True
            except OSError:
                continue
    return False
