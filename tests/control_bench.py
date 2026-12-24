"""Deterministic steering benchmark: the engine's real precision_control code, run in simulated
time against measured Tryhard physics and the fish path recorded from a real fight.

    python tests/control_bench.py            # compares the steering modes

Simulated: game renders at 60 fps (positions update then, +-0.5 px noise), the bot's loop runs at
`loop_hz`, input reaches the game `lag` seconds later. Physics in a 1041 px window: held +780,
released -616 px/s^2, speed cap 560 px/s, track 148..920 px, bar 100 px wide.
Score = share of time the fish is inside the bar.
"""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import deepfish.engine as E  # noqa: E402
from deepfish import winapi  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.tracking import Track  # noqa: E402

PATH = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "tryhard_fish_path.npy"))[0]
PATH = PATH[~np.isnan(PATH)]
W, TRACK_L, TRACK_R, BAR_W = 1041, 148.0, 920.0, 100.0


def physics(name):
    if name == "tryhard":
        return dict(ah=780.0, ar=616.0, vmax=560.0)
    if name == "fast":     # a snappier bar, to check the steering adapts
        return dict(ah=1500.0, ar=1300.0, vmax=900.0)
    if name == "heavy":    # a sluggish bar
        return dict(ah=400.0, ar=350.0, vmax=350.0)
    raise ValueError(name)


def fish_path(kind, seconds, seed):
    rng = np.random.default_rng(seed)
    n = int(seconds * 30) + 2
    if kind == "recorded":
        p = np.concatenate([PATH, PATH[::-1]])
        off = int(rng.integers(0, len(p)))
        return np.array([p[(off + i) % len(p)] for i in range(n)])
    # "calm": a slow wandering fish like ordinary rods
    x = np.cumsum(rng.normal(0, 6, n)) + 534
    x = 534 + 250 * np.sin(np.arange(n) / 30 * 0.7 + seed) + 0.3 * (x - 534)
    return np.clip(x, TRACK_L + 20, TRACK_R - 20)


def make_engine(smart, extra=()):
    d = tempfile.mkdtemp()
    cfg = Config(d)
    prof = IniFile(cfg.active_profile_file)
    for sec, k, v in (("Minigame", "SpecialRod", "Tryhard Rod"),) + tuple(extra):
        prof.write(sec, k, v)
    cfg = Config(d)
    eng = E.Engine(cfg, type("S", (), {"set": lambda *a: None, "log": lambda *a: None})())
    return eng


def run(smart, phys="tryhard", fish="recorded", seconds=40, seed=0, loop_hz=150, lag=0.035, extra=()):
    clock = {"t": 0.0}
    E.now = lambda: clock["t"]
    held_cmd = {"v": False}
    queue = []

    def lb(dn):
        queue.append((clock["t"] + lag, bool(dn)))
        held_cmd["v"] = bool(dn)
    winapi.lbutton = lb
    winapi.lbutton_is_down = lambda: held_cmd["v"]
    eng = make_engine(smart, extra)
    eng.WindowWidth, eng.WindowHeight = W, 675
    eng.TrackLeft, eng.TrackRight = TRACK_L, TRACK_R
    eng.ResolutionScaling = 2560 / W
    eng.enh = True
    eng.fish_trk = Track(alpha=0.9, beta=0.35, gate=70, coast=0.25)
    eng.bar_trk = Track(alpha=0.7, beta=0.2, gate=60, coast=0.25)
    eng.CtrAcc = eng.CtrBias = eng.NoteAcc = 0.0
    eng.PrevSampleT = 0.0
    eng.BarVel = eng.FishVel = 0.0
    eng.PrecisionDown = False
    eng.PrecisionUpAt = eng.PrecisionDownAt = eng.PrecisionResendAt = 0.0
    eng.DbInv, eng.DbSeenQ, eng.DbX0, eng.DbMoveQ = False, 0.0, -1, 0.0
    v = eng.v
    v.TryTrackL, v.TryTrackR = TRACK_L, TRACK_R
    v.RunWidth = BAR_W
    p = physics(phys)
    fp = fish_path(fish, seconds, seed)
    rng = np.random.default_rng(seed + 100)
    bx, bv, game_held = 400.0, 0.0, False
    dt = 1.0 / loop_hz
    next_render, seen = 0.0, None
    inside = total = 0
    t = 0.0
    while t < seconds:
        # physics in small steps
        sub = 4
        for _ in range(sub):
            while queue and queue[0][0] <= t:
                game_held = queue.pop(0)[1]
            bv += (p["ah"] if game_held else -p["ar"]) * dt / sub
            bv = max(-p["vmax"], min(p["vmax"], bv))
            bx += bv * dt / sub
            if bx - BAR_W / 2 < TRACK_L or bx + BAR_W / 2 > TRACK_R:
                bx = min(max(bx, TRACK_L + BAR_W / 2), TRACK_R - BAR_W / 2)
                bv = 0.0
            t += dt / sub
        k = t * 30
        fx = fp[int(k)] + (fp[int(k) + 1] - fp[int(k)]) * (k - int(k))
        inside += abs(fx - bx) <= BAR_W / 2
        total += 1
        if t >= next_render:  # the game draws a frame
            next_render += 1 / 60
            seen = (bx + rng.normal(0, 0.5), fx + rng.normal(0, 0.5))
            clock["t"] = t
            eng.bar_trk.update(t, [seen[0]])
            eng.fish_trk.update(t, [seen[1]])
        clock["t"] = t
        v.RunLeft = eng.bar_trk.pos(t) - BAR_W / 2
        eng.precision_control(True, eng.fish_trk.pos(t))
    return inside / total


def compare(configs, seeds=range(6), **kw):
    out = {}
    for name, smart, extra in configs:
        scores = [run(smart, seed=s, extra=extra, **kw) for s in seeds]
        out[name] = (float(np.mean(scores)), float(np.min(scores)))
    return out


if __name__ == "__main__":
    for phys, fish in (("tryhard", "recorded"), ("tryhard", "calm"), ("fast", "recorded"), ("heavy", "calm")):
        res = compare([("steering", False, ())], phys=phys, fish=fish)
        print("%-8s bar, %-8s fish: " % (phys, fish) + "   ".join("%s %.0f%% (worst %.0f%%)" % (k, 100 * a, 100 * b) for k, (a, b) in res.items()))
