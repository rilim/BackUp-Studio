"""Windows DPI awareness: per-monitor v2 with fallbacks, and the DPI of a window.

With per-monitor v2 Windows no longer bitmap-stretches the window when it is
moved to a monitor with another scale (blurry text). Instead the application
must redraw itself at the new DPI; BackupApp does that when window_dpi()
reports a change. On older systems the process falls back to per-monitor v1,
then system awareness (the 2.x behaviour). Other platforms are unaffected.
"""
import os

PER_MONITOR_AWARE_V2 = -4  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
_level = "unaware"


def enable_awareness() -> str:
    """Call before any window exists. Returns the awareness level now in effect."""
    global _level
    if os.name != "nt":
        return _level
    import ctypes
    try:
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(PER_MONITOR_AWARE_V2)):
            _level = "per_monitor_v2"
            return _level
    except (AttributeError, OSError):
        pass
    for value, name in ((2, "per_monitor"), (1, "system")):
        try:
            if ctypes.windll.shcore.SetProcessDpiAwareness(value) == 0:
                _level = name
                return _level
        except (AttributeError, OSError):
            pass
    _level = current_awareness()  # Already set, for example by a manifest.
    return _level


def current_awareness() -> str:
    if os.name != "nt":
        return "unaware"
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        context = user32.GetThreadDpiAwarenessContext()
        value = user32.GetAwarenessFromDpiAwarenessContext(ctypes.c_void_p(context))
    except (AttributeError, OSError):
        return "unaware"
    return {0: "unaware", 1: "system", 2: "per_monitor"}.get(value, "unaware")


def per_monitor() -> bool:
    """True when windows must follow the DPI of the monitor they are on."""
    return _level in ("per_monitor_v2", "per_monitor")


def window_dpi(widget) -> int | None:
    """DPI of the monitor showing the widget's top-level window, or None if unknown."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        hwnd = int(widget.winfo_toplevel().wm_frame(), 16)
        value = int(ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(hwnd)))
    except (AttributeError, OSError, ValueError, RuntimeError):
        return None
    except Exception:  # tkinter.TclError without importing tkinter here.
        return None
    return value if 48 <= value <= 960 else None
