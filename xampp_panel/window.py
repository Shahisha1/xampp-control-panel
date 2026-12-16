"""The main window: header, module rows, tools, console and footer."""

import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import warnings

import cairo

from .gtk import Gdk, GdkPixbuf, GLib, Gtk, Pango

from . import __version__, updates
from .config import (
    APP_DIR,
    APP_NAME,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    DEVNULL,
    ICON_PATH,
    MYSQL_STOP_HELPER,
    SETTINGS_DIR,
    SETTINGS_PATH,
)
from .icons import asset_icon, load_icon
from .launchers import (
    mysql_console_command,
    notify,
    open_file_manager,
    open_path,
    open_terminal,
    open_url,
)
from .logview import LogViewer
from .modules import MODULES
from .privileged import ask_password, repair_permissions, run_user, sudo_run
from .settings import (
    bool_setting, greeting_text, int_setting, load_settings, save_settings,
    setting,
)
from .settings_dialog import SettingsDialog
from .system import (
    XAMPP_CMD,
    XAMPP_ROOT,
    human_duration,
    mysql_socket,
    pid_uptime,
    port_open,
    primary_pid,
    read_pids,
    wait_for_exit,
    xampp_version,
)
from .theme import (
    ACCENTS, CONSOLE_SIZES, PALETTES, _css_rgba, _rounded, build_css,
    palette_for,
)
from .widgets import (
    ModuleRow, layout_mode_for_width, page_margin_for_width,
)


