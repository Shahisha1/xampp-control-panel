"""Colour palettes and the GTK style sheet, plus small cairo helpers."""

import math
import re
from string import Template


PALETTES = {
    # Values converted from the design's OKLCH palette to sRGB.
    "light": {
        "bg": "#f1f5fa", "panel": "#fcfeff", "panel2": "#ecf1f7",
        "ink": "#172232", "ink2": "#4e5969",
        "line": "rgba(23, 34, 50, 0.13)", "line_strong": "rgba(23, 34, 50, 0.26)",
        "accent": "#085dc7", "accent_hover": "#0a52ac",
        "accent_soft": "rgba(8, 93, 199, 0.10)", "on_accent": "#fafcff",
        "ok": "#006b39", "bad": "#b32322",
        "switch_off": "#ecf1f7", "slider_off": "#4e5969",
        "con_bg": "#121d2d", "con_ink": "#e0e5ed",
        "con_dim": "#99a6b8", "con_ok": "#6ad895", "con_bad": "#ff958a",
        "flash_ok": "#e2f2e9", "flash_err": "#fbe7e5",
        "row_hover": "#f5f8fc",
        "inset": "inset 0 1px 0 rgba(255, 255, 255, 0.6)",
        "shadow": ("0 1px 1px rgba(23, 34, 50, 0.05), "
                   "0 2px 5px rgba(23, 34, 50, 0.05), "
                   "0 10px 24px rgba(23, 34, 50, 0.12)"),
    },
    "dark": {
        "bg": "#0e141d", "panel": "#19212c", "panel2": "#232d3c",
        "ink": "#e7ebf2", "ink2": "#abb5c5",
        "line": "rgba(231, 235, 242, 0.11)", "line_strong": "rgba(231, 235, 242, 0.22)",
        "accent": "#76acfc", "accent_hover": "#8fbcfd",
        "accent_soft": "rgba(118, 172, 252, 0.14)", "on_accent": "#0a1628",
        "ok": "#6cd092", "bad": "#ff958a",
        "switch_off": "#232d3c", "slider_off": "#abb5c5",
        "con_bg": "#060b14", "con_ink": "#e0e5ed",
        "con_dim": "#99a6b8", "con_ok": "#6ad895", "con_bad": "#ff958a",
        "flash_ok": "#1b3327", "flash_err": "#3a2222",
        "row_hover": "#1f2834",
        "inset": "inset 0 1px 0 rgba(255, 255, 255, 0.06)",
        "shadow": ("0 1px 1px rgba(4, 10, 20, 0.35), "
                   "0 2px 5px rgba(4, 10, 20, 0.25), "
                   "0 12px 28px rgba(4, 10, 20, 0.55)"),
    },
}

