"""Win32 plumbing via ctypes: the Roblox window, mouse/keyboard input, key state.

Input goes out through SendInput with hardware scan codes, which Roblox accepts the same way
it accepted AutoHotkey's Send.
"""
import ctypes
import sys
import time
from ctypes import wintypes

IS_WIN = sys.platform == "win32"

if IS_WIN:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.VkKeyScanW.restype = ctypes.c_short
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetForegroundWindow.restype = wintypes.HWND
else:  # lets the pure-logic modules be imported and tested elsewhere
    user32 = kernel32 = None

ROBLOX_EXE = "robloxplayerbeta.exe"
MAGIC = 0xDEEF15  # dwExtraInfo tag on our own input, so the hotkey hook can skip it


def set_dpi_aware():
    """Physical pixels everywhere, like AHK on a DPI-aware system."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


# ---------------------------------------------------------------------------------- windows --

def _exe_of(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(h)
    return ""


def _title(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def find_roblox():
    """ResolveRoblox: first window of RobloxPlayerBeta.exe, else a window titled exactly 'Roblox'."""
    if not IS_WIN:
        return 0
    by_exe, by_title = [], []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        if _exe_of(hwnd) == ROBLOX_EXE:
            by_exe.append(hwnd)
        elif _title(hwnd) == "Roblox":
            by_title.append(hwnd)
        return True

    user32.EnumWindows(proc(cb), 0)
    if by_exe:
        return by_exe[0]
    return by_title[0] if by_title else 0


def self_elevated():
    """Is this program running as administrator?"""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def window_elevated(hwnd):
    """Is the window's process running as administrator? None if it can't be told."""
    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)
        if not h:
            return None
        try:
            tok = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):
                return None
            elev, ln = wintypes.DWORD(), wintypes.DWORD()
            ok = advapi32.GetTokenInformation(tok, 20, ctypes.byref(elev), 4, ctypes.byref(ln))
            kernel32.CloseHandle(tok)
            return bool(elev.value) if ok else None
        finally:
            kernel32.CloseHandle(h)
    except Exception:
        return None


def window_dpi(hwnd):
    try:
        return int(user32.GetDpiForWindow(hwnd)) or 96
    except Exception:
        return 96


def window_exists(hwnd):
    return bool(IS_WIN and hwnd and user32.IsWindow(hwnd))


def is_active(hwnd):
    return bool(IS_WIN and hwnd and user32.GetForegroundWindow() == hwnd)


def client_rect(hwnd):
    """RobloxClientRect(): (screen x, screen y, width, height) of the client area."""
    rc = wintypes.RECT()
    pt = wintypes.POINT(0, 0)
    if hwnd and user32.GetClientRect(hwnd, ctypes.byref(rc)) and user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return pt.x, pt.y, rc.right, rc.bottom
    if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top
    return 0, 0, 0, 0


def activate(hwnd, timeout=2.0):
    """WinActivate + WinWaitActive."""
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    if not user32.SetForegroundWindow(hwnd):
        # Windows refuses focus changes from background processes; a synthetic Alt tap lifts that.
        user32.keybd_event(0x12, 0, 0, MAGIC)
        user32.keybd_event(0x12, 0, 2, MAGIC)
        user32.SetForegroundWindow(hwnd)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if is_active(hwnd):
            return True
        time.sleep(0.02)
    return is_active(hwnd)


def maximize(hwnd):
    if hwnd:
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE


# ------------------------------------------------------------------------------------ input --

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


M_MOVE, M_LDOWN, M_LUP, M_RDOWN, M_RUP, M_WHEEL, M_ABS, M_VDESK = 0x1, 0x2, 0x4, 0x8, 0x10, 0x800, 0x8000, 0x4000
K_EXT, K_UP, K_SCAN = 0x1, 0x2, 0x8

VK = {
    "shift": 0x10, "lshift": 0xA0, "rshift": 0xA1, "ctrl": 0x11, "control": 0x11, "lctrl": 0xA2,
    "alt": 0x12, "lalt": 0xA4, "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09,
    "esc": 0x1B, "escape": 0x1B, "backspace": 0x08, "left": 0x25, "up": 0x26, "right": 0x27,
    "down": 0x28, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22, "insert": 0x2D,
    "delete": 0x2E, "del": 0x2E,
    "xbutton1": 0x05, "xbutton2": 0x06, "mouse4": 0x05, "mouse5": 0x06,  # side mouse buttons (key state only)
}
VK.update({"f%d" % i: 0x6F + i for i in range(1, 25)})
_EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x2E}


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0, data=0):
    i = INPUT(type=0)
    i.u.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, MAGIC)
    return i


def vk_of(name):
    n = str(name).strip().lower()
    if n in VK:
        return VK[n]
    if len(name) == 1:
        r = user32.VkKeyScanW(ord(name))
        if r != -1:
            return r & 0xFF
    raise ValueError("Unknown key name: %r" % name)


def key_event(name, up=False):
    vk = vk_of(name)
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = K_SCAN | (K_UP if up else 0) | (K_EXT if vk in _EXTENDED else 0)
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, MAGIC)
    _send(i)


def key_down(name):
    key_event(name, False)


def key_up(name):
    key_event(name, True)


def key_tap(name):
    key_event(name, False)
    key_event(name, True)


def lbutton(down):
    _send(_mouse(M_LDOWN if down else M_LUP))


def rbutton(down):
    _send(_mouse(M_RDOWN if down else M_RUP))


def wheel(clicks):
    """+1 = WheelUp, -1 = WheelDown."""
    _send(_mouse(M_WHEEL, data=120 * clicks))


def mouse_move_rel(dx, dy):
    """mouse_event(MOUSEEVENTF_MOVE, dx, dy) - raw relative motion (camera turns)."""
    _send(_mouse(M_MOVE, int(dx), int(dy)))


def mouse_move_screen(x, y):
    """Absolute move to a screen pixel, delivered as a real input event."""
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = max(1, user32.GetSystemMetrics(78) - 1), max(1, user32.GetSystemMetrics(79) - 1)
    ax = int(round((x - vx) * 65535 / vw))
    ay = int(round((y - vy) * 65535 / vh))
    _send(_mouse(M_MOVE | M_ABS | M_VDESK, ax, ay))


def cursor_pos():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def lbutton_is_down():
    """GetKeyState("LButton")."""
    return bool(user32.GetAsyncKeyState(0x01) & 0x8000)


def rbutton_is_down():
    return bool(user32.GetAsyncKeyState(0x02) & 0x8000)
