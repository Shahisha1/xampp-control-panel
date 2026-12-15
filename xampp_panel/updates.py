"""Finding out whether a newer GitHub release exists."""

import json
import re
import urllib.error
import urllib.request

from . import __version__

REPO = "Shahisha1/xampp-control-panel"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
DAY = 24 * 60 * 60


def parse_version(text):
    """Turn ``v1.4.10`` into ``(1, 4, 10)``; empty for anything unusable."""
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(text or ""))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(candidate, current):
    """True when *candidate* is a later version than *current*."""
    left, right = parse_version(candidate), parse_version(current)
    if not left:
        return False
    if not right:
        return True
    size = max(len(left), len(right))
    padded = left + (0,) * (size - len(left))
    baseline = right + (0,) * (size - len(right))
    return padded > baseline


def check_due(last_check, now, interval=DAY):
    """True when the last successful look is old enough to try again."""
    try:
        last = int(last_check)
    except (TypeError, ValueError):
        return True
    return last <= 0 or now - last >= interval


def latest_release(timeout=6):
    """Return tag, version, notes and page URL for the latest release."""
    request = urllib.request.Request(
        LATEST_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "xampp-control-panel",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    version = tag[1:] if tag[:1] in ("v", "V") else tag
    if not parse_version(version):
        return None
    return {
        "tag": tag,
        "version": version,
        "url": payload.get("html_url") or "",
        "notes": payload.get("body") or "",
    }


def check_for_update(current=None, timeout=6):
    """Latest release with a ``newer`` flag, or None when offline."""
    info = latest_release(timeout=timeout)
    if info is None:
        return None
    info["current"] = current or __version__
    info["newer"] = is_newer(info["version"], info["current"])
    return info


def banner_text(info):
    """The one line shown in the update notice."""
    version = (info or {}).get("version")
    if not version:
        return ""
    return f"Version {version} is available \u2014 you have {__version__}."
