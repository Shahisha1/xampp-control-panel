"""Colour palettes and the GTK style sheet, plus small cairo helpers."""

import math
import re
from string import Template


PALETTES = {
    # Neumorphism. Every value is converted from the design reference's
    # OKLCH tokens, so the panel matches the mockup in both themes.
    "light": {
        "bg": "#e0e7f0", "panel": "#e0e7f0", "panel2": "#e5ecf5",
        "ink": "#1a2532", "ink2": "#3d4958",
        "line": "rgba(88, 100, 116, 0.14)",
        "line_strong": "rgba(61, 73, 88, 0.35)",
        "card_line": "rgba(255, 255, 255, 0.35)",
        "accent": "#1554b8", "accent_hover": "#1f5dc2",
        "accent_press": "#0548ab",
        "accent_soft": "rgba(21, 84, 184, 0.14)", "on_accent": "#fcfcfc",
        "link": "#0a46a2",
        "ok": "#00521f", "bad": "#a62b28", "off": "#3d4958",
        "off_line": "rgba(61, 73, 88, 0.50)", "slider_off": "#3d4958",
        "row_hover": "rgba(255, 255, 255, 0.45)",
        "flash_ok": "#dcebe2", "flash_err": "#f2dedd",
        "neu_shadow": ("10px 10px 24px rgba(158, 172, 190, 0.6), "
                       "-10px -10px 24px rgba(253, 255, 255, 0.95)"),
        "neu_shadow_small": ("5px 5px 11px rgba(158, 172, 190, 0.6), "
                             "-5px -5px 11px rgba(253, 255, 255, 0.95)"),
        "neu_shadow_hover": ("7px 7px 15px rgba(158, 172, 190, 0.6), "
                             "-7px -7px 15px rgba(253, 255, 255, 0.95)"),
        "neu_inset": ("inset 3px 3px 7px rgba(158, 172, 190, 0.6), "
                      "inset -3px -3px 7px rgba(253, 255, 255, 0.95)"),
        "con_bg": "#e4eaf1", "con_ink": "#22303f", "con_dim": "#5b6777",
        "con_ok": "#006b2a", "con_bad": "#a62b28",
        "con_shadow": ("inset 5px 5px 10px rgba(158, 172, 190, 0.55), "
                       "inset -5px -5px 10px rgba(253, 255, 255, 0.9)"),
    },
    "dark": {
        "bg": "#212831", "panel": "#212831", "panel2": "#272e38",
        "ink": "#e7ecf2", "ink2": "#afb8c4",
        "line": "rgba(213, 223, 235, 0.14)",
        "line_strong": "rgba(213, 223, 235, 0.25)",
        "card_line": "rgba(255, 255, 255, 0.05)",
        "accent": "#87bafd", "accent_hover": "#98c7ff",
        "accent_press": "#74a7e8",
        "accent_soft": "rgba(135, 186, 253, 0.16)", "on_accent": "#091628",
        "link": "#98c7ff",
        "ok": "#86e79c", "bad": "#ff958a", "off": "#afb8c4",
        "off_line": "rgba(213, 223, 235, 0.50)", "slider_off": "#afb8c4",
        "row_hover": "rgba(255, 255, 255, 0.05)",
        "flash_ok": "#1e3326", "flash_err": "#3a2222",
        "neu_shadow": ("10px 10px 24px rgba(9, 16, 24, 0.85), "
                       "-10px -10px 24px rgba(57, 64, 74, 0.7)"),
        "neu_shadow_small": ("5px 5px 11px rgba(9, 16, 24, 0.85), "
                             "-5px -5px 11px rgba(57, 64, 74, 0.7)"),
        "neu_shadow_hover": ("7px 7px 15px rgba(9, 16, 24, 0.85), "
                             "-7px -7px 15px rgba(57, 64, 74, 0.7)"),
        "neu_inset": ("inset 3px 3px 7px rgba(9, 16, 24, 0.85), "
                      "inset -3px -3px 7px rgba(57, 64, 74, 0.7)"),
        "con_bg": "#10171f", "con_ink": "#eaeff5", "con_dim": "#afb8c4",
        "con_ok": "#75df8f", "con_bad": "#ff958a",
        "con_shadow": ("inset 5px 5px 10px rgba(2, 6, 13, 0.8), "
                       "inset -3px -3px 8px rgba(49, 57, 66, 0.5)"),
    },
}