CSS_TEMPLATE = Template("""
* {
    font-family: "IBM Plex Sans", "Noto Sans", "Segoe UI", sans-serif;
    font-size: 10.5pt;
    -gtk-icon-shadow: none;
}

window, window.background, .background {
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
    font-weight: 600;
    color: $ink;
}
headerbar button.winbtn {
    background: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    min-width: 42px;
    min-height: 30px;
    padding: 0;
    margin: 0 1px;
    border-radius: 6px;
    color: $ink;
    font-size: 10pt;
}
headerbar button.winbtn:hover { background-color: $panel2; }
headerbar button.winbtn:active { background-color: $line; }
headerbar button.winbtn.closebtn:hover { background-color: #c42b1c; }
headerbar button.winbtn.closebtn:hover label { color: #ffffff; }

viewport, scrolledwindow, scrolledwindow viewport {
    background-color: transparent;
}

/* Panels use the design's translucent hairline and layered shadow. */
frame.panel, box.panel {
    background-color: $panel;
    border: 1px solid $line;
    border-radius: 18px;
    box-shadow: $shadow, $inset;
}
frame.panel > border { border: none; }
box.panel.tools {
    padding: 6px;
    border-radius: 16px;
}

/* -- typography --------------------------------------------------------- */

label.greeting {
    font-size: 9.5pt;
    color: $ink2;
    margin-bottom: 1px;
}
label.page-title {
    font-size: 16.5pt;
    font-weight: 600;
    color: $ink;
}
label.summary {
    font-size: 9.75pt;
    color: $ink2;
}
label.summary-strong {
    font-size: 9.75pt;
    font-weight: 600;
    color: $ink;
}
label.summary-up {
    font-size: 9.75pt;
    color: $ink2;
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    margin-left: 6px;
}
label.h2 {
    font-size: 11.25pt;
    font-weight: 600;
    color: $ink;
}
label.k {
    font-size: 9pt;
    color: $ink2;
}
label.v {
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.75pt;
    font-weight: 500;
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
    font-size: 12.75pt;
    font-weight: 600;
    color: $ink;
}
label.svc-state {
    font-size: 9.75pt;
    font-weight: 500;
    color: $ink2;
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

/* -- buttons ------------------------------------------------------------ */

button.btn {
    background-image: none;
    background-color: $panel;
    border: 1px solid $line_strong;
    border-radius: 10px;
    min-height: 36px;
    padding: 0 15px;
    color: $ink;
    font-weight: 500;
    box-shadow: $inset;
    text-shadow: none;
    transition: background-color 150ms ease, border-color 150ms ease;
}
button.btn:hover { background-color: $panel2; }
button.btn:active { background-color: $panel2; }
button.btn.primary {
    background-color: $accent;
    border-color: transparent;
    color: $on_accent;
    font-weight: 600;
    box-shadow: 0 1px 2px rgba(23, 34, 50, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.18);
}
button.btn.primary:hover { background-color: $accent_hover; border-color: transparent; }
button.btn:disabled {
    background-color: $panel2;
    border-color: $line;
    color: $ink2;
    box-shadow: none;
    opacity: 0.55;
}
button.btn:disabled:hover { background-color: $panel2; }
button.btn.sm {
    min-height: 32px;
    padding: 0 12px;
    font-size: 9.75pt;
}
button.btn.sm.trail { padding-right: 10px; }
button.btn.icon {
    min-width: 36px;
    min-height: 36px;
    padding: 0;
    font-size: 12pt;
}
button.btn.sm.icon {
    min-width: 32px;
    min-height: 32px;
}
button.btn.lg {
    min-height: 40px;
    padding: 0 22px;
    font-size: 11.25pt;
}
button.btn.ghost {
    background-color: transparent;
    border-color: transparent;
    color: $accent;
    padding: 0 12px;
    min-height: 32px;
    font-size: 9.75pt;
    box-shadow: none;
}
button.btn.ghost:hover { background-color: $accent_soft; }
button.btn.ghost.quiet { color: $ink2; }
button.btn.ghost.quiet:hover { background-color: $panel2; color: $ink; }

button.tool {
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 10px;
    min-height: 46px;
    padding: 0 10px;
    color: $ink;
    box-shadow: none;
    transition: background-color 150ms ease;
}
button.tool:hover { background-color: $panel2; }
button.tool:active { background-color: $line; }
image.toolicon { color: $accent; -gtk-icon-style: symbolic; }
label.tool { font-size: 10.5pt; }

button.footlink {
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    border-radius: 10px;
    color: $accent;
    min-height: 32px;
    padding: 0 12px;
    font-size: 9.75pt;
    box-shadow: none;
    transition: background-color 150ms ease;
}
button.footlink:hover { background-color: $accent_soft; }
button.footlink.quiet { color: $ink2; }
button.footlink.quiet:hover { background-color: $panel2; color: $ink; }

/* -- services ----------------------------------------------------------- */

eventbox.svcrow {
    background-color: transparent;
    border-radius: 0;
    transition: background-color 700ms ease;
}
eventbox.svcrow:hover { background-color: $row_hover; }
eventbox.svcrow.flash-ok { background-color: $flash_ok; }
eventbox.svcrow.flash-err { background-color: $flash_err; }

/* -- console ------------------------------------------------------------ */

textview.console, textview.console text {
    background-color: transparent;
    color: $con_ink;
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.75pt;
}
scrolledwindow.console-scroll {
    background-color: $con_bg;
    border: 1px solid $line;
    border-radius: 16px;
    box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.25);
}
box.console-empty {
    background-color: $con_bg;
    border: 1px solid $line;
    border-radius: 16px;
    box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.25);
}
label.empty-title {
    font-size: 11.25pt;
    font-weight: 600;
    color: $con_ink;
}
label.empty-sub {
    font-size: 9.75pt;
    color: $con_dim;
}
frame.peekbar, eventbox.peekbar {
    background-color: $con_bg;
    border: 1px solid $line;
    border-radius: 16px;
    min-height: 40px;
}
label.peek {
    font-family: "IBM Plex Mono", "DejaVu Sans Mono", monospace;
    font-size: 9.75pt;
    color: $con_ink;
}
label.peek-dim { color: $con_dim; }

/* -- update notice ------------------------------------------------------ */

box.notice {
    background-color: $panel;
    border: 1px solid $line;
    border-radius: 14px;
    padding: 10px 12px 10px 16px;
    box-shadow: $inset;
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
    border: 1px solid $line;
    border-radius: 16px;
    padding: 16px;
    box-shadow: $inset;
}
label.field-label {
    font-size: 9.75pt;
    font-weight: 500;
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
    background-color: $panel2;
    background-image: none;
    border: 1px solid $line;
    border-radius: 9px;
    min-height: 34px;
    padding: 0 10px;
    color: $ink;
    box-shadow: none;
    transition: border-color 150ms ease, box-shadow 150ms ease;
}
entry:focus {
    border-color: $accent;
    box-shadow: 0 0 0 2px $accent_soft;
}
combobox button {
    background-color: $panel2;
    background-image: none;
    border: 1px solid $line;
    border-radius: 9px;
    min-height: 34px;
    padding: 0 10px;
    color: $ink;
    box-shadow: none;
}
combobox button:hover { background-color: $row_hover; }
checkbutton { color: $ink; }
checkbutton check {
    background-color: $panel2;
    background-image: none;
    border: 1px solid $line_strong;
    border-radius: 5px;
    min-width: 15px;
    min-height: 15px;
    box-shadow: none;
    color: $on_accent;
}
checkbutton check:checked {
    background-color: $accent;
    border-color: $accent;
}
checkbutton check:checked:hover { background-color: $accent_hover; }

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
    border: 1px solid $line_strong;
    border-radius: 12px;
    padding: 6px;
    box-shadow: $shadow;
}
button.menu-item {
    background-color: transparent;
    border-color: transparent;
    border-radius: 6px;
    color: $ink;
    padding: 0 12px;
    min-height: 38px;
    font-size: 10.5pt;
    font-weight: 400;
    box-shadow: none;
}
button.menu-item:hover {
    background-color: $accent_soft;
    border-color: transparent;
}
""")

CSS = CSS_TEMPLATE.safe_substitute(PALETTES["light"])


def build_css(theme="light"):
    palette = PALETTES.get(theme, PALETTES["light"])
    return CSS_TEMPLATE.safe_substitute(palette)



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
