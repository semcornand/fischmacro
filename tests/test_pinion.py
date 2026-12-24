"""Pinion's Aria and Onirifalx on real frames (1918x1007 client at y=23, from the user's videos)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import capture, notes, winapi  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.engine import Engine  # noqa: E402
from deepfish.rods import apply_rod  # noqa: E402

FIX = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "pinion_onirifalx.npz"))
CLIENT = (0, 23, 1918, 1007)


class _S:
    lines = []

    def set(self, *a):
        pass

    def log(self, t):
        self.lines.append(t)


def _engine(settings, frames, x0, y0):
    d = tempfile.mkdtemp()
    cfg = Config(d)
    ini = IniFile(cfg.active_profile_file)
    for k, v in settings.items():
        ini.write("Minigame", k, str(v))
    cfg = Config(d)
    state = {"i": 0}

    def grab(x, y, w, h):
        canvas = np.zeros((1078, 1918, 3), np.uint8)
        f = frames[state["i"]]
        canvas[y0:y0 + f.shape[0], x0:x0 + f.shape[1]] = f
        out = np.zeros((h, w, 4), np.uint8)
        out[..., :3] = canvas[y:y + h, x:x + w, ::-1]
        return out

    capture.grab = grab
    winapi.client_rect = lambda h: CLIENT
    e = Engine(cfg, _S())
    e.hwnd, e.running = 1, True
    e.calculations()
    return e, state


def test_pinion_bar_and_fish():
    e, st = _engine({"SpecialRod": "Pinions Aria", "ControlMode": "Precision"}, FIX["pin"], int(FIX["pin_x0"]), int(FIX["pin_y0"]))
    v = e.v
    assert e.cfg.ControlMode == "Precision" and v.ExtraTop > 0
    for i, (l, r, fx) in enumerate(FIX["pin_truth"]):
        st["i"] = i
        e.capture_fish_bar()
        bar, fish = v.pinion_bar(), v.pinion_fish()
        assert len(fish) == 1 and abs(fish[0] - fx) <= 4, (i, fish, fx)
        assert bar and abs(bar[0] - l) <= 6, (i, bar, l)
        # the right end may stop short where the fish line sits inside the bar's end
        assert abs(bar[0] + bar[1] - r) <= 35, (i, bar, r)
        assert e._strong_evidence()


def test_onirifalx_preset():
    ch = apply_rod("Onirifalx", {})
    assert ch["SpecialRod"] == "None"
    e, st = _engine(ch, FIX["oni"], 560, 790 + 40)
    v = e.v
    for i, (l, r, fx) in enumerate(FIX["oni_truth"]):
        st["i"] = i
        e.capture_fish_bar()
        assert v.find_bar_by_color()
        m = v.bar_measure()
        assert m and abs(m[0] - l) <= 4 and abs(m[0] + m[1] - r) <= 6, (i, m)
        col, shape = v.fish_candidates()
        assert any(abs(c - fx) <= 6 for c in col), (i, col)
        assert e._strong_evidence()


def test_pinion_note_followed():
    """A note falling at x~937 (frames 231-270, every 3rd = 0.1 s apart) is found, with its landing time."""
    up = np.repeat(np.repeat(FIX["notes"], 2, axis=1), 2, axis=2)
    e, st = _engine({"SpecialRod": "Pinions Aria"}, up, int(FIX["notes_x0"]), int(FIX["notes_y0"]))
    clock = [0.0]
    orig = notes.now
    notes.now = lambda: clock[0]
    try:
        tr = notes.NoteTracker()
        seen = []
        for i in range(len(up)):
            st["i"], clock[0] = i, i * 0.1
            x = tr.update(e.v, e.client_origin())
            if x is not None:
                seen.append((i, x, tr.target[1]))
        assert seen, "note never found"
        assert all(abs(x - 937) <= 20 for _, x, _ in seen), seen
        land = seen[-1][2]
        assert 0.8 <= land <= 1.2, land  # it reaches the bar about video frame 261 = 1.0 s after frame 231
    finally:
        notes.now = orig


def test_aim_point():
    a = notes.aim_point
    assert a(500, None, 200, "Keep fish") == 500
    assert a(500, 600, 200, "Keep fish") == 550  # both fit: aim between them
    assert a(500, 700, 200, "Keep fish") == 500  # too far: stay with the fish
    assert a(500, 700, 200, "Always") == 700
    assert a(500, 600, 200, "Off") == 500


def test_nates_blade_preset():
    """Nates Blade: red bar that grows to the whole track during a fight, yellow fish icon."""
    nb = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "nates_blade.npz"))
    ch = apply_rod("Nates Blade", {})
    assert ch["SpecialRod"] == "None"
    e, st = _engine(ch, nb["frames"], 560, 790 + 40)
    v = e.v
    for i, (l, r, fx) in enumerate(nb["truth"]):
        st["i"] = i
        e.capture_fish_bar()
        assert v.bar_present()
        m = v.bar_measure()
        assert m and abs(m[0] - l) <= 4 and abs(m[0] + m[1] - r) <= 6, (i, m, (l, r))
        col, _ = v.fish_candidates()
        assert any(abs(c - fx) <= 8 for c in col), (i, col, fx)
        assert e._strong_evidence()


def test_halibut_harpoon():
    """Halibut Harpoon on real fullscreen frames (1908x1110): bar, fish line and the "!" mark."""
    hb = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "halibut.npz"))
    global CLIENT
    old = CLIENT
    CLIENT = (0, 0, 1908, 1110)
    try:
        ch = apply_rod("Halibut Harpoon", {})
        e, st = _engine(ch, hb["frames"], int(hb["x0"]), int(hb["y0"]))
        v = e.v
        assert e.cfg.SpecialRod == "Halibut Harpoon" and e.cfg.ControlMode == "Precision"
        for i, cx in enumerate(hb["circle"]):
            st["i"] = i
            e.capture_fish_bar()
            scan = v.halibut_scan()
            assert scan and scan[2] >= 0 and scan[0] <= scan[2] + 400, (i, scan)
            assert e._strong_evidence()
            got = v.halibut_circle()
            if cx < 0:
                assert got < 0, (i, got)
            else:
                assert abs(got - cx) <= 6, (i, got, cx)
    finally:
        CLIENT = old
