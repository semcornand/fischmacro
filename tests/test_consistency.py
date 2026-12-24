"""Things that move: the Roblox window being resized, and the minigame bar sitting higher or
lower than the usual spot (the bar finder)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(__file__))

import sim_game as sg  # noqa: E402
import sim_hard as sh  # noqa: E402
from deepfish import winapi  # noqa: E402
from deepfish.config import Config  # noqa: E402
from deepfish.engine import Engine  # noqa: E402


def _engine(ydrift=0, phase="fight", noise_level=0):
    cfg = Config(tempfile.mkdtemp())
    sim = sh.HardSim(noise_level, seed=3)
    sim.style = ""
    sim.ydrift = ydrift
    sim.phase, sim.progress, sim.bx, sim.fx = phase, 50.0, 800.0, 870.0
    sg.install(sim)
    size = {"w": sg.W, "h": sg.H}
    winapi.client_rect = lambda h: (0, 0, size["w"], size["h"])
    e = Engine(cfg, sg.QuietStatus())
    e.running = True
    e.calculations()
    return e, sim, size


def _scan(e, times=2):
    changed = False
    for _ in range(times):
        e._find["next"] = 0.0
        changed = e._bar_finder(-100.0) or changed
    return changed


def test_resize_remeasures():
    e, sim, size = _engine()
    w0 = e.v.CaptureW
    assert not e.geometry_check()  # nothing changed
    size["w"], size["h"] = 1280, 720
    assert e.geometry_check()
    assert e.WindowWidth == 1280 and e.WindowHeight == 720
    assert e.v.CaptureW != w0 and abs(e.v.CaptureW - 1280 / 1.4317 + 1280 / 3.3160) <= 1
    assert any("changed" in l for l in e.status.lines)
    size["w"], size["h"] = 0, 0  # minimised: keep the last good sizes
    assert not e.geometry_check() and e.WindowWidth == 1280


def test_finder_moves_strip_to_shifted_bar():
    for drift in (60, -40):
        e, sim, _ = _engine(ydrift=drift)
        assert _scan(e)
        found = e.v.FishBarTop - sg.H / 1.1871
        assert abs(found - drift) <= 2, (drift, found)
        e.capture_fish_bar()
        assert e._strong_evidence()


def test_finder_keeps_usual_spot():
    e, sim, _ = _engine(ydrift=0)
    top = e.v.FishBarTop
    assert not _scan(e, 3)
    assert e.v.FishBarTop == top and e.cfg.BarOffsetPct == 0


def test_finder_ignores_empty_screen():
    e, sim, _ = _engine(phase="idle", noise_level=3)
    assert not _scan(e, 4)
    assert e.cfg.BarOffsetPct == 0


def test_finder_off_switch():
    e, sim, _ = _engine(ydrift=60)
    e.cfg.AutoFindBar = False
    assert not _scan(e)
    assert np.isclose(e.v.FishBarTop, sg.H / 1.1871)


def test_shake_compensation_follows_the_minigame():
    """The whole minigame jumping up/down (rod effects): the strip follows it."""
    e, sim, _ = _engine(ydrift=0)
    e.cfg.ShakeFollow = True
    e.calculations()
    v = e.v
    assert v.ShakeExtra > 0
    e.capture_fish_bar()
    v.shake_set_reference()
    for jump in (12, -14, 0, 20, -8):
        sim.ydrift = jump
        sim.render_t = 0
        e.capture_fish_bar()
        assert abs(v.ShakeDy - jump) <= 2, (jump, v.ShakeDy)
        m = v.bar_measure()
        assert m and abs(m[0] - sim.bx) <= 6, (jump, m, sim.bx)
    v.shake_clear()
    e.capture_fish_bar()
    assert v.ShakeDy == 0
