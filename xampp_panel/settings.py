"""Settings file access and the greeting shown at the top of the window."""

import configparser
import time

from .config import SETTINGS_PATH


def load_settings():
    parser = configparser.ConfigParser()
    try:
        parser.read(SETTINGS_PATH)
    except (configparser.Error, OSError):
        pass
    return parser


SETTINGS = load_settings()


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
