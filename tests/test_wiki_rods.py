"""Darkheart and Duskwire, on frames rebuilt from the official wiki's minigame images
(Darkheart_UI.png, Duskwire_UI.png: colours measured from the images, scaled to 1920x1080)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import capture, winapi  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.engine import Engine  # noqa: E402
from deepfish.rods import apply_rod  # noqa: E402

W, H = 1920, 1080
L, R = int(W / 3.316), int(W / 1.4317)
TOP, BOT = int(H / 1.1871), int(H / 1.1512)


class _S:
    def set(self, *a):
        pass

    def log(self, t):
        pass


def _engine(rod, cur):
    def grab(x, y, w, h):
        out = np.zeros((h, w, 4), np.uint8)
        out[..., :3] = cur["img"][y:y + h, x:x + w]
        return out
    capture.grab = grab
    winapi.client_rect = lambda h: (0, 0, W, H)
    d = tempfile.mkdtemp()
    cfg = Config(d)
    ini = IniFile(cfg.active_profile_file)
    for k, v in apply_rod(rod, {}).items():
        ini.write("Minigame", k, str(v))
    e = Engine(Config(d), _S())
    e.hwnd, e.running = 1, True
    e.calculations()
    return e


def _darkheart(bar_l, fish_x, s=1.22):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (0x0b, 0x06, 0x04)
    t0, t1 = TOP - 10, BOT + 12

    def put(x0, x1, rgb):
        img[t0:t1, max(L, int(round(x0))):min(R, int(round(x1)))] = rgb[::-1]
    put(L, R, (0x2f, 0x2f, 0x30))  # grey track
    put(bar_l, bar_l + 124 * s, (0x16, 0x16, 0x16))  # darker bar
    put(bar_l + 13 * s, bar_l + 14 * s, (0x78, 0x79, 0x7b))  # its white arrows
    put(bar_l + 97 * s, bar_l + 100 * s, (0x4b, 0x4c, 0x4d))
    fw = 7 * s
    xa, xb = int(round(fish_x - fw / 2)), int(round(fish_x + fw / 2))
    img[t0 - int(16 * s):t1 + int(9 * s), xa:xb] = 0x11  # dark capsule, light outline
    img[t0 - int(16 * s):t1 + int(9 * s), xa - 1:xa + 1] = 0x51
    img[t0 - int(16 * s):t1 + int(9 * s), xb - 1:xb + 1] = 0x6a
    return img


def test_darkheart_arrow_is_not_the_fish():
    """The bar's arrows have edge pairs closer than the fish outline's; Lines mode took them for
    the fish and chased its own bar left and right. The fish is now taken from above/below the bar."""
    cur = {}
    e = _engine("Darkheart", cur)
    v = e.v
    assert e.cfg.SpecialRod == "Darkheart" and e.cfg.ControlMode == "Lines"
    for bar_l, fx in ((800, 870), (700, 1100), (1000, 650), (600, 610)):
        cur["img"] = _darkheart(bar_l, fx)
        e.capture_fish_bar()
        assert v.line_scan()
        assert abs(v.LineFishX - fx) <= 4, (bar_l, fx, v.LineFishX)
        assert abs(v.LineBarL - bar_l) <= 4 and abs(v.LineBarW - 151) <= 6, (v.LineBarL, v.LineBarW)


def _duskwire(bar_l, fish_x):
    tw = R - L
    bw, fw = tw * 77 / 775, max(4, tw * 8 / 775)
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (0x15, 0x0e, 0x0b)
    t0, t1 = TOP - 6, BOT + 6
    img[t0:t1, L:R] = (0x05, 0x03, 0x02)
    xs = np.arange(int(bar_l), int(bar_l + bw))
    for i, x in enumerate(xs):
        val = 90 if i < 2 else int(54 * (1 - i / len(xs)))
        img[t0:t1, x] = val
    img[t0 - 14:t1 + 10, int(fish_x - fw / 2):int(fish_x + fw / 2)] = 255
    return img, bw


def test_duskwire():
    cur = {}
    e = _engine("Duskwire", cur)
    v = e.v
    assert e.cfg.SpecialRod == "Duskwire" and e.cfg.ControlMode == "Precision"
    for bar_l, fx in ((800, 830), (700, 1100), (1000, 650), (600, 603)):
        cur["img"], bw = _duskwire(bar_l, fx)
        e.capture_fish_bar()
        b, f = v.duskwire_bar(), v.duskwire_fish()
        assert b and abs(b[0] - bar_l) <= 5 and abs(b[1] - bw) <= 3, (bar_l, b)
        assert len(f) == 1 and abs(f[0] - fx) <= 3
        assert e._strong_evidence()
    cur["img"] = np.zeros((H, W, 3), np.uint8) + 40
    e.capture_fish_bar()
    assert v.duskwire_bar() is None and not e._strong_evidence()


def _requiem(bar_l, fish_x):
    tw = R - L
    s = tw / 805.0
    bw = 328 * s
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (0x0b, 0x0a, 0x0a)
    t0, t1 = TOP - 4, BOT + 4
    img[t0:t1, L:R] = (0x06, 0x05, 0x05)

    def put(x0, x1, rgb, y0=t0, y1=t1):
        img[y0:y1, max(L, int(round(x0))):min(R, int(round(x1)))] = rgb[::-1]
    put(bar_l, bar_l + bw, (0x36, 0xa1, 0x81))  # teal bar
    put(bar_l + 36 * s, bar_l + 40 * s, (0x05, 0x07, 0x06))  # black arrows
    put(bar_l + 290 * s, bar_l + 295 * s, (0x08, 0x12, 0x0f))
    put(fish_x - 4 * s, fish_x + 4 * s, (0x1c, 0x54, 0x44), t0 - int(10 * s), t1 + int(15 * s))
    return img


def test_requiem_arrow_is_not_the_fish():
    """Requiem's black arrows are narrower dips than the fish line; Lines mode took them for the fish."""
    cur = {}
    e = _engine("Requiem", cur)
    v = e.v
    for bar_l, fx in ((800, 960), (700, 1150), (1000, 650), (600, 640)):
        cur["img"] = _requiem(bar_l, fx)
        e.capture_fish_bar()
        assert v.line_scan()
        assert abs(v.LineFishX - fx) <= 4, (bar_l, fx, v.LineFishX)
        assert abs(v.LineBarL - bar_l) <= 4


