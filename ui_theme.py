"""Colours, display scale, translation helpers and small themed widgets.

Colours and SCALE are module globals that set_appearance()/the app replace at
runtime. Other modules read them as ui_theme.NAME (imported as th) so they
always see the current theme; never copy them with "from ui_theme import BG".
"""
import os
import tkinter as tk

from i18n import translate
from path_utils import display_path, display_text
from utils import format_size as _format_size

BG = "#F3F6F8"
WHITE = "#FFFFFF"
INK = "#182F39"
MUTED = "#6B7F88"
LINE = "#DDE5E9"
TEAL = "#117D71"
TEAL_LIGHT = "#E8F5F1"
NAV = "#132E35"
NAV_ACTIVE = "#29464E"
AMBER = "#9C6821"
RED = "#AF4146"
FONT = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
ON_ACCENT = "#FFFFFF"
NAV_TEXT = "#FFFFFF"
ENTRY_BG = WHITE
HEADING_BG = "#F6F8FA"
SELECT_BG = "#E8F2F5"
HOVER_BG = "#EDF2F5"
DETAIL_BG = "#F7F9FA"
STATUS_BLUE = "#566992"
BUTTON_HOVER = "#0C695F"
DISABLED_BG = "#E7ECEF"
DISABLED_FG = "#586870"
DISABLED_BORDER = "#BCC8CE"
_language = "lt"
# Screen scale: 1.0 at 100 % Windows scaling (96 DPI), 1.25 at 125 %, 1.5 at 150 % ...
# Fonts are given in points and scale by themselves; pixel sizes go through S().
SCALE = 1.0


def detect_scale(root):
    try:
        return max(1.0, min(3.0, float(root.winfo_fpixels("1i")) / 96.0))
    except (tk.TclError, ValueError):
        return 1.0


def S(value):
    """A design size in pixels (at 100 %) converted for the current screen scale."""
    return int(round(value * SCALE))


def fit_window(window, width, height, min_width, min_height):
    """Size a window by design pixels, scaled, but never larger than the screen."""
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    min_w, min_h = min(S(min_width), screen_w - S(40)), min(S(min_height), screen_h - S(90))
    w = max(min_w, min(S(width), screen_w - S(60)))
    h = max(min_h, min(S(height), screen_h - S(90)))
    window.geometry(f"{w}x{h}")
    window.minsize(min_w, min_h)
    return w, h


def rescale_window(window, width, height, min_width, min_height):
    """Keep a window's size (in pixels, already scaled) after a DPI change, within the screen."""
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    min_w, min_h = min(S(min_width), screen_w - S(40)), min(S(min_height), screen_h - S(90))
    w = max(min_w, min(int(width), screen_w - S(20)))
    h = max(min_h, min(int(height), screen_h - S(60)))
    window.minsize(min_w, min_h)
    window.geometry(f"{w}x{h}")
    return w, h


def T(value):
    return display_text(translate(value, _language))


def format_size(size):
    rendered = _format_size(size)
    return rendered.replace(",", ".") if _language == "en" else rendered


def set_appearance(language, theme):
    global _language, BG, WHITE, INK, MUTED, LINE, TEAL, TEAL_LIGHT, NAV, NAV_ACTIVE
    global AMBER, RED, ON_ACCENT, NAV_TEXT, ENTRY_BG, HEADING_BG, SELECT_BG, HOVER_BG
    global DETAIL_BG, STATUS_BLUE, BUTTON_HOVER
    global DISABLED_BG, DISABLED_FG, DISABLED_BORDER
    _language = language
    if theme == "dark":
        BG, WHITE, INK, MUTED, LINE = "#111F26", "#1B2B33", "#E8F2F4", "#A8BFC7", "#38505B"
        TEAL, TEAL_LIGHT, NAV, NAV_ACTIVE = "#5AD4C1", "#21443F", "#0C171D", "#29434D"
        AMBER, RED = "#F4C075", "#FA9398"
        ON_ACCENT, NAV_TEXT = "#09251F", "#E8F2F4"
        ENTRY_BG, HEADING_BG, SELECT_BG, HOVER_BG = "#233740", "#263A44", "#31565A", "#30454F"
        DETAIL_BG, STATUS_BLUE, BUTTON_HOVER = "#21343D", "#A6C2F4", "#74E2D0"
        DISABLED_BG, DISABLED_FG, DISABLED_BORDER = "#2A3B45", "#B4C2CA", "#50636E"
    else:
        BG, WHITE, INK, MUTED, LINE = "#F3F6F8", "#FFFFFF", "#182F39", "#6B7F88", "#DDE5E9"
        TEAL, TEAL_LIGHT, NAV, NAV_ACTIVE = "#117D71", "#E8F5F1", "#132E35", "#29464E"
        AMBER, RED = "#9C6821", "#AF4146"
        ON_ACCENT, NAV_TEXT = "#FFFFFF", "#FFFFFF"
        ENTRY_BG, HEADING_BG, SELECT_BG, HOVER_BG = WHITE, "#F6F8FA", "#E8F2F5", "#EDF2F5"
        DETAIL_BG, STATUS_BLUE, BUTTON_HOVER = "#F7F9FA", "#566992", "#0C695F"
        DISABLED_BG, DISABLED_FG, DISABLED_BORDER = "#E7ECEF", "#586870", "#BCC8CE"