# Accent presets. Each one uses a single hue. `switch_on` is the pale track
# the design uses when a service is on.
ACCENT_NAMES = {
    "blue": "Blue",
    "teal": "Teal",
    "violet": "Violet",
    "rose": "Rose",
}

ACCENTS = {
    "light": {
        "blue": {
            "accent": "#1554b8", "accent_hover": "#1f5dc2",
            "accent_press": "#0548ab", "link": "#0a46a2",
            "accent_soft": "rgba(21, 84, 184, 0.14)",
            "on_accent": "#fcfcfc", "switch_on": "#bed2f3",
        },
        "teal": {
            "accent": "#006b5c", "accent_hover": "#00574b",
            "accent_press": "#005248", "link": "#00574b",
            "accent_soft": "rgba(0, 107, 92, 0.14)",
            "on_accent": "#f7fffc", "switch_on": "#acdcd8",
        },
        "violet": {
            "accent": "#6a3bb8", "accent_hover": "#592fa0",
            "accent_press": "#572f9c", "link": "#5d34a5",
            "accent_soft": "rgba(106, 59, 184, 0.14)",
            "on_accent": "#fcf9ff", "switch_on": "#d6caee",
        },
        "rose": {
            "accent": "#a3224e", "accent_hover": "#8a1c42",
            "accent_press": "#8a1c42", "link": "#8a1c42",
            "accent_soft": "rgba(163, 34, 78, 0.14)",
            "on_accent": "#fff7fa", "switch_on": "#ecc4d6",
        },
    },
    "dark": {
        "blue": {
            "accent": "#87bafd", "accent_hover": "#98c7ff",
            "accent_press": "#74a7e8", "link": "#98c7ff",
            "accent_soft": "rgba(135, 186, 253, 0.16)",
            "on_accent": "#091628", "switch_on": "#2a3d5d",
        },
        "teal": {
            "accent": "#66d1bd", "accent_hover": "#85ddcc",
            "accent_press": "#4fb9a6", "link": "#85ddcc",
            "accent_soft": "rgba(102, 209, 189, 0.16)",
            "on_accent": "#06221e", "switch_on": "#054744",
        },
        "violet": {
            "accent": "#b79bfa", "accent_hover": "#c9b4fc",
            "accent_press": "#a385ec", "link": "#c9b4fc",
            "accent_soft": "rgba(183, 155, 250, 0.16)",
            "on_accent": "#17102c", "switch_on": "#423658",
        },
        "rose": {
            "accent": "#f38bb0", "accent_hover": "#f7a6c3",
            "accent_press": "#e0789d", "link": "#f7a6c3",
            "accent_soft": "rgba(243, 139, 176, 0.16)",
            "on_accent": "#2a0c16", "switch_on": "#552f42",
        },
    },
}


CONSOLE_SIZES = {
    "small": "9pt",
    "medium": "9.75pt",
    "large": "11pt",
}


def _motion_shadows(theme):
    """Raised, lifted and pressed shadows with matching layers.

    GTK can only animate between shadow lists of the same shape, so every
    state has two outer and two inset layers; unused ones are invisible.
    """
    dark, light = (("9, 16, 24", 0.85), ("57, 64, 74", 0.7))         if theme == "dark" else (("158, 172, 190", 0.6), ("253, 255, 255", 0.95))

    def pair(size, blur, inset=""):
        return ", ".join(
            f"{inset}{sign * size}px {sign * size}px {blur}px "
            f"rgba({rgb}, {alpha if size else 0})"
            for sign, (rgb, alpha) in ((1, dark), (-1, light)))

    def state(out=0, out_blur=0, sunk=0, sunk_blur=0):
        return pair(out, out_blur) + ", " + pair(sunk, sunk_blur, "inset ")

    return {
        "flat": state(),
        "raised": state(out=4, out_blur=9),
        "lifted": state(out=7, out_blur=15),
        "pressed": state(sunk=3, sunk_blur=7),
        "sunk": state(sunk=2, sunk_blur=4),
    }


