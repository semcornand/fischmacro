"""Rods ported from DeepFish's own solvers: MiguRod, Remembrance, Verdant Oath, Bellona's Waraxe.
Synthetic frames drawn with the colours the original's detectors look for."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import capture, winapi, extra_rods as xr  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.engine import Engine  # noqa: E402
from deepfish.rods import apply_rod  # noqa: E402


class _S:
    def set(self, *a): pass
    def log(self, t): pass


def _setup(rod):
    d = tempfile.mkdtemp()
    ini = IniFile(Config(d).active_profile_file)
    for k, val in apply_rod(rod, {}).items():
        ini.write("Minigame", k, str(val))
    cfg = Config(d)
    screen = {"img": np.zeros((1080, 1920, 3), np.uint8)}

    def grab(x, y, w, h):
        out = np.zeros((h, w, 4), np.uint8)
        out[..., :3] = screen["img"][y:y + h, x:x + w, ::-1]  # RGB -> BGR
        return out
    capture.grab = grab
    winapi.client_rect = lambda h: (0, 0, 1920, 1080)
    e = Engine(cfg, _S())
    e.hwnd = 1
    e.running = True
    e.calculations()
    v = e.v
    top, left = int(round(v.FishBarTop)), int(round(v.FishBarLeft))
    return e, v, screen, top, left


def _frame(e, screen, img):
    screen["img"] = img
    e.v.capture_strip(e.client_origin())
    e.v.new_frame()


def test_migurod():
    e, v, screen, top, left = _setup("MiguRod")
    assert e.cfg.SpecialRod == "MiguRod"
    img = np.zeros((1080, 1920, 3), np.uint8)
    H, W = v.CaptureH, v.CaptureW
    img[top:top + H, left:left + W] = (210, 60, 60)          # red track
    img[top:top + H, left + 200:left + 360] = (0xE9, 0xB6, 0x81)  # peach bar
    img[top:top + H, left + 300:left + 305] = (0xF9, 0xD9, 0xD4)  # the fish line
    _frame(e, screen, img)
    m = xr.migu_bar(v)
    assert m and abs(m[0] - (left + 200)) <= 2 and abs(m[1] - 160) <= 3, m
    f = xr.migu_fish(v)
    assert abs(f - (left + 302)) <= 2, f
    assert v.bar_present() and v.fish_line_visible() and abs(v.get_fish_pos() - (left + 302)) <= 2


def test_remembrance_keeps_the_dark_fish_out():
    e, v, screen, top, left = _setup("Remembrance")
    assert e.cfg.SpecialRod == "Remembrance"
    img = np.zeros((1080, 1920, 3), np.uint8)
    H, W = v.CaptureH, v.CaptureW
    img[top:top + H, left:left + W] = (40, 30, 60)          # dark track
    bl, bw = left + 250, int(W * 0.2)
    img[top:top + H, bl:bl + bw] = (180, 180, 180)          # light grey bar (Living)
    img[top:top + H, bl + 60:bl + 64] = (255, 255, 255)     # white fish
    img[top:top + H, bl + 90:bl + 93] = (20, 20, 20)        # dark fish, close to it
    _frame(e, screen, img)
    m = xr.rem_bar(v)
    assert m and abs(m[0] - bl) <= 3 and abs(m[1] - bw) <= 4, m
    assert v.bar_present()
    r = xr.rem_scan(v)
    assert r and abs(r[0] - (bl + 62)) <= 2 and abs(r[1] - (bl + 91)) <= 3, r
    assert r[2] < r[0]  # aims left of the white fish, away from the dark one


def test_verdant_oath_green_part():
    e, v, screen, top, left = _setup("Verdant Oath")
    assert e.cfg.SpecialRod == "Verdant Oath" and e.cfg.ControlMode == "Precision"
    img = np.zeros((1080, 1920, 3), np.uint8)
    H, W = v.CaptureH, v.CaptureW
    img[top:top + H, left:left + W] = (60, 60, 70)
    img[top:top + H, left + 180:left + 220] = (0x67, 0x51, 0x2C)    # wood
    img[top:top + H, left + 220:left + 380] = (0x3B, 0x81, 0x13)    # green part
    img[top:top + H, left + 380:left + 420] = (0x67, 0x51, 0x2C)    # wood
    img[top:top + H, left + 300:left + 305] = (0x43, 0x4B, 0x5B)    # fish line
    _frame(e, screen, img)
    m = xr.verdant_bar(v)
    assert m and abs(m[0] - (left + 220)) <= 2 and abs(m[1] - 160) <= 3, m
    assert abs(xr.verdant_fish(v) - (left + 302)) <= 2
    assert v.fish_line_visible()


def test_bellona_two_minigames():
    e, v, screen, top, left = _setup("Bellona's Waraxe")
    assert e.cfg.SpecialRod == "Bellona's Waraxe"
    img = np.zeros((1080, 1920, 3), np.uint8)
    H, W = v.CaptureH, v.CaptureW
    img[top:top + H, left:left + W] = (30, 30, 40)
    img[top:top + H, left + 40:left + 160] = (235, 235, 235)        # left bar
    img[top:top + H, left + 100:left + 108] = (90, 90, 90)          # its fish
    img[top:top + H, left + 500:left + 640] = (235, 235, 235)       # right bar
    img[top:top + H, left + 600:left + 608] = (90, 90, 90)          # its fish
    _frame(e, screen, img)
    st, sides = xr.bellona_scan(v)
    assert st == 2 and sides[0] and sides[1], (st, sides)
    assert abs(sides[0][0] - 40) <= 8 and abs(sides[0][2] - 104) <= 8, sides
    assert abs(sides[1][0] - 500) <= 8 and abs(sides[1][2] - 604) <= 8, sides
    presses = []
    drv = xr.BellonaDriver(lambda sd, d: presses.append((sd, d)), min_click_s=0)
    drv.drive(0, 40, 160, 150, 1920)   # fish right of the left bar's middle: hold left mouse
    drv.drive(1, 500, 640, 510, 1920)  # fish left of the right bar's middle: let go
    assert (0, True) in presses and (1, True) not in presses