class UiTextVar(tk.StringVar):
    """Translate messages when they are presented, without changing file paths or filter keys."""
    def set(self, value):
        super().set(T(value))


class PathTextVar(tk.StringVar):
    """Keep path entries readable, including paths pasted into the Tk widget."""
    def __init__(self, *args, **kwargs):
        if "value" in kwargs:
            kwargs["value"] = display_path(kwargs["value"])
        super().__init__(*args, **kwargs)
        self.trace_add("write", self._display_path)

    def _display_path(self, *args):
        value = self.get()
        cleaned = display_path(value)
        if cleaned != value:
            self.set(cleaned)


def label(parent, text="", size=10, color=None, bold=False, bg=None, **kwargs):
    return tk.Label(parent, text=T(text), bg=bg or parent.cget("bg"), fg=color or INK,
                    font=(FONT, size, "bold" if bold else "normal"), **kwargs)


class ThemedButton(tk.Button):
    """Classic Tk has no disabled background option; keep both states explicit."""
    _style_keys = ("background", "foreground", "activebackground", "activeforeground",
                   "cursor", "highlightbackground", "highlightcolor")

    def __init__(self, parent, preserve_disabled_colors=False, **kwargs):
        super().__init__(parent, **kwargs)
        self._preserve_disabled_colors = preserve_disabled_colors
        self._enabled_style = {key: self.cget(key) for key in self._style_keys}
        self._disabled_style = dict(background=DISABLED_BG, foreground=DISABLED_FG,
                                    activebackground=DISABLED_BG, activeforeground=DISABLED_FG,
                                    disabledforeground=DISABLED_FG, cursor="arrow",
                                    highlightbackground=DISABLED_BORDER, highlightcolor=DISABLED_BORDER)
        self._refresh_style()

    def _refresh_style(self):
        style = self._disabled_style if str(self.cget("state")) == "disabled" else self._enabled_style
        if self._preserve_disabled_colors and str(self.cget("state")) == "disabled":
            style = {**self._enabled_style, "disabledforeground": self._enabled_style["foreground"], "cursor": "arrow"}
        super().configure(**style)

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, str) or (cnf is None and not kwargs):
            return super().configure(cnf, **kwargs)
        options = dict(cnf or {})
        options.update(kwargs)
        result = super().configure(**options)
        for key, value in options.items():
            key = {"bg": "background", "fg": "foreground"}.get(key, key)
            if key in self._style_keys:
                self._enabled_style[key] = value
        self._refresh_style()
        return result

    config = configure


def button(parent, text, command, primary=False, danger=False, **kwargs):
    color = RED if danger else TEAL
    return ThemedButton(parent, text=T(text), command=command, bg=color if primary else WHITE,
                     fg=ON_ACCENT if primary else INK, activebackground=BUTTON_HOVER if primary else HOVER_BG,
                     activeforeground=ON_ACCENT if primary else INK, disabledforeground=DISABLED_FG,
                     relief="flat", bd=0, highlightthickness=1, cursor="hand2",
                     highlightbackground=color if primary else WHITE, highlightcolor=TEAL,
                     padx=15, pady=9, font=(FONT, 10, "bold"), **kwargs)


def card(parent, **kwargs):
    return tk.Frame(parent, bg=WHITE, highlightbackground=LINE, highlightthickness=1, **kwargs)


class SlimProgress(tk.Canvas):
    """A thin progress indicator with consistent sizing across Tk themes."""
    def __init__(self, parent):
        super().__init__(parent, height=5, bg=LINE, highlightthickness=0, bd=0)
        self.mode = "determinate"
        self.value = 0
        self.offset = 0
        self.timer = None
        self.bind("<Configure>", lambda event: self.draw())

    def configure(self, cnf=None, **kwargs):
        options = dict(cnf or {})
        options.update(kwargs)
        self.mode = options.pop("mode", getattr(self, "mode", "determinate"))
        self.value = options.pop("value", getattr(self, "value", 0))
        if options:
            super().configure(**options)
        if hasattr(self, "offset"):
            self.draw()

    config = configure

    def draw(self):
        self.delete("all")
        width = self.winfo_width()
        if self.mode == "indeterminate":
            left = self.offset * width
            right = min(width, left + width * .24)
        else:
            left, right = 0, width * min(100, max(0, self.value)) / 100
        self.create_rectangle(left, 0, right, self.winfo_height(), fill=TEAL, outline="")

    def start(self, interval=14):
        self.stop()
        self.offset = (self.offset + .025) % 1
        self.draw()
        self.timer = self.after(max(30, interval), lambda: self.start(interval))

    def stop(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None

    def destroy(self):
        self.stop()
        super().destroy()