def palette_for(theme="light", accent="blue", console_size="medium"):
    """The theme palette plus one accent preset."""
    palette = dict(PALETTES.get(theme, PALETTES["light"]))
    presets = ACCENTS.get(theme, ACCENTS["light"])
    palette.update(presets.get(accent, presets["blue"]))
    palette.update(_motion_shadows(theme))
    palette["console_size"] = CONSOLE_SIZES.get(
        console_size, CONSOLE_SIZES["medium"])
    return palette


CSS_TEMPLATE = Template("""
/* Neumorphism: one soft surface, extruded panels, inset console. */
* {
    font-family: "Manrope", "IBM Plex Sans", "Noto Sans", sans-serif;
    font-size: 10.5pt;
    -gtk-icon-shadow: none;
}

window, window.background, dialog, dialog.background, .background {
    background-color: $bg;
    color: $ink;
}
headerbar {
    background-color: $bg;
    background-image: none;
    border-bottom: 1px solid $line;
    box-shadow: none;
    min-height: 44px;
    padding: 0 6px;
}
headerbar label.titletext {
    font-size: 10.5pt;
    font-weight: 700;
    color: $ink;
}
headerbar button.winbtn {
    background-color: $panel;
    background-image: none;
    border: 1px solid $card_line;
    box-shadow: $raised;
    min-width: 36px;
    min-height: 32px;
    padding: 0;
    margin: 0 2px;
    border-radius: 9px;
    color: $ink;
    font-size: 10pt;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
headerbar button.winbtn:hover {
    background-color: $panel2;
    box-shadow: $lifted;
}
headerbar button.winbtn:active {
    background-color: $panel2;
    box-shadow: $pressed;
}
headerbar button.winbtn.closebtn:hover {
    background-color: #c42b1c;
    color: #ffffff;
    box-shadow: none;
}
headerbar button.winbtn.closebtn:hover label { color: #ffffff; }

viewport, scrolledwindow, scrolledwindow viewport {
    background-color: transparent;
}
/* No white edge flash when the page is pulled past its end. */
scrolledwindow undershoot.top,
scrolledwindow undershoot.bottom,
scrolledwindow overshoot.top,
scrolledwindow overshoot.bottom,
scrolledwindow overshoot,
scrolledwindow undershoot {
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
}

/* Cards: soft same-colour surface, hairline highlight, double shadow. */
frame.panel, box.panel {
    background-color: $panel;
    border: 1px solid $card_line;
    border-radius: 26px;
    box-shadow: $neu_shadow;
}
frame.panel > border { border: none; }
box.panel.tools {
    padding: 8px;
    border-radius: 26px;
}

/* -- typography --------------------------------------------------------- */

label.greeting {
    font-size: 10pt;
    color: $ink2;
    margin-bottom: 1px;
}
label.page-title {
    font-size: 21pt;
    font-weight: 700;
    color: $ink;
}
label.summary {
    font-size: 10pt;
    color: $ink2;
}
label.summary-strong {
    font-size: 10pt;
    font-weight: 600;
    color: $ink;
}
label.summary-up {
    font-size: 10pt;
    color: $ink2;
    font-family: "JetBrains Mono", "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    margin-left: 6px;
}
label.h2 {
    font-size: 11.25pt;
    font-weight: 700;
    color: $ink;
}
label.k {
    font-size: 9pt;
    color: $ink2;
}
label.v {
    font-family: "JetBrains Mono", "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 10.5pt;
    font-weight: 600;
    color: $ink;
}
label.v.muted { color: $ink2; }
label.version {
    font-size: 9.75pt;
    color: $ink2;
}
box.foot {
    border-top: 1px solid $line;
    padding-top: 10px;
}
label.svc-name {
    font-size: 13.5pt;
    font-weight: 700;
    color: $ink;
}
label.svc-state {
    font-size: 10pt;
    font-weight: 600;
    color: $off;
}
label.svc-state.running { color: $ok; }
label.svc-state.busy { color: $accent; }
label.svc-state.error { color: $bad; }
label.state-glyph {
    font-size: 9pt;
    color: $ink2;
}
label.state-glyph.running { color: $ok; }
label.state-glyph.busy { color: $accent; }
label.state-glyph.error { color: $bad; }
label.summary-glyph {
    font-size: 9pt;
    color: $ink2;
}
label.summary-glyph.running { color: $ok; }
label.summary-glyph.partial { color: $ink2; }

/* The pill around the service state: sunk while stopped, raised when on. */
box.status {
    border: 1px solid transparent;
    border-radius: 999px;
    padding: 1px 11px 1px 9px;
    box-shadow: $sunk;
    transition: box-shadow 320ms cubic-bezier(0.2, 0, 0, 1);
}
box.status.running { box-shadow: $raised; }
box.status label.svc-state,
box.status label.summary-strong { font-size: 9.75pt; }

/* -- buttons ------------------------------------------------------------ */

button.btn {
    background-image: none;
    background-color: $panel;
    border: 1px solid $card_line;
    border-radius: 14px;
    min-height: 38px;
    padding: 0 18px;
    color: $ink;
    font-weight: 600;
    box-shadow: $raised;
    text-shadow: none;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
button.btn:hover {
    background-color: $panel2;
    box-shadow: $lifted;
}
button.btn:active {
    background-color: $panel2;
    box-shadow: $pressed;
}
button.btn.primary {
    background-color: $accent;
    border-color: transparent;
    color: $on_accent;
    box-shadow: 0 3px 8px $accent_soft, 0 0 0 transparent, inset 0 1px 0 rgba(255, 255, 255, 0.16), inset 0 0 0 transparent;
}
button.btn.primary:hover {
    background-color: $accent_hover;
    border-color: transparent;
    box-shadow: 0 6px 14px $accent_soft, 0 0 0 transparent, inset 0 1px 0 rgba(255, 255, 255, 0.16), inset 0 0 0 transparent;
}
button.btn.primary:active {
    background-color: $accent_press;
    box-shadow: 0 0 0 transparent, 0 0 0 transparent, inset 3px 3px 7px rgba(0, 0, 0, 0.28), inset -2px -2px 6px rgba(255, 255, 255, 0.14);
}
button.btn:disabled {
    background-color: $panel;
    border-color: $card_line;
    color: $ink2;
    box-shadow: none;
    opacity: 0.5;
}
button.btn:disabled:hover {
    background-color: $panel;
    box-shadow: none;
}
button.btn.sm {
    min-height: 32px;
    padding: 0 15px;
    font-size: 9.75pt;
}
button.btn.sm.trail { padding-right: 13px; }
button.btn.icon {
    min-width: 38px;
    min-height: 38px;
    padding: 0;
    font-size: 12pt;
}
button.btn.sm.icon {
    min-width: 32px;
    min-height: 32px;
}
button.btn.lg {
    min-height: 40px;
    padding: 0 24px;
    font-size: 10.5pt;
}
button.btn.ghost {
    background-color: transparent;
    border-color: transparent;
    color: $link;
    padding: 0 13px;
    min-height: 32px;
    font-size: 9.75pt;
    box-shadow: $flat;
}
button.btn.ghost:hover {
    background-color: $accent_soft;
    box-shadow: $flat;
}
button.btn.ghost.quiet { color: $ink2; }
button.btn.ghost.quiet:hover { background-color: $row_hover; color: $ink; }

button.tool {
    background-color: $panel;
    background-image: none;
    border: 1px solid $card_line;
    border-radius: 14px;
    min-height: 44px;
    padding: 0 8px;
    color: $ink;
    font-weight: 600;
    box-shadow: $raised;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
button.tool:hover {
    background-color: $panel2;
    box-shadow: $lifted;
}
button.tool:active {
    background-color: $panel2;
    box-shadow: $pressed;
}
image.toolicon { color: $link; -gtk-icon-style: symbolic; }
label.tool { font-size: 10pt; }

button.footlink {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 10px;
    color: $link;
    min-height: 32px;
    padding: 0 14px;
    font-size: 9.75pt;
    box-shadow: $flat;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
button.footlink:hover { background-color: $accent_soft;
    box-shadow: $flat;
}
button.footlink:active, button.btn.ghost:active { box-shadow: $pressed; }
button.footlink.quiet { color: $ink2; }
button.footlink.quiet:hover { background-color: $row_hover; color: $ink; }

/* -- services ----------------------------------------------------------- */

eventbox.svcrow {
    background-color: transparent;
    border-radius: 0;
    transition: background-color 280ms ease;
}
eventbox.svcrow:hover { background-color: $row_hover; }
eventbox.svcrow.flash-ok { background-color: $flash_ok; }
eventbox.svcrow.flash-err { background-color: $flash_err; }

/* -- console ------------------------------------------------------------ */

textview.console, textview.console text {
    background-color: transparent;
    color: $con_ink;
    font-family: "JetBrains Mono", "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: $console_size;
}
textview.console selection {
    background-color: $accent;
    color: $on_accent;
}
scrolledwindow.console-scroll {
    background-color: $con_bg;
    border: 1px solid transparent;
    border-radius: 20px;
    box-shadow: $con_shadow;
}
box.console-empty {
    background-color: $con_bg;
    border: 1px solid transparent;
    border-radius: 20px;
    box-shadow: $con_shadow;
}
label.empty-title {
    font-size: 11.25pt;
    font-weight: 600;
    color: $con_ink;
}
label.empty-sub {
    font-size: $console_size;
    color: $con_dim;
}
frame.peekbar, eventbox.peekbar {
    background-color: $con_bg;
    border: 1px solid transparent;
    border-radius: 20px;
    min-height: 40px;
    box-shadow: $con_shadow;
}
label.peek {
    font-family: "JetBrains Mono", "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: $console_size;
    color: $con_ink;
}
label.peek-dim { color: $con_dim; }

/* -- update notice ------------------------------------------------------ */

box.notice {
    background-color: $panel;
    border: 1px solid $card_line;
    border-radius: 20px;
    padding: 10px 12px 10px 16px;
    box-shadow: $neu_shadow_small;
}
label.notice-text {
    font-size: 10.25pt;
    font-weight: 600;
    color: $ink;
}
label.notice-sub {
    font-size: 9.5pt;
    color: $ink2;
}

/* -- dialog fields ------------------------------------------------------ */

box.sheet {
    background-color: $panel;
    border: 1px solid $card_line;
    border-radius: 22px;
    padding: 16px;
    box-shadow: $neu_shadow_small;
}
label.field-label {
    font-size: 9.75pt;
    font-weight: 600;
    color: $ink2;
}
label.hint {
    font-size: 9.25pt;
    color: $ink2;
}
label.field-error {
    font-size: 9.5pt;
    color: $bad;
}
entry {
    background-color: $panel;
    background-image: none;
    border: 1px solid $card_line;
    border-radius: 14px;
    min-height: 38px;
    padding: 0 12px;
    color: $ink;
    box-shadow: $neu_inset;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
entry:focus {
    border-color: $accent;
    box-shadow: $neu_inset, 0 0 0 2px $accent_soft;
}
combobox button {
    background-color: $panel;
    background-image: none;
    border: 1px solid $card_line;
    border-radius: 14px;
    min-height: 38px;
    padding: 0 12px;
    color: $ink;
    box-shadow: $neu_shadow_small;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
combobox button:hover { background-color: $panel2; }
checkbutton { color: $ink; }
checkbutton check {
    background-color: $panel;
    background-image: none;
    border: 1px solid $card_line;
    border-radius: 6px;
    min-width: 16px;
    min-height: 16px;
    box-shadow: $neu_inset;
    color: $on_accent;
    transition: background-color 200ms cubic-bezier(0.2, 0, 0, 1), border-color 200ms cubic-bezier(0.2, 0, 0, 1), box-shadow 200ms cubic-bezier(0.2, 0, 0, 1), color 200ms cubic-bezier(0.2, 0, 0, 1), opacity 200ms cubic-bezier(0.2, 0, 0, 1);
}
checkbutton check:checked {
    background-color: $accent;
    border-color: $accent;
    box-shadow: none;
}
checkbutton check:checked:hover { background-color: $accent_hover; }

/* Dialog buttons get the same breathing room as the content above. */
.dialog-action-box {
    border-top: 1px solid $line;
    padding: 14px 20px 18px;
}
.dialog-action-area button { margin-left: 10px; min-width: 64px; }

/* Drop-down lists match the panel. */
menu {
    background-color: $panel2;
    border: 1px solid $line;
    padding: 6px;
}
menuitem {
    min-height: 30px;
    padding: 0 12px;
    border-radius: 10px;
    color: $ink;
}
menuitem:hover { background-color: $accent_soft; color: $ink; }

/* -- misc --------------------------------------------------------------- */

separator.hairline {
    background-color: $line;
    min-height: 1px;
}

popover.background, popover {
    background-color: transparent;
    border: none;
    box-shadow: none;
}
popover > contents {
    background-color: $panel;
    border: 1px solid $card_line;
    border-radius: 18px;
    padding: 6px;
    box-shadow: $neu_shadow;
}
button.menu-item {
    background-color: transparent;
    border-color: transparent;
    border-radius: 10px;
    color: $ink;
    padding: 0 14px;
    min-height: 38px;
    font-size: 10.5pt;
    font-weight: 500;
    box-shadow: none;
}
button.menu-item:hover {
    background-color: $accent_soft;
    border-color: transparent;
}

scrollbar {
    background-color: transparent;
    border: none;
}
scrollbar slider {
    background-color: $line_strong;
    border: none;
    border-radius: 999px;
    min-width: 7px;
    min-height: 7px;
    margin: 2px;
}
scrollbar slider:hover { background-color: $ink2; }
""")

