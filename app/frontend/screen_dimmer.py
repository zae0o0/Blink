"""Window-scoped Windows dim layer for BioSentry."""

import ctypes
from ctypes import wintypes

import screen_brightness_control as sbc
from app.config import SCREEN_DIM_BRIGHTNESS_PERCENT


class ScreenBrightnessDimmer:
    """Lower hardware display brightness and restore each prior level."""

    DIM_BRIGHTNESS = SCREEN_DIM_BRIGHTNESS_PERCENT

    def __init__(self):
        self._saved_brightness = None
        self._dimmed = False
        self._read_brightness()

    @staticmethod
    def _read_brightness():
        levels = sbc.get_brightness()
        if isinstance(levels, int):
            levels = [levels]
        if not levels or any(level is None for level in levels):
            raise RuntimeError("No controllable display brightness was found.")
        return [max(0, min(100, int(level))) for level in levels]

    def set_dimmed(self, active):
        active = bool(active)
        if active == self._dimmed:
            return

        if active:
            original = self._read_brightness()
            try:
                for index, _level in enumerate(original):
                    sbc.set_brightness(self.DIM_BRIGHTNESS, display=index)
            except Exception:
                # Do not leave only some displays at a changed level.
                self._restore(original)
                raise
            self._saved_brightness = original
            self._dimmed = True
            return

        self.restore()

    @staticmethod
    def _restore(levels):
        errors = []
        for index, level in enumerate(levels):
            try:
                sbc.set_brightness(level, display=index)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise RuntimeError(
                f"Could not restore display brightness: {errors[0]}"
            )

    def restore(self):
        if self._saved_brightness is None:
            self._dimmed = False
            return
        levels = self._saved_brightness
        self._restore(levels)
        self._saved_brightness = None
        self._dimmed = False

    def close(self):
        self.restore()


class WindowDimmer:
    """Dim only the BioSentry client area using a click-through native layer."""

    WS_POPUP = 0x80000000
    SS_BLACKRECT = 0x0004
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000
    LWA_ALPHA = 0x00000002

    SW_HIDE = 0
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    HWND_TOPMOST = wintypes.HWND(-1)

    def __init__(self, root, opacity=0.48):
        if not hasattr(ctypes, "windll"):
            raise OSError("Window dimming requires Windows.")

        self.root = root
        self.opacity = max(0.05, min(float(opacity), 0.70))
        self.requested = False
        self.manual_off = False
        self.overlay = None
        self._closed = False
        self.user32 = ctypes.windll.user32
        self._configure_api()

        try:
            self._create_overlay()
        except Exception:
            self._destroy_overlay()
            raise

    def _configure_api(self):
        self.user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        self.user32.CreateWindowExW.restype = wintypes.HWND
        self.user32.SetLayeredWindowAttributes.argtypes = [
            wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD,
        ]
        self.user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
        self.user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        self.user32.SetWindowPos.restype = wintypes.BOOL
        self.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.ShowWindow.restype = wintypes.BOOL
        self.user32.DestroyWindow.argtypes = [wintypes.HWND]
        self.user32.DestroyWindow.restype = wintypes.BOOL

    def _create_overlay(self):
        extended_style = (
            self.WS_EX_TOPMOST
            | self.WS_EX_TRANSPARENT
            | self.WS_EX_TOOLWINDOW
            | self.WS_EX_LAYERED
            | self.WS_EX_NOACTIVATE
        )
        self.overlay = self.user32.CreateWindowExW(
            extended_style,
            "STATIC",
            "BioSentryWindowDimmer",
            self.WS_POPUP | self.SS_BLACKRECT,
            0, 0, 1, 1,
            None, None, None, None,
        )
        if not self.overlay:
            raise ctypes.WinError()

        if not self.user32.SetLayeredWindowAttributes(
            self.overlay, 0, round(self.opacity * 255), self.LWA_ALPHA
        ):
            raise ctypes.WinError()

    def _sync_geometry(self):
        if not self.overlay or not self.root.winfo_exists():
            return
        if not self.root.winfo_viewable() or self.root.state() == "iconic":
            self.user32.ShowWindow(self.overlay, self.SW_HIDE)
            return

        self.root.update_idletasks()
        x = self.root.winfo_rootx()
        y = self.root.winfo_rooty()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        if width <= 1 or height <= 1:
            return

        if not self.user32.SetWindowPos(
            self.overlay, self.HWND_TOPMOST,
            x, y, width, height,
            self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW,
        ):
            raise ctypes.WinError()

    def set_dimmed(self, active):
        self.requested = bool(active)
        if not self.requested:
            self.manual_off = False
            self.user32.ShowWindow(self.overlay, self.SW_HIDE)
        elif not self.manual_off:
            self._sync_geometry()

    def sync_to_root(self):
        if self.requested and not self.manual_off:
            self._sync_geometry()

    def hide(self):
        if self.overlay:
            self.user32.ShowWindow(self.overlay, self.SW_HIDE)

    def _destroy_overlay(self):
        if self.overlay:
            self.user32.DestroyWindow(self.overlay)
            self.overlay = None

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._destroy_overlay()
