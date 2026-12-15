"""A small in-app viewer for the Apache, MySQL and ProFTPD logs."""

import os

from .gtk import GLib, Gtk, Pango

from .launchers import open_file_manager, open_path
from .logs import filter_lines, read_tail
from .modules import MODULES, module_log_paths


class LogViewer(Gtk.Dialog):
    """Tail, search and follow a service log without leaving the panel."""

    def __init__(self, parent, module_key=None):
        super().__init__(
            transient_for=parent,
            modal=False,
            title="Service logs",
        )
        self.set_default_size(780, 540)
        self.set_size_request(520, 360)
        self.current_path = None
        self.text = ""
        self._mtime = None
        self._tick_source = None

        close = self.add_button("Close", Gtk.ResponseType.CLOSE)
        close.get_style_context().add_class("btn")

        content = self.get_content_area()
        content.set_spacing(12)
        content.set_border_width(18)

        chooser = Gtk.Box(spacing=10)
        chooser.set_valign(Gtk.Align.CENTER)
        label = Gtk.Label(label="Service", xalign=0)
        label.get_style_context().add_class("field-label")
        self.combo = Gtk.ComboBoxText()
        self.combo.set_hexpand(False)
        for module in MODULES:
            self.combo.append(module.key, module.name)
        self.combo.set_active_id(module_key or MODULES[0].key)
        self.path_label = Gtk.Label(label="", xalign=0)
        self.path_label.get_style_context().add_class("hint")
        self.path_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.path_label.set_hexpand(True)
        chooser.pack_start(label, False, False, 0)
        chooser.pack_start(self.combo, False, False, 0)
        chooser.pack_start(self.path_label, True, True, 0)
        content.pack_start(chooser, False, False, 0)

        controls = Gtk.Box(spacing=10)
        filter_label = Gtk.Label(label="Filter", xalign=0)
        filter_label.get_style_context().add_class("field-label")
        self.filter = Gtk.Entry()
        self.filter.set_hexpand(True)
        self.filter.set_tooltip_text("Show only lines containing this text")
        self.filter.get_accessible().set_name("Filter the log lines")
        self.refresh_btn = Gtk.Button(label="Refresh")
        self.refresh_btn.get_style_context().add_class("btn")
        self.refresh_btn.get_style_context().add_class("sm")
        self.refresh_btn.set_focus_on_click(False)
        self.follow = Gtk.CheckButton(label="Follow")
        self.follow.set_active(True)
        self.follow.set_tooltip_text("Reload the log when it changes")
        controls.pack_start(filter_label, False, False, 0)
        controls.pack_start(self.filter, True, True, 0)
        controls.pack_start(self.refresh_btn, False, False, 0)
        controls.pack_start(self.follow, False, False, 0)
        content.pack_start(controls, False, False, 0)

        view = Gtk.TextView()
        view.set_editable(False)
        view.set_cursor_visible(False)
        view.set_monospace(True)
        view.set_wrap_mode(Gtk.WrapMode.NONE)
        view.set_left_margin(16)
        view.set_right_margin(16)
        view.set_top_margin(12)
        view.set_bottom_margin(12)
        view.get_style_context().add_class("console")
        self.buffer = view.get_buffer()

        scroller = Gtk.ScrolledWindow()
        scroller.get_style_context().add_class("console-scroll")
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.add(view)
        content.pack_start(scroller, True, True, 0)

        footer = Gtk.Box(spacing=10)
        self.status = Gtk.Label(label="", xalign=0)
        self.status.get_style_context().add_class("hint")
        self.status.set_hexpand(True)
        self.editor_btn = Gtk.Button(label="Open in editor")
        self.editor_btn.get_style_context().add_class("btn")
        self.editor_btn.get_style_context().add_class("sm")
        self.editor_btn.set_focus_on_click(False)
        self.folder_btn = Gtk.Button(label="Open folder")
        self.folder_btn.get_style_context().add_class("btn")
        self.folder_btn.get_style_context().add_class("sm")
        self.folder_btn.set_focus_on_click(False)
        footer.pack_start(self.status, True, True, 0)
        footer.pack_start(self.editor_btn, False, False, 0)
        footer.pack_start(self.folder_btn, False, False, 0)
        content.pack_start(footer, False, False, 0)

        self.combo.connect("changed", lambda *_: self._load())
        self.filter.connect("changed", lambda *_: self._render())
        self.refresh_btn.connect("clicked", lambda *_: self._load())
        self.editor_btn.connect("clicked", lambda *_: self._open_editor())
        self.folder_btn.connect("clicked", lambda *_: self._open_folder())
        self.connect("destroy", self._on_destroy)

        self.show_all()
        self._load()
        self._tick_source = GLib.timeout_add(2000, self._tick)

    # -- data --------------------------------------------------------------

    def _module(self):
        key = self.combo.get_active_id()
        return next((m for m in MODULES if m.key == key), MODULES[0])

    def _load(self):
        module = self._module()
        candidates = self._log_paths(module)
        self.current_path = candidates[0] if candidates else None
        if self.current_path is None:
            self.text = ""
            self._mtime = None
            self.path_label.set_text("No log file yet")
        else:
            self.text = read_tail(self.current_path)
            self.path_label.set_text(self.current_path)
            try:
                self._mtime = os.path.getmtime(self.current_path)
            except OSError:
                self._mtime = None
        self.editor_btn.set_sensitive(self.current_path is not None)
        self._render()

    @staticmethod
    def _log_paths(module):
        return [path for path in module_log_paths(module)
                if os.path.isfile(path)]

    def _render(self):
        filtered = filter_lines(self.text, self.filter.get_text())
        if not self.text:
            message = ("This service has not written a log yet.\n\n"
                       "Start it and check again.")
            self.buffer.set_text(message)
            self.status.set_text("")
            return
        self.buffer.set_text(filtered)
        total = len(self.text.splitlines())
        shown = len(filtered.splitlines()) if filtered else 0
        if self.filter.get_text().strip():
            self.status.set_text(f"{shown} of {total} lines match")
        else:
            self.status.set_text(f"{total} lines")

    def _tick(self):
        path = self.current_path
        if not self.follow.get_active() or path is None:
            return True
        if not self.get_visible():
            return True
        try:
            stamp = os.path.getmtime(path)
        except OSError:
            return True
        if stamp != self._mtime:
            self._load()
        return True

    def _open_editor(self):
        if self.current_path:
            open_path(self.current_path)

    def _open_folder(self):
        if self.current_path:
            open_file_manager(os.path.dirname(self.current_path))

    def _on_destroy(self, _widget):
        if self._tick_source is not None:
            GLib.source_remove(self._tick_source)
            self._tick_source = None
