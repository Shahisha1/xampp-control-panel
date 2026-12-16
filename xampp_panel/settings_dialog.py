"""The settings dialog: nickname, editor, theme, updates and XAMPP root."""

import os
import threading

from .gtk import GLib, Gtk

from . import __version__
from .config import APP_NAME
from .settings import (
    bool_setting, save_settings, setting,
)
from .system import XAMPP_ROOT
from .theme import ACCENT_NAMES, CONSOLE_SIZES


def _section(title, subtitle=""):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    heading = Gtk.Label(label=title, xalign=0)
    heading.get_style_context().add_class("h2")
    box.pack_start(heading, False, False, 0)
    if subtitle:
        hint = Gtk.Label(label=subtitle, xalign=0)
        hint.get_style_context().add_class("hint")
        hint.set_line_wrap(True)
        box.pack_start(hint, False, False, 0)
    return box


def _field(label, widget, hint=""):
    row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
    caption = Gtk.Label(label=label, xalign=0)
    caption.get_style_context().add_class("field-label")
    row.pack_start(caption, False, False, 0)
    row.pack_start(widget, False, False, 0)
    if hint:
        hint_label = Gtk.Label(label=hint, xalign=0)
        hint_label.get_style_context().add_class("hint")
        hint_label.set_line_wrap(True)
        row.pack_start(hint_label, False, False, 0)
    return row