def build_css(theme="light", accent="blue", console_size="medium",
              still=False):
    """The style sheet; *still* drops transitions for an instant swap."""
    css = CSS_TEMPLATE.safe_substitute(
        palette_for(theme, accent, console_size))
    if still:
        css = re.sub(r"\n\s*transition:[^;]+;", "", css)
    return css


CSS = build_css()


# ---------------------------------------------------------------------------
# widgets
# ---------------------------------------------------------------------------

def _css_rgba(value, alpha=None):
    """Turn one of the palette's CSS colours into a cairo-friendly tuple."""
    text = value.strip()
    if text.startswith("#"):
        text = text.lstrip("#")
        if len(text) == 3:
            text = "".join(char * 2 for char in text)
        red, green, blue = (int(text[i:i + 2], 16) / 255
                            for i in (0, 2, 4))
        return red, green, blue, 1.0 if alpha is None else alpha
    match = re.match(r"rgba?\(([^)]+)\)", text)
    if match:
        parts = [part.strip() for part in match.group(1).split(",")]
        red, green, blue = (float(part) / 255 for part in parts[:3])
        value_alpha = float(parts[3]) if len(parts) > 3 else 1.0
        return red, green, blue, value_alpha if alpha is None else alpha
    return 0.0, 0.0, 0.0, 1.0


def _rounded(ctx, x, y, width, height, radius):
    radius = min(radius, width / 2, height / 2)
    ctx.new_sub_path()
    ctx.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    ctx.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    ctx.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    ctx.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    ctx.close_path()
