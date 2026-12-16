"""Custom widgets: the switch, the module row and the layout helpers."""

import math
import time

from .gtk import Atk, Gdk, GLib, GObject, Gtk

from .icons import asset_icon
from .theme import _css_rgba, _rounded, palette_for


class ToggleSwitch(Gtk.DrawingArea):
    """The Neumorphism switch: 56x32, inset track, raised thumb."""

    __gsignals__ = {
        "state-set": (GObject.SignalFlags.RUN_LAST, GObject.TYPE_BOOLEAN,
                      (GObject.TYPE_BOOLEAN,)),
    }

    WIDTH = 56
    HEIGHT = 32
    KNOB = 22
    TRAVEL = 24
    DURATION = 0.24

    def __init__(self, theme="light", accent="blue"):
        super().__init__()
        self.theme = theme
        self.accent = accent
        self.active = False
        self._offset = 0.0
        self._hover = False
        self._animation = None
        self._focus = False
        self._grip = 0.0
        self._grip_tick = None
        self.set_size_request(self.WIDTH, self.HEIGHT)
        self.set_valign(Gtk.Align.CENTER)
        self.set_can_focus(True)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.KEY_PRESS_MASK
            | Gdk.EventMask.FOCUS_CHANGE_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._clicked)
        self.connect("button-release-event", self._released)
        self.connect("key-press-event", self._key)
        self.connect("enter-notify-event", self._enter)
        self.connect("leave-notify-event", self._leave)
        self.connect("focus-in-event", self._focus_in)
        self.connect("focus-out-event", self._focus_out)
        self.get_accessible().set_role(Atk.Role.TOGGLE_BUTTON)

    def get_active(self):
        return self.active

    def set_active(self, active, animate=False):
        active = bool(active)
        if active == self.active and animate:
            return
        target = 1.0 if active else 0.0
        self.active = active
        if animate and self.get_realized():
            self._animate_to(target)
        else:
            self._stop_animation()
            self._offset = target
            self.queue_draw()
        self.get_accessible().notify_state_change(
            Atk.StateType.CHECKED, active)

    def set_theme(self, theme, accent=None):
        self.theme = theme
        if accent is not None:
            self.accent = accent
        self.queue_draw()

    def set_sensitive(self, sensitive):
        super().set_sensitive(sensitive)
        self.set_opacity(1.0 if sensitive else 0.7)

    def _animate_to(self, target):
        self._stop_animation()
        settings = Gtk.Settings.get_default()
        if settings and not settings.get_property("gtk-enable-animations"):
            self._offset = target
            self.queue_draw()
            return
        start = self._offset
        started = time.monotonic()

        # Tied to the frame clock, so it moves once per screen refresh.
        def step(*_args):
            elapsed = min(1.0, (time.monotonic() - started) / self.DURATION)
            eased = 1 - (1 - elapsed) ** 3
            self._offset = start + (target - start) * eased
            self.queue_draw()
            if elapsed >= 1.0:
                self._animation = None
                return False
            return True

        self._animation = self.add_tick_callback(step)

    def _stop_animation(self):
        if self._animation is not None:
            self.remove_tick_callback(self._animation)
            self._animation = None

    def _toggle(self):
        target = not self.active
        previous = self.active
        # state-set handlers read get_active(), so move the widget first and
        # put it back if a handler vetoes the change.
        self.set_active(target, animate=True)
        if self.emit("state-set", target):
            self.set_active(previous, animate=True)

    def _clicked(self, _widget, event):
        if event.button != 1 or not self.get_sensitive():
            return False
        self.grab_focus()
        self._squeeze(1.0)
        self._toggle()
        return True

    def _released(self, *_args):
        self._squeeze(0.0)
        return False

    def _squeeze(self, target):
        """Ease the thumb into (or out of) its stretched, held shape."""
        if self._grip_tick is not None:
            self.remove_tick_callback(self._grip_tick)
        start, started = self._grip, time.monotonic()

        def step(*_args):
            elapsed = min(1.0, (time.monotonic() - started) / 0.16)
            self._grip = start + (target - start) * (1 - (1 - elapsed) ** 3)
            self.queue_draw()
            if elapsed < 1.0:
                return True
            self._grip_tick = None
            return False

        self._grip_tick = self.add_tick_callback(step)

    def _key(self, _widget, event):
        if event.keyval in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._toggle()
            return True
        return False

    def _enter(self, *_args):
        self._hover = True
        self.queue_draw()
        return False

    def _leave(self, *_args):
        self._hover = False
        self._squeeze(0.0)
        self.queue_draw()
        return False

    def _focus_in(self, *_args):
        self._focus = True
        self.queue_draw()
        return False

    def _focus_out(self, *_args):
        self._focus = False
        self.queue_draw()
        return False

    def _draw(self, _widget, ctx):
        palette = palette_for(self.theme, self.accent)
        light = self.theme == "light"
        # Draw at the design size, centred, even if GTK allocates more.
        ctx.translate((self.get_allocated_width() - self.WIDTH) // 2,
                      (self.get_allocated_height() - self.HEIGHT) // 2)
        width, height = self.WIDTH, self.HEIGHT
        radius = height / 2
        on = self._offset

        def mix(first, second):
            return tuple(a + (b - a) * on for a, b in zip(
                _css_rgba(palette[first]), _css_rgba(palette[second])))

        # Track: the colour follows the thumb as it slides.
        off_track = "panel2" if self._hover else "panel"
        ctx.set_source_rgba(*mix(off_track, "switch_on"))
        _rounded(ctx, 1, 1, width - 2, height - 2, radius - 1)
        ctx.fill()

        # Inset shadow that follows the pill: dark top-left, light
        # bottom-right, built from a few soft layers.
        ctx.save()
        _rounded(ctx, 1, 1, width - 2, height - 2, radius - 1)
        ctx.clip()
        dark = (0.035 if light else 0.12)
        shine = (0.16 if light else 0.015)
        for spread in (6, 4, 2):
            ctx.set_line_width(spread)
            ctx.set_source_rgba(*_css_rgba("#1a2532" if light else "#000000",
                                           dark))
            _rounded(ctx, 2, 2, width - 2, height - 2, radius - 1)
            ctx.stroke()
            ctx.set_source_rgba(1, 1, 1, shine)
            _rounded(ctx, 0, 0, width - 2, height - 2, radius - 1)
            ctx.stroke()
        ctx.restore()

        # Thumb: raised off the track with a soft drop shadow.
        knob = self.KNOB / 2
        stretch = 5 * self._grip
        knob_x = 5 + self.KNOB / 2 + self.TRAVEL * on
        knob_y = height / 2
        for grow, alpha in ((3, 0.04), (2, 0.07), (1, 0.10)):
            ctx.set_source_rgba(*_css_rgba("#091018",
                                           alpha if light else alpha * 2.2))
            size = knob + grow - 0.5
            _rounded(ctx, knob_x - size - stretch * on, knob_y + 1.5 - size,
                     2 * size + stretch, 2 * size, size)
            ctx.fill()
        ctx.set_source_rgba(*mix("panel", "accent"))
        _rounded(ctx, knob_x - knob - stretch * on, knob_y - knob,
                 2 * knob + stretch, 2 * knob, knob)
        ctx.fill()
        ctx.set_line_width(1)
        ctx.set_source_rgba(1, 1, 1, 0.6 if light else 0.10)
        _rounded(ctx, knob_x - knob - stretch * on + 0.5, knob_y - knob + 0.5,
                 2 * knob + stretch - 1, 2 * knob - 1, knob - 0.5)
        ctx.stroke()

        # The design puts O / I in the thumb; they cross-fade on the way.
        ctx.select_font_face("JetBrains Mono", 0, 1)
        ctx.set_font_size(11)
        for glyph, colour, alpha in (("O", "slider_off", 1 - on),
                                     ("I", "on_accent", on)):
            ctx.set_source_rgba(*_css_rgba(palette[colour], alpha))
            extents = ctx.text_extents(glyph)
            ctx.move_to(
                knob_x + stretch * (0.5 - on) - (extents.width / 2 + extents.x_bearing),
                knob_y - (extents.height / 2 + extents.y_bearing))
            ctx.show_text(glyph)

        # The design's focus ring.
        if self._focus:
            ctx.set_source_rgba(*_css_rgba(palette["accent"], 0.55))
            ctx.set_line_width(2)
            _rounded(ctx, 1, 1, width - 2, height - 2, radius - 1)
            ctx.stroke()
        return False


# ---------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------

def layout_mode_for_width(width):
    """Pick the design's service-row layout for a window width."""
    if width < 620:
        return "stacked"
    if width < 1000:
        return "medium"
    return "wide"


def page_margin_for_width(width):
    """Side padding for the page, growing a little on very wide windows."""
    if width < 620:
        return 20
    if width < 1000:
        return 32
    if width < 1400:
        return 44
    return 64


class ModuleRow:
    """One service row: name and state, live values, actions and a switch."""

    def __init__(self, module, theme="light", initial_mode="medium",
                 accent="blue"):
        self.module = module
        self.theme = theme
        self.accent = accent
        self.running = False
        self.busy = False

        self.glyph = Gtk.Image()
        pixbuf = asset_icon("minus-off", theme, 16)
        if pixbuf is not None:
            self.glyph.set_from_pixbuf(pixbuf)
        self.glyph.get_style_context().add_class("state-glyph")
        self.spinner = Gtk.Spinner()
        self.spinner.set_valign(Gtk.Align.CENTER)

        self.badge = Gtk.Stack()
        self.badge.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.badge.set_transition_duration(160)
        self.badge.add_named(self.glyph, "glyph")
        self.badge.add_named(self.spinner, "busy")
        self.badge.set_valign(Gtk.Align.CENTER)
        self.badge.set_size_request(16, -1)

        self.name = Gtk.Label(label=module.name, xalign=0)
        self.name.get_style_context().add_class("svc-name")

        self.state = Gtk.Label(label="Stopped", xalign=0)
        self.state.get_style_context().add_class("svc-state")

        statebox = Gtk.Box(spacing=6)
        statebox.set_valign(Gtk.Align.CENTER)
        statebox.set_halign(Gtk.Align.START)
        statebox.get_style_context().add_class("status")
        self.state_chip = statebox
        statebox.pack_start(self.badge, False, False, 0)
        statebox.pack_start(self.state, False, False, 0)

        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        names.set_valign(Gtk.Align.CENTER)
        names.pack_start(self.name, False, False, 0)
        names.pack_start(statebox, False, False, 0)

        self.ports, self.ports_kv = self._kv("Ports", 88)
        self.uptime, self.uptime_kv = self._kv("Uptime", 72)
        self.pid, self.pid_kv = self._kv("PID", 64)

        meta = Gtk.Box(spacing=16)
        meta.set_valign(Gtk.Align.CENTER)
        meta.pack_start(self.ports_kv, False, False, 0)
        meta.pack_start(self.uptime_kv, False, False, 0)
        meta.pack_start(self.pid_kv, False, False, 0)

        self.admin_btn = Gtk.Button()
        admin_box = Gtk.Box(spacing=6)
        admin_text = Gtk.Label(label="Admin")
        admin_box.pack_start(admin_text, False, False, 0)
        self.admin_image = Gtk.Image()
        pixbuf = asset_icon("external", theme, 14)
        if pixbuf is not None:
            self.admin_image.set_from_pixbuf(pixbuf)
        admin_box.pack_start(self.admin_image, False, False, 0)
        self.admin_btn.add(admin_box)
        self.admin_btn.get_style_context().add_class("btn")
        self.admin_btn.get_style_context().add_class("sm")
        self.admin_btn.get_style_context().add_class("trail")
        self.admin_btn.set_relief(Gtk.ReliefStyle.NONE)
        self.admin_btn.set_focus_on_click(False)
        self.admin_btn.set_valign(Gtk.Align.CENTER)
        self.admin_btn.set_tooltip_text(
            f"Open {module.name} admin page" if module.admin
            else f"{module.name} has no admin page")
        self.admin_btn.set_sensitive(False)

        self.config_btn = self._link("Config")
        self.logs_btn = self._link("Logs")
        self.config_btn.set_tooltip_text(
            f"Edit {module.name} configuration")
        self.logs_btn.set_tooltip_text(f"Open {module.name} logs")

        actions = Gtk.Box(spacing=6)
        actions.set_valign(Gtk.Align.CENTER)
        actions.pack_start(self.admin_btn, False, False, 0)
        actions.pack_start(self.config_btn, False, False, 0)
        actions.pack_start(self.logs_btn, False, False, 0)

        self.switch = ToggleSwitch(theme, accent)
        self.switch.set_tooltip_text(f"Start or stop {module.name}")
        self.switch.get_accessible().set_name(f"{module.name} service")

        # A grid so the row can follow the design's container queries: one
        # line on a wide panel, actions dropping below the name on narrow ones.
        self.grid = Gtk.Grid()
        self.grid.set_margin_top(14)
        self.grid.set_margin_bottom(14)
        self.grid.set_margin_start(26)
        self.grid.set_margin_end(26)
        self.grid.set_hexpand(True)
        names.set_hexpand(True)
        meta.set_hexpand(False)
        actions.set_hexpand(False)
        self._row_widgets = (names, meta, actions, self.switch)
        self.names = names
        self.meta = meta
        self.actions = actions
        self._layout_mode = None
        self._pending_layout = False

        self.box = Gtk.EventBox()
        self.box.get_style_context().add_class("svcrow")
        self.box.set_visible_window(True)
        self.box.add(self.grid)
        self._apply_mode(initial_mode)
        self.box.connect("size-allocate", self._on_size)

        self._flash_source = None

    def _window_mode(self):
        """The design's three row layouts, keyed off the window width.

        The row itself is never used as the breakpoint: switching layouts
        changes the panel height, which can reveal a scrollbar and shrink the
        row again, making the two layouts fight each other.
        """
        toplevel = self.box.get_toplevel() if hasattr(self, "box") else None
        width = toplevel.get_allocated_width() if toplevel is not None else 0
        if width <= 0:
            return self._layout_mode or "medium"
        return layout_mode_for_width(width)

    def _apply_mode(self, mode):
        if mode == self._layout_mode:
            return
        for widget in self._row_widgets:
            if widget.get_parent() is self.grid:
                self.grid.remove(widget)
        if mode == "wide":
            self.grid.set_margin_top(14)
            self.grid.set_margin_bottom(14)
            self.grid.set_margin_start(26)
            self.grid.set_margin_end(26)
            self.grid.set_column_spacing(28)
            self.grid.set_row_spacing(0)
            self.grid.attach(self.names, 0, 0, 1, 1)
            self.grid.attach(self.meta, 1, 0, 1, 1)
            self.grid.attach(self.actions, 2, 0, 1, 1)
            self.grid.attach(self.switch, 3, 0, 1, 1)
        elif mode == "medium":
            self.grid.set_margin_top(16)
            self.grid.set_margin_bottom(16)
            self.grid.set_margin_start(26)
            self.grid.set_margin_end(26)
            self.grid.set_column_spacing(28)
            self.grid.set_row_spacing(12)
            self.grid.attach(self.names, 0, 0, 1, 1)
            self.grid.attach(self.meta, 1, 0, 1, 1)
            self.grid.attach(self.switch, 2, 0, 1, 1)
            self.grid.attach(self.actions, 0, 1, 3, 1)
        else:
            self.grid.set_margin_top(16)
            self.grid.set_margin_bottom(16)
            self.grid.set_margin_start(22)
            self.grid.set_margin_end(22)
            self.grid.set_column_spacing(16)
            self.grid.set_row_spacing(12)
            self.grid.attach(self.names, 0, 0, 1, 1)
            self.grid.attach(self.switch, 1, 0, 1, 1)
            self.grid.attach(self.meta, 0, 1, 2, 1)
            self.grid.attach(self.actions, 0, 2, 2, 1)
        self.grid.show_all()
        self._layout_mode = mode
        self.grid.queue_resize()
        self.box.queue_resize()

    def _on_size(self, _widget, _allocation):
        mode = self._window_mode()
        if mode == self._layout_mode or self._pending_layout:
            return False
        self._pending_layout = True
        GLib.timeout_add(60, self._relayout, mode)
        return False

    def _relayout(self, mode):
        self._pending_layout = False
        self._apply_mode(mode)
        # An EventBox inside a scrolled window does not always pass a queued
        # resize up to the window, so ask the toplevel for a fresh allocation.
        toplevel = self.box.get_toplevel()
        if toplevel is not None:
            toplevel.queue_resize()
            toplevel.check_resize()
        return False

    @staticmethod
    def _kv(title, width):
        key = Gtk.Label(label=title, xalign=1)
        key.get_style_context().add_class("k")
        value = Gtk.Label(label="\u2014", xalign=1)
        value.get_style_context().add_class("v")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        box.set_size_request(width, -1)
        box.pack_start(key, False, False, 0)
        box.pack_start(value, False, False, 0)
        return value, box

    @staticmethod
    def _link(label):
        button = Gtk.Button(label=label)
        button.get_style_context().add_class("btn")
        button.get_style_context().add_class("sm")
        button.get_style_context().add_class("ghost")
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_focus_on_click(False)
        button.set_valign(Gtk.Align.CENTER)
        return button

    # -- state -------------------------------------------------------------

    def set_state(self, running, ports, uptime, pid):
        self.running = running
        context = self.state.get_style_context()
        chip = self.state_chip.get_style_context()
        if running:
            context.add_class("running")
            chip.add_class("running")
        else:
            context.remove_class("running")
            chip.remove_class("running")
        if not self.busy:
            self.state.set_text("Running" if running else "Stopped")
            self._set_glyph()
            self.badge.set_visible_child_name("glyph")

        self.ports.set_text(ports if running else "\u2014")
        self.uptime.set_text(uptime if running else "\u2014")
        self.pid.set_text(pid if running else "\u2014")

    def set_admin(self, enabled):
        self.admin_btn.set_sensitive(bool(self.module.admin) and enabled)

    def _set_glyph(self):
        pixbuf = asset_icon(
            "check-ok" if self.running else "minus-off", self.theme, 16)
        if pixbuf is not None:
            self.glyph.set_from_pixbuf(pixbuf)

    def set_theme(self, theme, accent=None):
        self.theme = theme
        if accent is not None:
            self.accent = accent
        self.switch.set_theme(theme, self.accent)
        self._set_glyph()
        pixbuf = asset_icon("external", theme, 14)
        if pixbuf is not None:
            self.admin_image.set_from_pixbuf(pixbuf)

    def set_busy(self, text):
        self.busy = True
        self.state.set_text(text)
        context = self.state.get_style_context()
        context.remove_class("running")
        context.add_class("busy")
        self.spinner.start()
        self.badge.set_visible_child_name("busy")
        self.switch.set_sensitive(False)
        self.admin_btn.set_sensitive(False)

    def clear_busy(self):
        if not self.busy:
            return
        self.busy = False
        self.spinner.stop()
        self.badge.set_visible_child_name("glyph")
        self.state.get_style_context().remove_class("busy")

    def flash(self, ok):
        context = self.box.get_style_context()
        good, bad = "flash-ok", "flash-err"
        context.remove_class(good)
        context.remove_class(bad)
        context.add_class(good if ok else bad)
        if self._flash_source is not None:
            GLib.source_remove(self._flash_source)

        def settle():
            context.remove_class(good)
            context.remove_class(bad)
            self._flash_source = None
            return False

        self._flash_source = GLib.timeout_add(950, settle)
