"""Settings file access and the greeting shown at the top of the window."""

import configparser
import os
import time

from .config import SETTINGS_DIR, SETTINGS_PATH


def load_settings():
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(SETTINGS_PATH)
    except (configparser.Error, OSError):
        pass
    return parser


SETTINGS = load_settings()


def reload_settings():
    """Re-read the file after it was changed outside this process."""
    global SETTINGS
    SETTINGS = load_settings()
    return SETTINGS


def save_settings(changes):
    """Write several options at once, then reload them into memory.

    *changes* maps ``(section, option)`` to the new value. Returns True when
    the file was written.
    """
    parser = load_settings()
    for (section, option), value in changes.items():
        if not parser.has_section(section):
            parser.add_section(section)
        parser.set(section, option, str(value))
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
            parser.write(handle)
    except OSError:
        return False
    reload_settings()
    return True


def setting(section, option, fallback=""):
    try:
        return SETTINGS.get(section, option, fallback=fallback)
    except (configparser.Error, ValueError):
        return fallback


def int_setting(section, option, fallback):
    try:
        return int(setting(section, option, str(fallback)))
    except (TypeError, ValueError):
        return fallback


def bool_setting(section, option, fallback):
    """Read a yes/no option, accepting the usual spellings."""
    value = setting(section, option, "yes" if fallback else "no")
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def greeting_part(hour=None):
    """Morning, afternoon, evening or night, split at sensible hours."""
    if hour is None:
        hour = time.localtime().tm_hour
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 21:
        return "Good evening"
    return "Good night"


def greeting_text(hour=None):
    """A small personal hello for the top of the window."""
    name = setting("general", "nickname", "").strip()
    if not name:
        name = "coder"
    return f"{greeting_part(hour)}, {name}"
