"""Global hotkeys through a low-level keyboard hook (like AHK's `$key::` hotkeys).

Keystrokes the macro sends itself carry winapi.MAGIC and are ignored, so the AutoBlurCamera
"m" press can't trigger an Exit hotkey on "m". Hotkey presses are swallowed (as in AHK)
unless suppress=False. Held-key auto-repeat doesn't re-fire them.
"""
import ctypes
import threading
from ctypes import wintypes

from . import winapi

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_MODS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # Shift, Ctrl, Alt, LWin, RWin


class Hotkeys:
    def __init__(self, suppress=True):
        self.suppress = suppress
        self.map = {}
        self.down = set()
        self._proc = HOOKPROC(self._hook)  # keep a reference so it isn't garbage-collected
        u = winapi.user32
        u.SetWindowsHookExW.restype = wintypes.HHOOK
        u.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
        u.CallNextHookEx.restype = LRESULT
        u.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

    def add(self, key_name, callback):
        self.map[winapi.vk_of(key_name)] = callback

    def _hook(self, n, wparam, lparam):
        if n == 0:
            k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            cb = self.map.get(k.vkCode)
            if cb is not None and k.dwExtraInfo != winapi.MAGIC:
                if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    mods = any(winapi.user32.GetAsyncKeyState(m) & 0x8000 for m in _MODS)
                    if not mods or k.vkCode in self.down:
                        if k.vkCode not in self.down:
                            self.down.add(k.vkCode)
                            threading.Thread(target=cb, daemon=True).start()
                        if self.suppress:
                            return 1
                elif wparam in (WM_KEYUP, WM_SYSKEYUP) and k.vkCode in self.down:
                    self.down.discard(k.vkCode)
                    if self.suppress:
                        return 1
        return winapi.user32.CallNextHookEx(None, n, wparam, lparam)

    def run_forever(self):
        """Install the hook and pump messages on this thread (call from the main thread)."""
        u = winapi.user32
        hook = u.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, None, 0)
        if not hook:
            raise OSError("Could not install the keyboard hook (error %d)" % ctypes.get_last_error())
        msg = wintypes.MSG()
        try:
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))
        finally:
            u.UnhookWindowsHookEx(hook)
