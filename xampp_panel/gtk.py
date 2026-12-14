"""GTK 3 imports, with the library versions pinned in one place."""

import gi

gi.require_version("Atk", "1.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import (  # noqa: E402
    Atk, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango,
)