class SettingsDialog(Gtk.Dialog):
    """Edit the settings file without leaving the panel."""

    def __init__(self, parent, repair=None, check=None, on_saved=None):
        super().__init__(
            transient_for=parent,
            modal=True,
            title=f"{APP_NAME} settings",
        )
        self.set_default_size(620, 700)
        self.set_size_request(500, 460)
        self.repair = repair
        self.check = check
        self.on_saved = on_saved
        self._check_running = False
        self._destroyed = False

        cancel = self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        cancel.get_style_context().add_class("btn")
        save = self.add_button("Save", Gtk.ResponseType.OK)
        save.get_style_context().add_class("btn")
        save.get_style_context().add_class("primary")
        self.set_default_response(Gtk.ResponseType.OK)

        content = self.get_content_area()
        content.set_spacing(0)
        content.set_border_width(0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        content.pack_start(scroller, True, True, 0)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        body.set_border_width(20)
        scroller.add(body)

        title = Gtk.Label(label="Settings", xalign=0)
        title.get_style_context().add_class("page-title")
        body.pack_start(title, False, False, 0)

        general = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        general.get_style_context().add_class("sheet")
        general.pack_start(
            _section("General", "How the panel looks and who it greets."),
            False, False, 0)

        self.nickname = Gtk.Entry()
        self.nickname.set_text(setting("general", "nickname", ""))
        self.nickname.set_hexpand(True)
        self.nickname.set_activates_default(True)
        self.nickname.get_accessible().set_name("Nickname in the greeting")
        general.pack_start(_field(
            "Nickname", self.nickname,
            "Shown at the top of the window. Leave empty to use \u201ccoder\u201d."),
            False, False, 0)

        self.editor = Gtk.Entry()
        self.editor.set_text(setting("general", "editor", ""))
        self.editor.set_hexpand(True)
        self.editor.set_activates_default(True)
        self.editor.get_accessible().set_name("Editor command")
        general.pack_start(_field(
            "Editor", self.editor,
            "Used by the Config buttons, for example code, codium or kate."),
            False, False, 0)

        self.theme_combo = Gtk.ComboBoxText()
        self.theme_combo.append("light", "Light")
        self.theme_combo.append("dark", "Dark")
        self.theme_combo.set_active_id(
            "dark" if setting("general", "theme", "light") == "dark"
            else "light")
        general.pack_start(_field(
            "Theme", self.theme_combo,
            "Applies to the whole window."), False, False, 0)

        self.accent_combo = Gtk.ComboBoxText()
        for key, label in ACCENT_NAMES.items():
            self.accent_combo.append(key, label)
        accent = setting("general", "accent", "blue")
        self.accent_combo.set_active_id(
            accent if accent in ACCENT_NAMES else "blue")
        general.pack_start(_field(
            "Accent", self.accent_combo,
            "Used for buttons, links and highlights."), False, False, 0)

        self.console_combo = Gtk.ComboBoxText()
        for key, label in (("small", "Small"), ("medium", "Medium"),
                           ("large", "Large")):
            self.console_combo.append(key, label)
        size = setting("general", "console_size", "medium")
        self.console_combo.set_active_id(
            size if size in CONSOLE_SIZES else "medium")
        general.pack_start(_field(
            "Console text", self.console_combo,
            "Size of the log text and the collapsed preview."),
            False, False, 0)
        body.pack_start(general, False, False, 0)

        updates = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        updates.get_style_context().add_class("sheet")
        updates.pack_start(_section(
            "Updates", "The panel checks GitHub releases for you."),
            False, False, 0)

        self.auto_updates = Gtk.CheckButton(
            label="Check for updates automatically")
        self.auto_updates.set_active(bool_setting("updates", "enabled", True))
        self.auto_updates.set_tooltip_text(
            "Look for a newer release once a day when the panel starts")
        updates.pack_start(self.auto_updates, False, False, 0)

        check_row = Gtk.Box(spacing=10)
        check_row.set_valign(Gtk.Align.CENTER)
        self.check_btn = Gtk.Button(label="Check now")
        self.check_btn.get_style_context().add_class("btn")
        self.check_btn.get_style_context().add_class("sm")
        self.check_btn.set_focus_on_click(False)
        self.check_status = Gtk.Label(
            label=f"You are running version {__version__}.", xalign=0)
        self.check_status.get_style_context().add_class("hint")
        self.check_status.set_hexpand(True)
        self.check_status.set_line_wrap(True)
        check_row.pack_start(self.check_btn, False, False, 0)
        check_row.pack_start(self.check_status, True, True, 0)
        updates.pack_start(check_row, False, False, 0)
        body.pack_start(updates, False, False, 0)

        system = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        system.get_style_context().add_class("sheet")
        system.pack_start(_section(
            "XAMPP installation",
            "Where the panel looks for services, logs and htdocs."),
            False, False, 0)

        self.root = Gtk.Entry()
        self.root.set_text(setting("general", "xampp_root", "") or XAMPP_ROOT)
        self.root.set_hexpand(True)
        self.root.set_activates_default(True)
        self.root.get_accessible().set_name("XAMPP installation folder")
        system.pack_start(_field(
            "XAMPP folder", self.root,
            "Changing this takes effect after the panel restarts."),
            False, False, 0)

        repair_row = Gtk.Box(spacing=10)
        repair_row.set_valign(Gtk.Align.CENTER)
        self.repair_btn = Gtk.Button(label="Repair service setup")
        self.repair_btn.get_style_context().add_class("btn")
        self.repair_btn.get_style_context().add_class("sm")
        self.repair_btn.set_focus_on_click(False)
        self.repair_status = Gtk.Label(
            label="Restores passwordless start and stop if sudo rules are missing.",
            xalign=0)
        self.repair_status.get_style_context().add_class("hint")
        self.repair_status.set_hexpand(True)
        self.repair_status.set_line_wrap(True)
        repair_row.pack_start(self.repair_btn, False, False, 0)
        repair_row.pack_start(self.repair_status, True, True, 0)
        system.pack_start(repair_row, False, False, 0)
        body.pack_start(system, False, False, 0)
        if self.repair is None:
            self.repair_btn.set_sensitive(False)

        self.error = Gtk.Label(label="", xalign=0)
        self.error.get_style_context().add_class("field-error")
        self.error.set_line_wrap(True)
        self.error.set_no_show_all(True)
        body.pack_start(self.error, False, False, 0)

        self.check_btn.connect("clicked", lambda *_: self._check_now())
        self.repair_btn.connect("clicked", lambda *_: self._repair())
        self.show_all()
        self.error.hide()
        self.nickname.select_region(0, 0)
        self.connect("destroy", self._on_destroy)

    # -- actions -----------------------------------------------------------

    def _show_error(self, text):
        self.error.set_text(text)
        self.error.show()

    def save(self):
        """Write the fields; return False and explain when they are wrong."""
        root = self.root.get_text().strip()
        if not root or not os.path.isfile(os.path.join(root, "xampp")):
            self._show_error(
                "That folder does not contain the XAMPP launcher "
                "(xampp). Pick the installation folder, usually /opt/lampp.")
            return False
        changes = {
            ("general", "nickname"): self.nickname.get_text().strip(),
            ("general", "editor"): self.editor.get_text().strip(),
            ("general", "theme"): self.theme_combo.get_active_id() or "light",
            ("general", "accent"): self.accent_combo.get_active_id() or "blue",
            ("general", "console_size"):
                self.console_combo.get_active_id() or "medium",
            ("general", "xampp_root"): root,
            ("updates", "enabled"):
                "yes" if self.auto_updates.get_active() else "no",
        }
        if not save_settings(changes):
            self._show_error("Could not write the settings file.")
            return False
        if self.on_saved is not None:
            self.on_saved()
        return True

    def _check_now(self):
        if self.check is None or self._check_running:
            return
        self._check_running = True
        self.check_btn.set_sensitive(False)
        self.check_status.set_text("Checking GitHub\u2026")

        def done(info):
            if self._destroyed:
                return
            self._check_running = False
            self.check_btn.set_sensitive(True)
            if info is None:
                self.check_status.set_text(
                    "Could not reach GitHub. Check your connection.")
            elif info.get("newer"):
                self.check_status.set_text(
                    f"Version {info['version']} is available.")
            else:
                self.check_status.set_text(
                    "You are running the latest version.")

        if not self.check(done):
            self._check_running = False
            self.check_btn.set_sensitive(True)
            self.check_status.set_text("A check is already running.")

    def _repair(self):
        if self.repair is None:
            return
        self.repair_btn.set_sensitive(False)
        self.repair_status.set_text("Requesting administrator rights\u2026")

        def work():
            try:
                ok, text = self.repair()
            except Exception as exc:  # keep the dialog usable
                ok, text = False, str(exc)
            GLib.idle_add(self._repair_done, ok, text)

        threading.Thread(target=work, daemon=True).start()

    def _repair_done(self, ok, text):
        if self._destroyed:
            return False
        self.repair_btn.set_sensitive(True)
        if ok:
            self.repair_status.set_text(
                "Service control repaired. Start and stop now work "
                "without a password.")
        else:
            last = ""
            if text:
                last = [line for line in str(text).splitlines()
                        if line.strip()][-1]
            self.repair_status.set_text(
                "Repair failed." + (f" {last}" if last else ""))
        return False

    def _on_destroy(self, _widget):
        self._destroyed = True
