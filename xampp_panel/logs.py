"""Reading and filtering service logs for the in-app viewer."""

import os

from .modules import module_log_paths


def read_tail(path, limit=2000):
    """Return the last *limit* lines of *path*, or an empty string."""
    limit = max(1, int(limit))
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            data = b""
            block = 64 * 1024
            while size > 0 and data.count(b"\n") <= limit:
                step = min(block, size)
                size -= step
                handle.seek(size)
                data = handle.read(step) + data
    except OSError:
        return ""
    lines = data.decode("utf-8", "replace").splitlines()
    return "\n".join(lines[-limit:])


def filter_lines(text, query):
    """Keep the lines that contain *query*, case-insensitively."""
    query = (query or "").strip().lower()
    if not query:
        return text
    return "\n".join(
        line for line in text.splitlines() if query in line.lower())


def newest_log(module):
    """The newest existing log file for *module*, or None."""
    for path in module_log_paths(module):
        if os.path.isfile(path):
            return path
    return None


def available_logs(modules):
    """Module/path pairs that currently have a file on disk."""
    found = []
    for module in modules:
        path = newest_log(module)
        if path is not None:
            found.append((module, path))
    return found