def test_milk_rod_spoon_and_fish_from_real_frames():
    """Milk Rod (real 1918 px recording): white spoon bar on a purple track with white text."""
    import os, sys, tempfile
    import numpy as np
    from deepfish import capture, winapi
    from deepfish.config import Config, IniFile
    from deepfish.engine import Engine
    fr = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "milk_rod.npz"))["frames"]
    cur = {"i": 0}

    def grab(x, y, w, h):
        out = np.zeros((h, w, 4), np.uint8)
        f = fr[cur["i"]]
        r0, r1 = max(y, 790), min(y + h, 990)
        out[r0 - y:r1 - y, :, :3] = f[r0 - 790:r1 - 790, x:x + w, ::-1]
        return out
    d = tempfile.mkdtemp()
    ini = IniFile(Config(d).active_profile_file)
    ini.write("Minigame", "SpecialRod", "Milk Rod")
    ini.write("Minigame", "ControlMode", "Precision")
    cfg = Config(d)
    old = capture.grab, winapi.client_rect
    capture.grab = grab
    winapi.client_rect = lambda h: (0, 23, 1918, 1007)
    try:
        class S:
            def set(self, *a): pass
            def log(self, t): pass
        e = Engine(cfg, S()); e.hwnd = 1; e.running = True; e.calculations()
        v = e.v
        # (bar left, fish) read off the video by hand: spoon left end, fish line
        for i, (bl, fx) in enumerate(((721, 960), (848, 1154), (612, 872))):
            cur["i"] = i
            v.capture_strip(e.client_origin())
            m = v.milk_scan()
            assert m is not None, i
            assert abs(m[0] - bl) <= 8 and abs(m[1] - 462) <= 10 and abs(m[2] - fx) <= 5, (i, m)
            assert v.bar_present() and v.fish_line_visible()
        cur["i"] = 3  # no minigame on screen
        v.capture_strip(e.client_origin())
        assert v.milk_scan() is None
    finally:
        capture.grab, winapi.client_rect = old


def test_castbound_from_real_frames():
    """Castbound (real 1262 px recording): rainbow bar on a purple track, violet sword = fish.
    Includes a dark block covering part of the bar and the sword on fire."""
    import os, tempfile
    import numpy as np
    from deepfish import capture, winapi
    from deepfish.config import Config, IniFile
    from deepfish.engine import Engine
    fr = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "castbound.npz"))["frames"]
    cur = {"i": 0}

    def grab(x, y, w, h):
        out = np.zeros((h, w, 4), np.uint8)
        f = fr[cur["i"]]
        r0, r1 = max(y, 480), min(y + h, 680)
        out[r0 - y:r1 - y, :, :3] = f[r0 - 480:r1 - 480, x:x + w, ::-1]
        return out
    d = tempfile.mkdtemp()
    ini = IniFile(Config(d).active_profile_file)
    ini.write("Minigame", "SpecialRod", "Castbound")
    ini.write("Minigame", "ControlMode", "Precision")
    cfg = Config(d)
    old = capture.grab, winapi.client_rect
    capture.grab = grab
    winapi.client_rect = lambda h: (0, 0, 1262, 710)
    try:
        class S:
            def set(self, *a): pass
            def log(self, t): pass
        e = Engine(cfg, S()); e.hwnd = 1; e.running = True; e.calculations()
        v = e.v
        # (bar left, bar right, sword x) read off the frames by hand
        for i, (bl, br, fx) in enumerate(((464, 798, 631), (587, 848, 742), (648, 880, 810))):
            cur["i"] = i
            v.capture_strip(e.client_origin())
            m = v.castbound_scan()
            assert m is not None, i
            assert abs(m[0] - bl) <= 6 and abs(m[0] + m[1] - br) <= 8 and abs(m[2] - fx) <= 6, (i, m)
            assert v.bar_present() and v.fish_line_visible()
        cur["i"] = 3
        v.capture_strip(e.client_origin())
        assert v.castbound_scan() is None
    finally:
        capture.grab, winapi.client_rect = old
