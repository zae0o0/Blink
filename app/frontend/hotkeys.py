"""Reliable global Windows hotkeys, dispatched safely to Tk's UI thread."""

import ctypes
import queue
import threading
import tkinter as tk
from ctypes import wintypes


class GlobalHotkeyManager:
    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_SHIFT = 0x0004
    MOD_NOREPEAT = 0x4000
    WM_HOTKEY = 0x0312
    PM_REMOVE = 0x0001

    def __init__(self, root, bindings):
        """Bindings are (id, virtual_key, label, callback) tuples."""
        self.root = root
        self.bindings = tuple(bindings)
        self._events = queue.Queue()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._registered = []
        self._registered_labels = []
        self._callbacks = {}
        self._registration_errors = {}
        self._conflicts = []
        self._failed = []
        self._closed = False
        self._poll_id = self.root.after(50, self._dispatch_events)
        self._thread = threading.Thread(
            target=self._listen,
            daemon=True,
            name="BioSentry-GlobalHotkeys",
        )
        self._thread.start()
        self._ready.wait(timeout=2.0)

    @property
    def registered_labels(self):
        return list(self._registered_labels)

    @property
    def failed_labels(self):
        return list(self._failed)

    @property
    def conflict_labels(self):
        return list(self._conflicts)

    def _listen(self):
        if not hasattr(ctypes, "windll"):
            self._ready.set()
            return

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PeekMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND,
            wintypes.UINT, wintypes.UINT, wintypes.UINT,
        ]
        user32.PeekMessageW.restype = wintypes.BOOL
        user32.RegisterHotKey.argtypes = [
            wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT,
        ]
        user32.RegisterHotKey.restype = wintypes.BOOL
        user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.UnregisterHotKey.restype = wintypes.BOOL

        for hotkey_id, virtual_key, label, callback in self.bindings:
            ctypes.set_last_error(0)
            if user32.RegisterHotKey(
                None,
                hotkey_id,
                self.MOD_CONTROL | self.MOD_ALT | self.MOD_NOREPEAT,
                virtual_key,
            ):
                self._registered.append(hotkey_id)
                self._registered_labels.append(label)
                self._callbacks[hotkey_id] = callback
            else:
                error = ctypes.get_last_error()
                self._registration_errors[hotkey_id] = error
                if error == 1409:
                    self._conflicts.append(label)

                # An older BioSentry instance or another app may already own
                # Ctrl+Alt+key. Retry with Shift added and report that chord.
                alternate_id = hotkey_id + 0x100
                ctypes.set_last_error(0)
                if user32.RegisterHotKey(
                    None,
                    alternate_id,
                    self.MOD_CONTROL | self.MOD_ALT | self.MOD_SHIFT
                    | self.MOD_NOREPEAT,
                    virtual_key,
                ):
                    self._registered.append(alternate_id)
                    self._registered_labels.append(
                        label.replace("Ctrl+Alt+", "Ctrl+Alt+Shift+")
                    )
                    self._callbacks[alternate_id] = callback
                else:
                    self._failed.append(label)
        self._ready.set()

        try:
            while not self._stop.is_set():
                message = wintypes.MSG()
                while user32.PeekMessageW(
                    ctypes.byref(message),
                    None,
                    self.WM_HOTKEY,
                    self.WM_HOTKEY,
                    self.PM_REMOVE,
                ):
                    if message.wParam in self._callbacks:
                        self._events.put(int(message.wParam))
                self._stop.wait(0.03)
        finally:
            for hotkey_id in self._registered:
                user32.UnregisterHotKey(None, hotkey_id)
            self._registered.clear()

    def _dispatch_events(self):
        if self._closed:
            return
        while True:
            try:
                hotkey_id = self._events.get_nowait()
            except queue.Empty:
                break
            callback = self._callbacks.get(hotkey_id)
            if callback is not None:
                callback()
        self._poll_id = self.root.after(50, self._dispatch_events)

    def close(self):
        self._closed = True
        self._stop.set()
        if self._poll_id is not None:
            try:
                self.root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)
