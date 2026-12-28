"""Windows' own frosted glass behind the page, for the glass skin.

Not pywebview's `transparent=True`: on this window that flag shows and activates
the form on every navigation, and it cannot be changed while the program runs.
An ordinary window can be put on glass and taken off it at any moment: the page
and the form stop painting their background, and the desktop window manager is
asked to draw its blur under the whole of the window.
"""
import ctypes
import threading
from ctypes import wintypes

from .. import log

_log = log.get("glass")

SOLID = "#1C1F24"               # the window's own colour when there is no glass

_dwm = ctypes.WinDLL("dwmapi")  # our own instance: pywebview types the shared one
DARK_MODE, CORNERS, BACKDROP = 20, 33, 38
CORNERS_DEFAULT, CORNERS_ROUND = 0, 2
BACKDROP_NONE, BACKDROP_ACRYLIC = 1, 3


class _MARGINS(ctypes.Structure):
    _fields_ = [(side, ctypes.c_int) for side in ("left", "right", "top", "bottom")]


_dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                       ctypes.c_void_p, wintypes.DWORD]
_dwm.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.POINTER(_MARGINS)]


def _set(hwnd: int, attribute: int, value: int) -> bool:
    return _dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4) == 0


def paint(form, on: bool, dark: bool) -> bool:
    """Put the window on glass or take it off. True when the glass is there.

    `form` is the native window. Windows before 11 22H2 refuses the backdrop;
    then nothing is touched and the page keeps its plain colour.
    """
    hwnd = form.Handle.ToInt64()
    if on and not _set(hwnd, BACKDROP, BACKDROP_ACRYLIC):
        _log.info("this Windows has no glass for windows — a plain colour instead")
        return False
    if not on:
        _set(hwnd, BACKDROP, BACKDROP_NONE)
    _set(hwnd, DARK_MODE, int(dark))
    _set(hwnd, CORNERS, CORNERS_ROUND if on else CORNERS_DEFAULT)
    # -1 is "the whole window"; one point is what pywebview gives it for the shadow.
    edge = -1 if on else 1
    _dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(_MARGINS(edge, edge, edge, edge)))

    from System import Action
    from System.Drawing import Color, ColorTranslator
    done = threading.Event()

    def colours():
        try:
            solid = ColorTranslator.FromHtml(SOLID)
            form.webview.DefaultBackgroundColor = Color.Transparent if on else solid
            form.BackColor = Color.Black if on else solid     # black is what the glass shows through
        finally:
            done.set()

    # Queued, not Invoke: this comes from a request of the page itself, and the
    # window's thread must never be waited for without a limit.
    form.BeginInvoke(Action(colours))
    return done.wait(2.0) and on
