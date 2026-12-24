"""Small helpers that reproduce AutoHotkey v1 semantics the original relies on."""
import math
import time


def ahk_round(x):
    """AHK v1 Round(): halves round away from zero (Python's round() does banker's rounding)."""
    if x >= 0:
        return int(math.floor(x + 0.5))
    return -int(math.floor(-x + 0.5))


def median_of(values):
    """MedianOf(): average of the two middle values for even counts, 0 for empty."""
    vals = sorted(values)
    n = len(vals)
    if not n:
        return 0
    if n % 2 == 0:
        return (vals[n // 2 - 1] + vals[n // 2]) / 2
    return vals[n // 2]


def clamp_pct(v, lo, hi):
    """ClampPct()."""
    if v is None or v == "" or v < lo:
        return lo
    if v > hi:
        return hi
    return v


def now():
    """QueryPerformanceCounter / QpcFreq, in seconds."""
    return time.perf_counter()


def tick_ms():
    """A_TickCount equivalent (milliseconds, monotonic)."""
    return int(time.monotonic() * 1000)


def precise_sleep(ms):
    """PreciseSleep(): spin with yields until the deadline."""
    if ms <= 0:
        return
    end = time.perf_counter() + ms / 1000.0
    while time.perf_counter() < end:
        time.sleep(0)


def is_number(s):
    """AHK `if var is number` (ints, floats, hex)."""
    if isinstance(s, (int, float)):
        return True
    t = str(s).strip()
    if not t:
        return False
    try:
        int(t, 0)
        return True
    except ValueError:
        pass
    try:
        float(t)
        return True
    except ValueError:
        return False


def to_number(s):
    if isinstance(s, (int, float)):
        return s
    t = str(s).strip()
    try:
        return int(t, 0)
    except ValueError:
        return float(t)