class Panel(Gtk.ApplicationWindow):
    def __init__(self, application):
        super().__init__(
            application=application,
            title=f"{APP_NAME} v{__version__}",
        )
        self.set_default_size(
            int_setting("window", "width", DEFAULT_WIDTH),
            int_setting("window", "height", DEFAULT_HEIGHT),
        )
        self.set_size_request(900, 620)
        self.version = xampp_version()
        self.busy = False
        self._syncing = False
        self.rows = {}
        self.previous = {}
        self.first_refresh = True
        self._last_open = {}
        self.theme = setting("general", "theme", "light")
        if self.theme not in PALETTES:
            self.theme = "light"
        self.accent = setting("general", "accent", "blue")
        if self.accent not in ACCENTS[self.theme]:
            self.accent = "blue"
        self.console_size = setting("general", "console_size", "medium")
        if self.console_size not in CONSOLE_SIZES:
            self.console_size = "medium"
        self._css_provider = None
        self._veils = []
        self._fade = None
        self._fade_alpha = 0.0
        self.console_collapsed = False
        self.tool_icons = []
        self.tool_aligns = []
        self.state_running = False
        self._page_margin = 44
        self._initial_row_mode = layout_mode_for_width(
            int_setting("window", "width", DEFAULT_WIDTH))
        self._expected_stops = set()
        self._busy_ports = {}
        self._problem_module = None
        self._update_info = None
        self._update_check_running = False
        self._destroyed = False

        if os.path.exists(ICON_PATH):
            try:
                self.set_icon_from_file(ICON_PATH)
            except GLib.Error:
                pass

        self._apply_css()
        self._build()
        self.show_all()
        # Do not paint a focus rectangle until the keyboard is actually used.
        self.set_focus_visible(False)
        self._refresh(initial=True)
        GLib.idle_add(self._scroll_page_to_top)
        GLib.timeout_add_seconds(2, self._tick)
        GLib.timeout_add(2500, self._startup_update_check)

        self.connect("key-press-event", self._on_key)
        self.connect("window-state-event", self._on_window_state)
        self.connect("size-allocate", self._on_size_allocate)
        self.connect("destroy", self._on_destroy)

    # -- chrome ------------------------------------------------------------

    def _build(self):
        self.set_titlebar(self._veiled(self._build_titlebar()))

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroller = Gtk.ScrolledWindow()
        self.scroller = scroller
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
        content.get_style_context().add_class("page")
        content.set_margin_start(self._page_margin)
        content.set_margin_end(self._page_margin)
        content.set_margin_top(18)
        content.set_margin_bottom(12)
        self.page = content
        content.pack_start(self._build_header(), False, False, 0)
        content.pack_start(self._build_notice(), False, False, 0)
        content.pack_start(self._build_problem(), False, False, 0)
        content.pack_start(self._build_modules(), False, False, 0)
        content.pack_start(self._build_tools(), False, False, 0)
        content.pack_start(self._build_console(), True, True, 0)
        scroller.add(content)
        outer.pack_start(scroller, True, True, 0)
        # The footer stays put. Only the page above it scrolls.
        self.footer = self._build_footer()
        self.footer.set_margin_start(self._page_margin)
        self.footer.set_margin_end(self._page_margin)
        outer.pack_start(self.footer, False, False, 0)
        self.add(self._veiled(outer))

    # -- theme cross-fade --------------------------------------------------

    def _veiled(self, child):
        """Wrap *child* so a picture of its old look can fade out over it."""
        overlay = Gtk.Overlay()
        overlay.add(child)
        veil = Gtk.DrawingArea()
        veil.set_no_show_all(True)
        veil.connect("draw", self._draw_veil)
        overlay.add_overlay(veil)
        overlay.set_overlay_pass_through(veil, True)
        self._veils.append((child, veil))
        veil.picture = None
        return overlay

    def _draw_veil(self, veil, ctx):
        if veil.picture is not None:
            ctx.set_source_surface(veil.picture, 0, 0)
            ctx.paint_with_alpha(self._fade_alpha)
        return False

    def _snapshot(self):
        """Picture the window as it looks now, before the styles change."""
        settings = Gtk.Settings.get_default()
        if (not self.get_realized() or (settings is not None and not
                settings.get_property("gtk-enable-animations"))):
            return False
        background = _css_rgba(palette_for(self.theme, self.accent)["bg"])
        for child, veil in self._veils:
            scale = child.get_scale_factor()
            picture = cairo.ImageSurface(
                cairo.FORMAT_ARGB32,
                max(1, child.get_allocated_width() * scale),
                max(1, child.get_allocated_height() * scale))
            picture.set_device_scale(scale, scale)
            ctx = cairo.Context(picture)
            ctx.set_source_rgba(*background)
            ctx.paint()
            # GTK refuses to draw a widget that is still awaiting layout.
            child.size_allocate(child.get_allocation())
            child.draw(ctx)
            veil.picture = picture
        return True

    def _fade_out(self, duration=0.32):
        if self._fade is not None:
            self.remove_tick_callback(self._fade)
        self._fade_alpha = 1.0
        for _child, veil in self._veils:
            veil.show()
            veil.queue_draw()
        started = None

        def step(*_args):
            nonlocal started
            # Start counting at the first painted frame, after the restyle.
            started = started or time.monotonic()
            elapsed = min(1.0, (time.monotonic() - started) / duration)
            self._fade_alpha = 1 - elapsed * elapsed * (3 - 2 * elapsed)
            for _child, veil in self._veils:
                veil.queue_draw()
            if elapsed < 1.0:
                return True
            for _child, veil in self._veils:
                veil.hide()
                veil.picture = None
            self._fade = None
            self._apply_css()  # transitions back on
            return False

        self._fade = self.add_tick_callback(step)

    def _scroll_page_to_top(self):
        adjustment = self.scroller.get_vadjustment()
        if adjustment is not None:
            adjustment.set_value(adjustment.get_lower())
        return False

    def _build_header(self):
        box = Gtk.Box(spacing=16)
        box.set_margin_top(4)
        box.set_margin_bottom(2)

        icon = load_icon(52)
        if icon is not None:
            icon.set_valign(Gtk.Align.CENTER)
            box.pack_start(icon, False, False, 0)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        titles.set_valign(Gtk.Align.CENTER)

        self.greet = Gtk.Label(label=greeting_text(), xalign=0)
        self.greet.get_style_context().add_class("greeting")

        version_text = (
            f"XAMPP for Linux {self.version}" if self.version
            else "XAMPP for Linux")
        title = Gtk.Label(label=version_text, xalign=0)
        title.get_style_context().add_class("page-title")

        state = Gtk.Box(spacing=6)
        state.set_valign(Gtk.Align.CENTER)
        state.get_style_context().add_class("status")
        self.summary_chip = state

        self.state_glyph = Gtk.Image()
        pixbuf = asset_icon("minus-off", self.theme, 16)
        if pixbuf is not None:
            self.state_glyph.set_from_pixbuf(pixbuf)
        self.state_glyph.get_style_context().add_class("summary-glyph")
        self.state_spinner = Gtk.Spinner()
        self.state_badge = Gtk.Stack()
        self.state_badge.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.state_badge.set_transition_duration(160)
        self.state_badge.add_named(self.state_glyph, "glyph")
        self.state_badge.add_named(self.state_spinner, "busy")
        self.state_badge.set_valign(Gtk.Align.CENTER)

        self.state_label = Gtk.Label(label="Checking\u2026", xalign=0)
        self.state_label.get_style_context().add_class("summary-strong")
        self.uptime_label = Gtk.Label(label="", xalign=0)
        self.uptime_label.get_style_context().add_class("summary-up")

        state.pack_start(self.state_badge, False, False, 0)
        state.pack_start(self.state_label, False, False, 0)

        summary_row = Gtk.Box(spacing=7)
        summary_row.set_valign(Gtk.Align.CENTER)
        summary_row.pack_start(state, False, False, 0)
        summary_row.pack_start(self.uptime_label, False, False, 0)

        titles.pack_start(self.greet, False, False, 0)
        titles.pack_start(title, False, False, 0)
        titles.pack_start(summary_row, False, False, 0)
        box.pack_start(titles, True, True, 0)

        actions = Gtk.Box(spacing=8)
        actions.set_valign(Gtk.Align.CENTER)

        self.theme_btn = Gtk.Button()
        self.theme_moon = Gtk.Image()
        self.theme_sun = Gtk.Image()
        self.theme_stack = Gtk.Stack()
        self.theme_stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE)
        self.theme_stack.set_transition_duration(260)
        self.theme_stack.add_named(self.theme_moon, "moon")
        self.theme_stack.add_named(self.theme_sun, "sun")
        self.theme_stack.set_valign(Gtk.Align.CENTER)
        self.theme_btn.add(self.theme_stack)
        self.theme_btn.get_accessible().set_name("Toggle light or dark theme")
        self.theme_btn.get_style_context().add_class("btn")
        self.theme_btn.get_style_context().add_class("icon")
        self.theme_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.theme_btn.set_focus_on_click(False)
        self.theme_btn.connect("clicked", lambda *_: self._toggle_theme())

        refresh = Gtk.Button()
        refresh_image = Gtk.Image()
        pixbuf = asset_icon("refresh", self.theme, 18)
        if pixbuf is not None:
            refresh_image.set_from_pixbuf(pixbuf)
        self.refresh_image = refresh_image
        self.tool_icons.append((refresh_image, "refresh", 18))
        refresh.set_image(refresh_image)
        refresh.get_style_context().add_class("btn")
        refresh.get_style_context().add_class("icon")
        refresh.set_relief(Gtk.ReliefStyle.NONE)
        refresh.set_focus_on_click(False)
        refresh.set_tooltip_text("Refresh service status (F5)")
        refresh.get_accessible().set_name("Refresh service status")
        refresh.connect("clicked", lambda *_: self._refresh())

        self.stop_all_btn = Gtk.Button(label="Stop all")
        self.stop_all_btn.get_style_context().add_class("btn")
        self.stop_all_btn.get_style_context().add_class("lg")
        self.stop_all_btn.set_tooltip_text("Stop Apache, MySQL and ProFTPD")
        self.stop_all_btn.set_focus_on_click(False)
        self.stop_all_btn.connect("clicked", lambda *_: self._stop_all())

        self.start_all_btn = Gtk.Button(label="Start all")
        self.start_all_btn.get_style_context().add_class("btn")
        self.start_all_btn.get_style_context().add_class("lg")
        self.start_all_btn.get_style_context().add_class("primary")
        self.start_all_btn.set_tooltip_text(
            "Start Apache, MySQL and ProFTPD")
        self.start_all_btn.set_focus_on_click(False)
        self.start_all_btn.connect("clicked", lambda *_: self._start_all())

        actions.pack_start(self.theme_btn, False, False, 0)
        actions.pack_start(refresh, False, False, 0)
        actions.pack_start(self.stop_all_btn, False, False, 0)
        actions.pack_start(self.start_all_btn, False, False, 0)
        box.pack_end(actions, False, False, 0)
        self._update_theme_button()
        return box

    def _build_notice(self):
        box = Gtk.Box(spacing=12)
        box.get_style_context().add_class("notice")
        box.set_no_show_all(True)

        icon = self._asset_image("download", 18)
        if icon is not None:
            icon.set_valign(Gtk.Align.CENTER)
            box.pack_start(icon, False, False, 0)

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_valign(Gtk.Align.CENTER)
        self.notice_label = Gtk.Label(label="", xalign=0)
        self.notice_label.get_style_context().add_class("notice-text")
        self.notice_sub = Gtk.Label(
            label="The updater installs it in place and restarts the panel.",
            xalign=0)
        self.notice_sub.get_style_context().add_class("notice-sub")
        text.pack_start(self.notice_label, False, False, 0)
        text.pack_start(self.notice_sub, False, False, 0)
        box.pack_start(text, True, True, 0)

        later = Gtk.Button(label="Later")
        later.get_style_context().add_class("btn")
        later.get_style_context().add_class("sm")
        later.get_style_context().add_class("ghost")
        later.get_style_context().add_class("quiet")
        later.set_relief(Gtk.ReliefStyle.NONE)
        later.set_focus_on_click(False)
        later.set_valign(Gtk.Align.CENTER)
        later.set_tooltip_text("Hide this until a newer release appears")
        later.connect("clicked", lambda *_: self._dismiss_update_notice())

        update = Gtk.Button(label="Update now")
        update.get_style_context().add_class("btn")
        update.get_style_context().add_class("sm")
        update.get_style_context().add_class("primary")
        update.set_focus_on_click(False)
        update.set_valign(Gtk.Align.CENTER)
        update.set_tooltip_text("Install the latest release")
        update.connect("clicked", lambda *_: self._install_update())

        box.pack_start(later, False, False, 0)
        box.pack_start(update, False, False, 0)
        self.notice = box
        return box

    def _relayout_page(self):
        """Lay the page out again after a notice appears or disappears.

        As with the service rows, a queued resize inside the scrolled page
        does not always reach the window, so ask for one directly.
        """
        def run():
            if not self._destroyed:
                self.queue_resize()
                self.check_resize()
            return False

        GLib.idle_add(run)

    # -- start problems ----------------------------------------------------

    def _build_problem(self):
        box = Gtk.Box(spacing=12)
        box.get_style_context().add_class("notice")
        box.set_no_show_all(True)

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_valign(Gtk.Align.CENTER)
        self.problem_label = Gtk.Label(label="", xalign=0)
        self.problem_label.get_style_context().add_class("notice-text")
        self.problem_sub = Gtk.Label(label="", xalign=0)
        self.problem_sub.get_style_context().add_class("notice-sub")
        self.problem_sub.set_line_wrap(True)
        text.pack_start(self.problem_label, False, False, 0)
        text.pack_start(self.problem_sub, False, False, 0)
        box.pack_start(text, True, True, 0)

        for label, classes, callback in (
                ("Dismiss", ("ghost", "quiet"), self._hide_problem),
                ("View log", ("primary",), self._view_problem_log)):
            button = Gtk.Button(label=label)
            for name in ("btn", "sm") + classes:
                button.get_style_context().add_class(name)
            button.set_focus_on_click(False)
            button.set_valign(Gtk.Align.CENTER)
            button.connect("clicked", lambda _b, run=callback: run())
            box.pack_start(button, False, False, 0)
        self.problem = box
        return box

    def _check_ports(self, module):
        """Warn when another program already holds a port *module* needs."""
        taken = [port for port in module.ports if port_open(port)]
        self._busy_ports[module.key] = taken
        if taken:
            self._log(f"{module.name}: {self._ports_message(taken)}",
                      "err", module.key)

    @staticmethod
    def _ports_message(ports):
        names = " and ".join(str(port) for port in ports)
        if len(ports) == 1:
            return f"Port {names} is already in use by another program."
        return f"Ports {names} are already in use by another program."

    def _verify_start(self, module):
        """A little after a start, say so if the service is not running."""
        if self._destroyed or module.key in self._expected_stops:
            return False
        if self._status(module)[0]:
            if self._problem_module is module:
                self._hide_problem()
            return False
        taken = self._busy_ports.get(module.key)
        self._problem_module = module
        self.problem_label.set_text(f"{module.name} did not start")
        self.problem_sub.set_text(
            self._ports_message(taken) if taken
            else "The log may show why.")
        self.problem.set_no_show_all(False)
        self.problem.show_all()
        self._relayout_page()
        return False

    def _hide_problem(self):
        self._problem_module = None
        self.problem.hide()
        self._relayout_page()

    def _view_problem_log(self):
        module = self._problem_module
        if module is not None:
            self._hide_problem()
            self._open_logs(module)

    def _show_update_notice(self, info, force=False):
        if not info or not info.get("newer"):
            return
        if not force and setting("updates", "skipped", "") == info.get("version"):
            return
        self._update_info = info
        self.notice_label.set_text(updates.banner_text(info))
        # The box starts with no-show-all so the first window show does not
        # reveal an empty notice. Allow recursion again before showing it.
        self.notice.set_no_show_all(False)
        self.notice.show_all()
        self._relayout_page()

    def _dismiss_update_notice(self):
        version = (self._update_info or {}).get("version", "")
        if version:
            save_settings({("updates", "skipped"): version})
        self.notice.hide()

    def _install_update(self):
        self.notice.hide()
        self._open_updater()

    @staticmethod
    def _hairline():
        line = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        line.get_style_context().add_class("hairline")
        return line

    def _build_titlebar(self):
        header = Gtk.HeaderBar()
        header.set_show_close_button(False)
        header.set_decoration_layout("")
        header.set_title(APP_NAME)

        title_box = Gtk.Box(spacing=10)
        icon = load_icon(20)
        if icon is not None:
            title_box.pack_start(icon, False, False, 0)
        label = Gtk.Label(label=f"{APP_NAME} v{__version__}")
        label.get_style_context().add_class("titletext")
        title_box.pack_start(label, False, False, 0)
        header.set_custom_title(title_box)

        self.max_btn = self._win_button(
            "\u25a1", None, self._toggle_max, "Maximize")
        close_btn = self._win_button(
            "\u2715", "closebtn", self.close, "Close")
        min_btn = self._win_button(
            "\u2500", None, self.iconify, "Minimize")
        header.pack_end(close_btn)
        header.pack_end(self.max_btn)
        header.pack_end(min_btn)

        header.connect("button-press-event", self._on_header_press)
        return header

    @staticmethod
    def _win_button(glyph, css_class, callback, tip):
        button = Gtk.Button(label=glyph)
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_tooltip_text(tip)
        button.get_style_context().add_class("winbtn")
        if css_class:
            button.get_style_context().add_class(css_class)
        button.connect("clicked", lambda *_: callback())
        return button

    def _on_header_press(self, _widget, event):
        if (event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS
                and event.button == 1):
            self._toggle_max()
            return True
        return False

    def _toggle_max(self):
        if self.is_maximized():
            self.unmaximize()
        else:
            self.maximize()

    def _on_window_state(self, _widget, event):
        if event.changed_mask & Gdk.WindowState.MAXIMIZED:
            maximized = bool(event.new_window_state & Gdk.WindowState.MAXIMIZED)
            self.max_btn.set_label("\u2750" if maximized else "\u25a1")
            self.max_btn.set_tooltip_text(
                "Restore" if maximized else "Maximize")

    def _on_key(self, _widget, event):
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if event.keyval == Gdk.KEY_F5:
            self._refresh()
            return True
        if ctrl and event.keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            self.close()
            return True
        if ctrl and event.keyval in (Gdk.KEY_l, Gdk.KEY_L):
            self._clear_log()
            return True
        return False

    def _on_size_allocate(self, _widget, allocation):
        width = allocation.width
        margin = page_margin_for_width(width)
        if margin == self._page_margin:
            return
        self._page_margin = margin
        self.page.set_margin_start(margin)
        self.page.set_margin_end(margin)
        self.footer.set_margin_start(margin)
        self.footer.set_margin_end(margin)
        # Narrow windows keep the design's flush-left tool labels. On a wide
        # window the tiles are much larger than their labels, so centre them.
        centred = width >= 1400
        for align in self.tool_aligns:
            align.set(0.5 if centred else 0.0, 0.5,
                      0.0 if centred else 1.0, 0.0)

    def _on_destroy(self, _widget):
        self._destroyed = True
        width, height = self.get_size()
        if width <= 1 or height <= 1:
            return
        parser = load_settings()
        if not parser.has_section("window"):
            parser.add_section("window")
        parser.set("window", "width", str(width))
        parser.set("window", "height", str(height))
        if not parser.has_section("general"):
            parser.add_section("general")
        parser.set("general", "theme", self.theme)
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
                parser.write(handle)
        except OSError:
            pass

    def _build_modules(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Services", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.get_style_context().add_class("panel")

        for index, module in enumerate(MODULES):
            row = ModuleRow(
                module, self.theme, self._initial_row_mode, self.accent)
            self.rows[module.key] = row

            if index:
                line = self._hairline()
                panel.pack_start(line, False, False, 0)

            panel.pack_start(row.box, False, False, 0)

            row.admin_btn.connect(
                "clicked", lambda _b, m=module: self._admin(m))
            row.config_btn.connect(
                "clicked", lambda _b, m=module: self._open_config(m))
            row.logs_btn.connect(
                "clicked", lambda _b, m=module: self._open_logs(m))
            row.switch.connect("state-set", self._on_switch, module)

        wrapper.pack_start(panel, False, False, 0)
        return wrapper

    def _build_tools(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        head = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Tools", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        panel = Gtk.Box(spacing=6)
        panel.set_homogeneous(True)
        panel.get_style_context().add_class("panel")
        panel.get_style_context().add_class("tools")

        specs = (
            ("Netstat", "netstat", self._show_netstat,
             "Show listening TCP ports"),
            ("Shell", "shell", self._open_shell,
             "Open a terminal with XAMPP's php and mysql tools on PATH"),
            ("MySQL", "mysql", self._open_mysql_console,
             "Open the XAMPP MySQL console as root"),
            ("phpMyAdmin", "phpmyadmin",
             lambda: self._open_web("http://127.0.0.1/phpmyadmin/"),
             "Open phpMyAdmin"),
            ("localhost", "explorer",
             lambda: self._open_web("http://localhost/"),
             "Open your site at http://localhost/ in the browser"),
            ("htdocs", "files",
             lambda: self._open_dir(
                 os.path.join(XAMPP_ROOT, "htdocs")),
             "Open the htdocs folder in the file manager"),
        )
        for label, icon, callback, tip in specs:
            panel.pack_start(
                self._tool_button(label, icon, callback, tip),
                True, True, 0)

        wrapper.pack_start(panel, False, False, 0)
        return wrapper

    def _tool_button(self, label, icon, callback, tip):
        button = Gtk.Button()
        button.get_style_context().add_class("tool")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_tooltip_text(tip)

        content = Gtk.Box(spacing=7)
        content.set_valign(Gtk.Align.CENTER)
        content.set_halign(Gtk.Align.START)
        image = self._asset_image(icon, 18)
        if image is not None:
            content.pack_start(image, False, False, 0)
        text = Gtk.Label(label=label)
        text.set_ellipsize(Pango.EllipsizeMode.END)
        text.get_style_context().add_class("tool")
        content.pack_start(text, False, False, 0)
        # Gtk.Alignment keeps tile content flush left like the design.  It is
        # marked deprecated for GTK 4 portability, but still the correct tool
        # for a GTK 3 button child here.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            align = Gtk.Alignment.new(0.0, 0.5, 1.0, 0.0)
        align.add(content)
        button.add(align)
        self.tool_aligns.append(align)
        button.connect("clicked", lambda *_: callback())
        return button

    def _build_console(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        wrapper.set_vexpand(True)
        self.console_wrapper = wrapper

        head = Gtk.Box(spacing=6)
        heading = Gtk.Label(label="Console", xalign=0)
        heading.get_style_context().add_class("h2")
        head.pack_start(heading, False, False, 0)

        self.clear_btn = Gtk.Button(label="Clear")
        self.clear_btn.get_style_context().add_class("btn")
        self.clear_btn.get_style_context().add_class("sm")
        self.clear_btn.get_style_context().add_class("ghost")
        self.clear_btn.get_style_context().add_class("quiet")
        self.clear_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.clear_btn.set_focus_on_click(False)
        self.clear_btn.set_tooltip_text("Clear the console (Ctrl+L)")
        self.clear_btn.connect("clicked", lambda *_: self._clear_log())
        head.pack_start(self.clear_btn, False, False, 0)

        self.collapse_btn = Gtk.Button()
        self.collapse_image = Gtk.Image()
        pixbuf = asset_icon("chevron-up", self.theme, 14)
        if pixbuf is not None:
            self.collapse_image.set_from_pixbuf(pixbuf)
        self.collapse_btn.set_image(self.collapse_image)
        self.collapse_btn.get_style_context().add_class("btn")
        self.collapse_btn.get_style_context().add_class("sm")
        self.collapse_btn.get_style_context().add_class("icon")
        self.collapse_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.collapse_btn.set_focus_on_click(False)
        self.collapse_btn.set_tooltip_text("Hide console output")
        self.collapse_btn.get_accessible().set_name("Hide console output")
        self.collapse_btn.connect("clicked", lambda *_: self._toggle_console())

        self.copy_btn = Gtk.Button()
        copy_box = Gtk.Box(spacing=7)
        copy_box.set_valign(Gtk.Align.CENTER)
        self.copy_icon = Gtk.Stack()
        self.copy_icon.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.copy_icon.set_transition_duration(220)
        self.copy_plain = Gtk.Image()
        self.copy_done = Gtk.Image()
        self.copy_icon.add_named(self.copy_plain, "copy")
        self.copy_icon.add_named(self.copy_done, "check")
        for image, name in ((self.copy_plain, "copy"), (self.copy_done, "check")):
            pixbuf = asset_icon(name, self.theme, 14)
            if pixbuf is not None:
                image.set_from_pixbuf(pixbuf)
        self.copy_icon.set_visible_child_name("copy")
        copy_box.pack_start(self.copy_icon, False, False, 0)
        self.copy_label = Gtk.Label(label="Copy")
        copy_box.pack_start(self.copy_label, False, False, 0)
        self.copy_btn.add(copy_box)
        self.copy_btn.get_style_context().add_class("btn")
        self.copy_btn.get_style_context().add_class("sm")
        self.copy_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.copy_btn.set_focus_on_click(False)
        self.copy_btn.set_tooltip_text("Copy the console text")
        self.copy_btn.get_accessible().set_name("Copy the console text")
        self.copy_btn.connect("clicked", lambda *_: self._copy_log())

        head.pack_end(self.collapse_btn, False, False, 0)
        head.pack_end(self.copy_btn, False, False, 0)
        wrapper.pack_start(head, False, False, 0)

        self.logview = Gtk.TextView()
        self.logview.set_editable(False)
        self.logview.set_cursor_visible(False)
        self.logview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.logview.set_left_margin(18)
        self.logview.set_right_margin(18)
        self.logview.set_top_margin(16)
        self.logview.set_bottom_margin(16)
        self.logview.set_pixels_above_lines(2)
        self.logview.set_pixels_below_lines(2)
        self.logview.get_style_context().add_class("console")
        self.logbuf = self.logview.get_buffer()
        self.log_tags = {}
        for name in ("ts", "mod", "ok", "err", "stop"):
            self.log_tags[name] = self.logbuf.create_tag(name)
        self._style_log_tags()
        self._last_log = None

        self.console_scroller = Gtk.ScrolledWindow()
        self.console_scroller.get_style_context().add_class("console-scroll")
        self.console_scroller.set_policy(
            Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.console_scroller.set_size_request(-1, 120)
        self.console_scroller.add(self.logview)

        self.console_stack = Gtk.Stack()
        self.console_stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE)
        self.console_stack.set_transition_duration(200)
        self.console_stack.set_vexpand(True)
        self.console_stack.add_named(self.console_scroller, "log")
        self.console_stack.add_named(self._build_console_empty(), "empty")
        self.console_stack.set_visible_child_name("empty")

        self.console_overlay = Gtk.Overlay()
        self.console_overlay.add(self.console_stack)
        self.mask_top = self._console_mask(top=True)
        self.mask_bottom = self._console_mask(top=False)
        self.console_overlay.add_overlay(self.mask_top)
        self.console_overlay.add_overlay(self.mask_bottom)
        wrapper.pack_start(self.console_overlay, True, True, 0)

        self.peekbar = Gtk.EventBox()
        self.peekbar.get_style_context().add_class("peekbar")
        self.peekbar.set_visible_window(True)
        peek = Gtk.Box(spacing=10)
        peek.set_margin_start(18)
        peek.set_margin_end(18)
        peek.set_margin_top(9)
        peek.set_margin_bottom(9)
        self.peek_time = Gtk.Label(label="", xalign=0)
        self.peek_time.get_style_context().add_class("peek")
        self.peek_time.get_style_context().add_class("peek-dim")
        self.peek_head = Gtk.Label(label="No output yet", xalign=0)
        self.peek_head.get_style_context().add_class("peek")
        self.peek_head.set_ellipsize(Pango.EllipsizeMode.END)
        self.peek_tail = Gtk.Label(label="", xalign=0)
        self.peek_tail.get_style_context().add_class("peek")
        tail = Gtk.Box(spacing=0)
        tail.pack_start(self.peek_head, True, True, 0)
        tail.pack_start(self.peek_tail, False, False, 0)
        peek.pack_start(self.peek_time, False, False, 0)
        peek.pack_start(tail, True, True, 0)
        self.peekbar.add(peek)
        self.peekbar.set_no_show_all(True)
        wrapper.pack_start(self.peekbar, False, False, 0)

        return wrapper

    def _build_console_empty(self):
        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        empty.get_style_context().add_class("console-empty")
        empty.set_vexpand(True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        inner.set_valign(Gtk.Align.CENTER)
        inner.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="No output yet")
        title.get_style_context().add_class("empty-title")
        subtitle = Gtk.Label(
            label="Start or stop a service and its messages appear here.")
        subtitle.get_style_context().add_class("empty-sub")
        inner.pack_start(title, False, False, 0)
        inner.pack_start(subtitle, False, False, 0)
        self.empty_start = Gtk.Button(label="Start all services")
        self.empty_start.get_style_context().add_class("btn")
        self.empty_start.get_style_context().add_class("primary")
        self.empty_start.set_margin_top(12)
        self.empty_start.set_halign(Gtk.Align.CENTER)
        self.empty_start.set_focus_on_click(False)
        self.empty_start.connect("clicked", lambda *_: self._start_all())
        inner.pack_start(self.empty_start, False, False, 0)
        empty.pack_start(inner, True, True, 0)
        return empty

    def _console_mask(self, top):
        area = Gtk.DrawingArea()
        area.set_size_request(-1, 14)
        area.set_halign(Gtk.Align.FILL)
        area.set_valign(Gtk.Align.START if top else Gtk.Align.END)
        area.set_can_focus(False)
        area.connect("draw", self._draw_console_mask, top)
        return area

    def _draw_console_mask(self, area, ctx, top):
        width = area.get_allocated_width()
        height = area.get_allocated_height()
        base = _css_rgba(palette_for(self.theme, self.accent)["con_bg"])
        if top:
            gradient = cairo.LinearGradient(0, 0, 0, height)
            gradient.add_color_stop_rgba(0, *base)
            gradient.add_color_stop_rgba(1, base[0], base[1], base[2], 0)
            offset = 0
        else:
            gradient = cairo.LinearGradient(0, 0, 0, height)
            gradient.add_color_stop_rgba(0, base[0], base[1], base[2], 0)
            gradient.add_color_stop_rgba(1, *base)
            offset = -(height + 20)
        ctx.save()
        _rounded(ctx, 0, offset, width, height + 34, 16)
        ctx.clip()
        ctx.set_source(gradient)
        ctx.paint()
        ctx.restore()
        return False

    def _build_footer(self):
        bar = Gtk.Box(spacing=6)
        bar.get_style_context().add_class("foot")
        bar.set_margin_top(0)
        bar.set_margin_bottom(16)

        version = Gtk.Label(label=f"Version {__version__}", xalign=0)
        version.get_style_context().add_class("version")
        bar.pack_start(version, False, False, 0)

        quit_btn = Gtk.Button()
        quit_content = Gtk.Box(spacing=7)
        quit_content.set_valign(Gtk.Align.CENTER)
        quit_icon = self._asset_image("power", 14)
        if quit_icon is not None:
            quit_content.pack_start(quit_icon, False, False, 0)
        quit_content.pack_start(Gtk.Label(label="Quit"), False, False, 0)
        quit_btn.add(quit_content)
        quit_btn.get_style_context().add_class("footlink")
        quit_btn.get_style_context().add_class("quiet")
        quit_btn.set_relief(Gtk.ReliefStyle.NONE)
        quit_btn.set_focus_on_click(False)
        quit_btn.set_tooltip_text("Close the control panel")
        quit_btn.set_margin_start(8)
        quit_btn.connect("clicked", lambda *_: self.close())

        settings_btn = Gtk.Button(label="Settings")
        settings_btn.get_style_context().add_class("footlink")
        settings_btn.set_relief(Gtk.ReliefStyle.NONE)
        settings_btn.set_focus_on_click(False)
        settings_btn.set_tooltip_text("Nickname, editor, theme and updates")
        settings_btn.connect("clicked", lambda *_: self._open_settings())

        help_btn = Gtk.Button(label="Help")
        help_btn.get_style_context().add_class("footlink")
        help_btn.set_relief(Gtk.ReliefStyle.NONE)
        help_btn.set_focus_on_click(False)
        help_btn.set_tooltip_text("About this control panel")
        help_btn.connect("clicked", lambda *_: self._about())

        update_btn = Gtk.Button(label="Update")
        update_btn.get_style_context().add_class("footlink")
        update_btn.set_relief(Gtk.ReliefStyle.NONE)
        update_btn.set_focus_on_click(False)
        update_btn.set_tooltip_text(
            "Check for and install the latest version")
        update_btn.connect("clicked", lambda *_: self._open_updater())

        bar.pack_end(quit_btn, False, False, 0)
        bar.pack_end(help_btn, False, False, 0)
        bar.pack_end(settings_btn, False, False, 0)
        bar.pack_end(update_btn, False, False, 0)
        return bar

    def _toggle_console(self):
        self.console_collapsed = not self.console_collapsed
        if self.console_collapsed:
            self._update_peek()
            # Hide the whole body, not one stack child: the GTK stack keeps
            # ownership of its children's visibility, so showing the scroller
            # alone would not bring the console back.
            self.console_overlay.hide()
            self.console_wrapper.set_vexpand(False)
            self.console_wrapper.set_size_request(-1, 42)
            self.peekbar.show_all()
            self.peekbar.show()
            self.collapse_btn.set_tooltip_text("Show console output")
            self.collapse_btn.get_accessible().set_name("Show console output")
        else:
            self.peekbar.hide()
            self.console_wrapper.set_size_request(-1, -1)
            self.console_wrapper.set_vexpand(True)
            self.console_overlay.show()
            self.console_stack.show()
            self.console_scroller.show()
            has_output = self.logbuf.get_char_count() > 0
            self.console_stack.set_visible_child_name(
                "log" if has_output else "empty")
            self.collapse_btn.set_tooltip_text("Hide console output")
            self.collapse_btn.get_accessible().set_name("Hide console output")
        self.console_wrapper.queue_resize()
        self.page.queue_resize()
        self._update_collapse_icon()

    def _update_peek(self):
        if not self._last_log:
            self.peek_time.set_text("")
            self.peek_head.set_text("No output yet")
            self.peek_tail.set_text("")
            return
        stamp, _module, text = self._last_log
        text = text.strip()
        self.peek_time.set_text(stamp)
        cut = len(text) - 10 if len(text) > 28 else len(text)
        self.peek_head.set_text(text[:cut])
        self.peek_tail.set_text(text[cut:])

    def _style_log_tags(self):
        if not hasattr(self, "log_tags"):
            return
        palette = palette_for(self.theme, self.accent)
        for name in ("ts", "mod", "stop"):
            self.log_tags[name].set_property("foreground", palette["con_dim"])
        self.log_tags["ok"].set_property("foreground", palette["con_ok"])
        self.log_tags["err"].set_property("foreground", palette["con_bad"])

    def _asset_image(self, name, size):
        pixbuf = asset_icon(name, self.theme, size)
        if pixbuf is None:
            return None
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        self.tool_icons.append((image, name, size))
        return image

    def _refresh_tool_icons(self):
        for image, name, size in self.tool_icons:
            pixbuf = asset_icon(name, self.theme, size)
            if pixbuf is not None:
                image.set_from_pixbuf(pixbuf)
        for image, name in ((self.copy_plain, "copy"), (self.copy_done, "check")):
            pixbuf = asset_icon(name, self.theme, 14)
            if pixbuf is not None:
                image.set_from_pixbuf(pixbuf)
        self.mask_top.queue_draw()
        self.mask_bottom.queue_draw()
        self._update_collapse_icon()

    def _update_collapse_icon(self):
        name = "chevron-down" if self.console_collapsed else "chevron-up"
        pixbuf = asset_icon(name, self.theme, 14)
        if pixbuf is not None:
            self.collapse_image.set_from_pixbuf(pixbuf)

    def _update_state_glyph(self):
        pixbuf = asset_icon(
            "check-ok" if self.state_running else "minus-off",
            self.theme, 16)
        if pixbuf is not None:
            self.state_glyph.set_from_pixbuf(pixbuf)

    def _update_theme_button(self):
        moon = asset_icon("moon", self.theme, 18)
        if moon is not None:
            self.theme_moon.set_from_pixbuf(moon)
        sun = asset_icon("sun", self.theme, 18)
        if sun is not None:
            self.theme_sun.set_from_pixbuf(sun)
        self.theme_stack.set_visible_child_name(
            "sun" if self.theme == "dark" else "moon")
        pixbuf = asset_icon("refresh", self.theme, 18)
        if pixbuf is not None:
            self.refresh_image.set_from_pixbuf(pixbuf)
        if self.theme == "dark":
            self.theme_btn.set_tooltip_text("Switch to light theme")
        else:
            self.theme_btn.set_tooltip_text("Switch to dark theme")

    def _toggle_theme(self):
        self._set_theme("dark" if self.theme == "light" else "light")

    def _set_accent(self, accent, save=True):
        if accent not in ACCENTS[self.theme] or accent == self.accent:
            return
        self.accent = accent
        self._apply_css()
        for row in self.rows.values():
            row.set_theme(self.theme, self.accent)
        if save:
            save_settings({("general", "accent"): accent})

    def _set_console_size(self, size, save=True):
        if size not in CONSOLE_SIZES or size == self.console_size:
            return
        self.console_size = size
        self._apply_css()
        if save:
            save_settings({("general", "console_size"): size})

    def _set_theme(self, theme, save=True):
        if theme not in PALETTES or theme == self.theme:
            return
        fading = self._snapshot()
        self.theme = theme
        self._apply_css(still=fading)
        self._update_theme_button()
        self._refresh_tool_icons()
        for row in self.rows.values():
            row.set_theme(self.theme, self.accent)
        self._update_state_glyph()
        if fading:
            self._fade_out()
        if save:
            save_settings({("general", "theme"): theme})

    # -- updates and settings ----------------------------------------------

    def _startup_update_check(self):
        if bool_setting("updates", "enabled", True):
            last = int_setting("updates", "last_check", 0)
            if updates.check_due(last, int(time.time())):
                self._check_updates(manual=False)
        return False

    def _check_updates(self, callback=None, manual=True):
        """Look for a newer release on a worker thread.

        Returns False when a check is already running. *callback* receives
        the release information (or None when offline) on the main thread.
        """
        if self._update_check_running:
            return False
        self._update_check_running = True
        if manual:
            self._log("Checking for updates\u2026")

        def work():
            try:
                info = updates.check_for_update()
            except Exception:
                info = None
            GLib.idle_add(self._update_checked, info, callback, manual)

        threading.Thread(target=work, daemon=True).start()
        return True

    def _update_checked(self, info, callback, manual):
        self._update_check_running = False
        if self._destroyed:
            return False
        save_settings({("updates", "last_check"): str(int(time.time()))})
        if info is None:
            if manual:
                self._log("Could not check for updates.", "err")
        elif info.get("newer"):
            self._show_update_notice(info, force=manual)
            if manual:
                self._log(
                    f"Update available: {info['version']}", "ok")
        elif manual:
            self._log("You are running the latest version.", "ok")
        if callback is not None:
            callback(info)
        return False

    def _open_settings(self):
        dialog = SettingsDialog(
            self,
            repair=self._repair_setup,
            check=self._check_updates,
            on_saved=self._settings_saved,
        )
        try:
            while dialog.run() == Gtk.ResponseType.OK:
                if dialog.save():
                    self._log("Settings saved.")
                    break
        finally:
            dialog.destroy()

    def _settings_saved(self):
        self._refresh_greeting()
        theme = setting("general", "theme", "light")
        accent = setting("general", "accent", "blue")
        size = setting("general", "console_size", "medium")
        if theme in PALETTES and theme != self.theme:
            self._set_theme(theme, save=False)
        if accent != self.accent:
            self._set_accent(accent, save=False)
        if size != self.console_size:
            self._set_console_size(size, save=False)

    @staticmethod
    def _repair_setup():
        return repair_permissions(APP_DIR, XAMPP_ROOT)

    # -- actions -----------------------------------------------------------

    def _apache_running(self):
        return bool(read_pids(MODULES[0].markers))

    def _start(self, module):
        self._expected_stops.discard(module.key)
        if self._status(module)[0]:
            self._log(f"{module.name} is already running.", "ok", module.key)
            self._refresh()
            return
        if self.busy:
            return
        self._check_ports(module)
        self._run_async(
            f"Starting {module.name}",
            lambda: self._start_module(module),
            module=module,
        )

    def _on_switch(self, switch, _state, module):
        if self._syncing or self.busy:
            return False
        if switch.get_active():
            self._start(module)
        else:
            self._stop(module)
        return False

    @staticmethod
    def _start_module(module):
        # XAMPP's own MySQL check looks for a process named "mysqld" and does
        # not see MariaDB's "mariadbd", so calling startmysql twice starts a
        # second server that aborts and removes the PID file. Re-check right
        # before starting to close that race.
        if module.key == "mysql" and read_pids(module.markers):
            return True, "MySQL is already running."
        return sudo_run([XAMPP_CMD, module.start_cmd])

    def _stop(self, module):
        self._expected_stops.add(module.key)
        if module.key == "mysql":
            self._run_async("Stopping MySQL", self._stop_mysql, module=module)
        else:
            self._run_async(
                f"Stopping {module.name}",
                lambda: sudo_run([XAMPP_CMD, module.stop_cmd]),
                module=module,
            )

    def _stop_mysql(self):
        """Stop MySQL even when XAMPP's PID bookkeeping is stale."""
        output = []
        running = lambda: bool(read_pids(MODULES[1].markers))  # noqa: E731

        if os.access(MYSQL_STOP_HELPER, os.X_OK):
            ok, text = sudo_run([MYSQL_STOP_HELPER], timeout=120)
            output.append(text)
            if ok and not running():
                return True, "\n".join(filter(None, output))

        mysqladmin = os.path.join(XAMPP_ROOT, "bin", "mysqladmin")
        socket_path = mysql_socket()
        ok, text = run_user([
            mysqladmin, "--protocol=socket", "-u", "root",
            "-S", socket_path, "shutdown",
        ], timeout=60)
        output.append(text)
        if wait_for_exit(running):
            return True, "\n".join(filter(None, output))

        ok, text = sudo_run([XAMPP_CMD, "stopmysql"], timeout=120)
        output.append(text)
        if not running():
            return True, "\n".join(filter(None, output))

        password = ask_password(
            APP_NAME,
            "MySQL is still running. Enter the MySQL root password "
            "to shut it down:",
        )
        if password is not None:
            ok, text = run_user([
                mysqladmin, "--protocol=socket", "-u", "root",
                "-S", socket_path, "shutdown",
            ], timeout=60, password=password)
            output.append(text)
            if not running():
                return True, "\n".join(filter(None, output))

        return False, "\n".join(filter(None, output))

    def _start_all(self):
        steps = []
        for module in MODULES:
            if not self._status(module)[0]:
                self._check_ports(module)
                steps.append((f"Starting {module.name}",
                              [XAMPP_CMD, module.start_cmd], module))
        if steps:
            self._run_sequence(steps)

    def _stop_all(self):
        steps = []
        for module in MODULES:
            if not self._status(module)[0]:
                continue
            if module.key == "mysql":
                steps.append(("Stopping MySQL", None, module))
            else:
                steps.append((f"Stopping {module.name}",
                              [XAMPP_CMD, module.stop_cmd], module))
        if steps:
            self._run_sequence(steps)

    def _set_busy(self, busy):
        self.busy = busy
        if not busy:
            for row in self.rows.values():
                row.clear_busy()
        self._refresh()

    def _mark_busy(self, module, text):
        row = self.rows.get(module.key)
        if row is not None:
            row.set_busy(text)
            row.switch.set_active(text.startswith("Starting"), animate=True)

    def _run_async(self, label, worker, module=None):
        if self.busy:
            return
        self._set_busy(True)
        if module is not None:
            busy_text = ("Starting\u2026" if label.startswith("Starting")
                         else "Stopping\u2026")
            self._mark_busy(module, busy_text)
        self._log(f"{label}\u2026", "info", module.key if module else "main")

        def run():
            try:
                ok, output = worker()
            except Exception as exc:  # keep the UI alive on any failure
                ok, output = False, str(exc)
            GLib.idle_add(self._done, label, ok, output, module)

        threading.Thread(target=run, daemon=True).start()

    def _done(self, label, ok, output, module=None):
        self._log_output(output)
        self._log(f"{label}: {'done' if ok else 'failed'}",
                  "ok" if ok else "err",
                  module.key if module is not None else "main")
        if module is not None and not ok:
            self._expected_stops.discard(module.key)
        self._set_busy(False)
        self._refresh_soon()
        if module is not None and label.startswith("Starting"):
            GLib.timeout_add(2500, self._verify_start, module)
        return False

    def _run_sequence(self, steps):
        if self.busy:
            return
        self._set_busy(True)
        for label, _argv, module in steps:
            if module is not None and label.startswith("Stopping"):
                self._expected_stops.add(module.key)

        def run():
            results = []
            for label, argv, module in steps:
                GLib.idle_add(
                    self._log, f"{label}\u2026", "info",
                    module.key if module is not None else "main")
                GLib.idle_add(
                    self._mark_busy, module,
                    "Starting\u2026" if label.startswith("Starting")
                    else "Stopping\u2026")
                if argv is None:
                    ok, output = self._stop_mysql()
                else:
                    ok, output = sudo_run(argv)
                results.append((label, ok, module))
                if output:
                    for line in output.splitlines():
                        GLib.idle_add(self._log_output, line)
            GLib.idle_add(self._done_sequence, results)

        threading.Thread(target=run, daemon=True).start()

    def _done_sequence(self, results):
        failed = [label for label, ok, _module in results if not ok]
        for label, _ok, module in results:
            if module is not None and label.startswith("Starting"):
                GLib.timeout_add(2500, self._verify_start, module)
        if failed:
            self._log("Finished with errors: " + ", ".join(failed), "err")
        else:
            self._log("All operations completed.", "ok")
        self._set_busy(False)
        self._expected_stops.clear()
        self._refresh_soon()
        return False

    def _refresh_soon(self):
        GLib.timeout_add(700, self._delayed_refresh)
        GLib.timeout_add(2000, self._delayed_refresh)

    def _delayed_refresh(self):
        self._refresh()
        return False

    # -- status ------------------------------------------------------------

    def _tick(self):
        self._refresh()
        self._refresh_greeting()
        return True

    def _refresh_greeting(self):
        text = greeting_text()
        if self.greet.get_text() != text:
            self.greet.set_text(text)

    def _status(self, module):
        pids = read_pids(module.markers)
        return bool(pids), pids

    def _refresh(self, initial=False):
        running_count = 0
        longest_uptime = None
        busy = self.busy or any(row.busy for row in self.rows.values())
        self._syncing = True
        for key, row in self.rows.items():
            running, pids = self._status(row.module)
            if running:
                running_count += 1

            ports_text = ", ".join(str(port) for port in row.module.ports)
            uptime_text = "\u2014"
            pid_text = "\u2014"
            if running:
                if pids:
                    pid = primary_pid(pids)
                    if pid is not None:
                        pid_text = str(pid)
                        row.pid.set_tooltip_text(
                            "Processes: "
                            + ", ".join(str(item) for item in pids))
                    seconds = [pid_uptime(item) for item in pids]
                    seconds = [value for value in seconds
                               if value is not None]
                    if seconds:
                        longest = max(seconds)
                        longest_uptime = max(longest_uptime or 0, longest)
                        uptime_text = human_duration(longest)
            else:
                row.pid.set_tooltip_text(None)

            row.set_state(running, ports_text, uptime_text, pid_text)
            row.set_admin(running and not self.busy and not row.busy)
            row.switch.set_sensitive(not self.busy and not row.busy)
            # While a command runs, leave the thumb where the user put it.
            if (not self.busy and not row.busy
                    and row.switch.get_active() != running):
                row.switch.set_active(running, animate=not initial)

            changed = self.previous.get(key) != running
            if changed and not initial and key in self.previous:
                row.flash(running)
                expected = key in self._expected_stops
                self._expected_stops.discard(key)
                if running:
                    self._log(f"{row.module.name} started.", "ok",
                              row.module.key)
                elif expected or busy:
                    self._log(f"{row.module.name} stopped.", "stop",
                              row.module.key)
                else:
                    self._log(
                        f"{row.module.name} stopped unexpectedly.", "err",
                        row.module.key)
                    notify(
                        f"{row.module.name} stopped unexpectedly",
                        "It may have crashed. Open the control panel to "
                        "restart it.",
                        ICON_PATH,
                    )
            self.previous[key] = running
        self._syncing = False

        total = len(self.rows)
        if busy:
            text = "Updating services\u2026"
        elif running_count == total:
            text = "All services running"
        elif running_count == 0:
            text = "All services stopped"
        else:
            text = f"{running_count} of {total} running"
        if self.state_label.get_text() != text:
            self.state_label.set_text(text)

        if running_count and longest_uptime:
            up_text = "Up " + human_duration(longest_uptime)
        else:
            up_text = ""
        if self.uptime_label.get_text() != up_text:
            self.uptime_label.set_text(up_text)

        if busy:
            self.state_spinner.start()
            self.state_badge.set_visible_child_name("busy")
        else:
            self.state_spinner.stop()
            self.state_badge.set_visible_child_name("glyph")
        self.state_running = running_count == total
        chip = self.summary_chip.get_style_context()
        if self.state_running:
            chip.add_class("running")
        else:
            chip.remove_class("running")
        self._update_state_glyph()

        self.start_all_btn.set_sensitive(
            not self.busy and running_count < total)
        self.stop_all_btn.set_sensitive(
            not self.busy and running_count > 0)

        if initial or self.first_refresh:
            self.first_refresh = False
            self._log(f"{APP_NAME} ready.", "info", "main")
            for key, row in self.rows.items():
                running = self.previous.get(key, False)
                self._log(
                    f"{row.module.name}: "
                    f"{'running' if running else 'stopped'}",
                    "ok" if running else "stop", row.module.key)
            self._log("Flip a switch to start or stop a service.",
                      "info", "main")

    # -- opening things ----------------------------------------------------

    def _debounced(self, key):
        now = time.monotonic()
        last = self._last_open.get(key, 0)
        if now - last < 0.8:
            return True
        self._last_open[key] = now
        return False

    def _open_dir(self, path):
        if self._debounced(("dir", path)):
            return
        if not os.path.isdir(path):
            self._log(f"Not found: {path}", "err")
        elif open_file_manager(path):
            self._log(f"Opened {path}")
        else:
            self._log("No file manager found.", "err")

    def _open_file(self, path):
        if self._debounced(("file", path)):
            return
        if os.path.exists(path):
            open_path(path)
            self._log(f"Opened {path}")
        else:
            self._log(f"File not found: {path}", "err")

    def _open_web(self, url):
        if self._debounced(("url", url)):
            return
        if not self._apache_running():
            self._log("Apache is not running \u2014 start it first.", "err")
            return
        open_url(url)
        self._log(f"Opened {url}")

    def _admin(self, module):
        if not module.admin:
            return
        if not self._apache_running():
            self._log("Apache is not running \u2014 start it first.", "err")
            return
        self._open_web(module.admin)

    def _open_chip(self, module):
        if module.admin:
            self._admin(module)
            return
        if not self._status(module)[0]:
            self._log(f"{module.name} is not running.", "err")
            return
        open_url("ftp://localhost/")
        self._log("Opened ftp://localhost/")

    def _open_config(self, module):
        if module.config:
            self._open_file(module.config)

    def _open_logs(self, module):
        if self._debounced(("logs", module.key)):
            return
        viewer = LogViewer(self, module.key)
        self._log(f"Opened the {module.name} log viewer.")
        try:
            viewer.run()
        finally:
            viewer.destroy()

    def _open_shell(self):
        if os.path.isdir(XAMPP_ROOT) and open_terminal(XAMPP_ROOT):
            self._log(f"Opened a terminal in {XAMPP_ROOT}")
        else:
            self._log("Could not find a terminal emulator.", "err")

    @staticmethod
    def _mysql_needs_password():
        client = os.path.join(XAMPP_ROOT, "bin", "mysql")
        defaults = os.path.join(XAMPP_ROOT, "etc", "my.cnf")
        try:
            probe = subprocess.run(
                [client, f"--defaults-file={defaults}", "-u", "root",
                 "-e", "SELECT 1"],
                stdout=DEVNULL, stderr=DEVNULL, timeout=4,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return probe.returncode != 0

    def _open_mysql_console(self):
        mysql = next((m for m in MODULES if m.key == "mysql"), None)
        if mysql is not None and not self._status(mysql)[0]:
            self._log("MySQL is not running \u2014 start it first.", "err")
            return
        command = mysql_console_command()
        if self._mysql_needs_password():
            command += " -p"
        if open_terminal(XAMPP_ROOT, command):
            self._log("Opened the MySQL console (XAMPP client, user root).")
        else:
            self._log("Could not find a terminal emulator.", "err")

    def _open_updater(self):
        updater = os.path.join(APP_DIR, "update.sh")
        if not os.path.isfile(updater):
            self._log("Updater not found \u2014 reinstall the panel.", "err")
            return
        if open_terminal(XAMPP_ROOT, shlex.quote(updater)):
            self._log("Opened the updater in a terminal.")
        else:
            self._log("Could not find a terminal emulator.", "err")

    def _show_netstat(self):
        tool = shutil.which("ss")
        command = [tool, "-tln"] if tool else ["netstat", "-tln"]
        try:
            output = subprocess.run(
                command, capture_output=True, text=True, timeout=5,
            ).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            output = f"Could not read sockets: {exc}"

        dialog = Gtk.Dialog(
            title="Netstat \u2014 listening TCP ports",
            transient_for=self, modal=True)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.set_default_size(620, 380)
        dialog.set_border_width(10)
        view = Gtk.TextView()
        view.set_editable(False)
        view.set_monospace(True)
        view.get_buffer().set_text(output.strip() or "No listening sockets.")
        scroller = Gtk.ScrolledWindow()
        scroller.add(view)
        dialog.get_content_area().pack_start(scroller, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def _about(self):
        dialog = Gtk.AboutDialog(transient_for=self, modal=True)
        dialog.set_program_name(APP_NAME)
        dialog.set_version(__version__)
        dialog.set_comments(
            "A Windows-style control panel for XAMPP for Linux.\n\n"
            "Start and stop Apache, MySQL and ProFTPD, open their logs and "
            "configuration files, and jump straight to localhost, "
            "phpMyAdmin or your htdocs folder.\n\n"
            "Backend: "
            + (f"XAMPP for Linux {self.version}" if self.version
               else XAMPP_ROOT)
            + "\nShortcuts: F5 refresh \u00b7 Ctrl+L clear \u00b7 Ctrl+Q quit"
        )
        dialog.set_website(
            "https://github.com/Shahisha1/xampp-control-panel")
        dialog.set_website_label("Project on GitHub")
        dialog.set_license_type(Gtk.License.MIT_X11)
        if os.path.exists(ICON_PATH):
            try:
                dialog.set_logo(GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    ICON_PATH, 96, 96, True))
            except GLib.Error:
                pass
        dialog.run()
        dialog.destroy()

    # -- console -----------------------------------------------------------

    @staticmethod
    def _module_for(message):
        text = message.strip().lower()
        if text.startswith(("xampp:", "finished", "all operations")):
            return "main"
        for key in ("apache", "mysql", "mariadb", "proftpd"):
            if re.search(rf"\b{re.escape(key)}\b", text):
                return "mysql" if key in ("mysql", "mariadb") else key
        return "main"

    def _log(self, message, kind="info", module=None):
        timestamp = time.strftime("%H:%M:%S")
        module = module or self._module_for(message)
        label = f"[{module}]".ljust(9)
        glyph = {"ok": "\u2713", "err": "\u2715", "stop": "\u25aa"}.get(
            kind, " ")
        end = self.logbuf.get_end_iter()
        self.logbuf.insert_with_tags_by_name(end, timestamp + " ", "ts")
        self.logbuf.insert_with_tags_by_name(
            self.logbuf.get_end_iter(), label + " ", "mod")
        if glyph.strip():
            self.logbuf.insert_with_tags_by_name(
                self.logbuf.get_end_iter(), glyph + "  ", kind)
        else:
            self.logbuf.insert_with_tags_by_name(
                self.logbuf.get_end_iter(), "    ", "ts")
        tag = kind if kind in ("ok", "err") else None
        if tag is None:
            self.logbuf.insert(self.logbuf.get_end_iter(), message + "\n")
        else:
            self.logbuf.insert_with_tags_by_name(
                self.logbuf.get_end_iter(), message + "\n", tag)
        self._last_log = (timestamp, module, message)
        self.console_stack.set_visible_child_name("log")
        if not self.console_collapsed:
            # The scroller has no size until the window is shown, so scroll
            # once more on the next idle turn.
            GLib.idle_add(self._scroll_console_to_end)
        has_text = self.logbuf.get_char_count() > 0
        self.copy_btn.set_sensitive(has_text)
        self.clear_btn.set_sensitive(has_text)
        if self.console_collapsed:
            self._update_peek()

    def _scroll_console_to_end(self):
        self.logview.scroll_to_iter(
            self.logbuf.get_end_iter(), 0.0, False, 0, 0)
        return False

    def _log_output(self, text):
        if not text:
            return
        for line in text.splitlines():
            lowered = line.lower()
            if any(word in lowered for word in (
                    "fail", "error", "denied", "not running")):
                kind = "err"
            elif any(word in lowered for word in (
                    "ok.", "done", "started", "running")):
                kind = "ok"
            else:
                kind = "info"
            self._log("   " + line, kind)

    def _clear_log(self):
        self.logbuf.set_text("")
        self._last_log = None
        self.console_stack.set_visible_child_name("empty")
        self.copy_btn.set_sensitive(False)
        self.clear_btn.set_sensitive(False)
        self._reset_copy_label()
        if self.console_collapsed:
            self._update_peek()

    def _copy_log(self):
        start = self.logbuf.get_start_iter()
        end = self.logbuf.get_end_iter()
        text = self.logbuf.get_text(start, end, True)
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        self.copy_label.set_text("Copied")
        self.copy_icon.set_visible_child_name("check")
        GLib.timeout_add(1600, self._reset_copy_label)

    def _reset_copy_label(self):
        if not hasattr(self, "copy_label"):
            return False
        self.copy_label.set_text("Copy")
        self.copy_icon.set_visible_child_name("copy")
        return False

    def _apply_css(self, still=False):
        # The panel paints every surface itself, so GTK's own dark switch is
        # always off. Setting it once avoids a re-theme pass on every change.
        settings = Gtk.Settings.get_default()
        if (settings is not None
                and settings.get_property("gtk-application-prefer-dark-theme")):
            settings.set_property("gtk-application-prefer-dark-theme", False)
        if self._css_provider is None:
            self._css_provider = Gtk.CssProvider()
            screen = Gdk.Screen.get_default()
            if screen is not None:
                Gtk.StyleContext.add_provider_for_screen(
                    screen, self._css_provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        # Replacing the provider's contents invalidates every style itself.
        # Calling reset_widgets() here would repaint with GTK's default theme
        # first, which is the light flash on a theme switch.
        self._css_provider.load_from_data(
            build_css(
                self.theme, self.accent, self.console_size, still).encode("utf-8"))
        self._style_log_tags()
