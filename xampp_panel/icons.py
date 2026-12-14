"""Loading the packaged SVG icon at the sizes the UI asks for."""

import os

from .config import APP_DIR, ICON_PATH
from .gtk import GdkPixbuf, GLib, Gtk


def load_icon(size):
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
            ICON_PATH, size, size, True)
    except GLib.Error:
        return None
    return Gtk.Image.new_from_pixbuf(pixbuf)


def asset_icon(name, theme="light", size=20):
    """Load one of the small line icons shipped with the panel."""
    for candidate_theme in (theme, "light", "dark"):
        path = os.path.join(
            APP_DIR, "assets", "icons", candidate_theme, name + ".svg")
        if os.path.isfile(path):
            try:
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    path, size, size, True)
            except GLib.Error:
                continue
    return None
