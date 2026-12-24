"""Frame-by-frame check of Tryhard detection on plain vs colourful backgrounds."""
import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import sim_game as sg, sim_hard as sh
from deepfish.config import Config, IniFile
from deepfish.engine import Engine, tryhard_detect


def make(style, bg):
    d = tempfile.mkdtemp(); cfg = Config(d)
    if style:
        IniFile(cfg.active_profile_file).write("Minigame", "SpecialRod", "Tryhard Rod")
    cfg = Config(d)
    sim = sh.HardSim(1, seed=5); sim.style = style; sim.bg = bg
    if style == "tryhard_real":
        sim.REAL_SCALE = sg.W / 1041
    sg.install(sim)
    sim.step = lambda: None  # frozen: each frame shows exactly what the test placed
    e = Engine(cfg, sg.QuietStatus()); e.running = True; e.calculations()
    return e, sim


def detect(e):
    v = e.v
    if e.cfg.SpecialRod == "Tryhard Rod":
        bar, stripes = tryhard_detect(v)
        if stripes:
            ref = bar[0] + bar[1] / 2 if bar else stripes[0]
            fish = min(stripes, key=lambda c: abs(c - ref))
        else:
            fish = -1
    else:
        bar = (v.RunLeft, v.RunWidth) if v.bar_present() else v.bar_measure()
        col, st = v.fish_candidates()
        fish = min(col or st, key=lambda c: abs(c - (bar[0] + bar[1] / 2 if bar else 0))) if (col or st) else v.get_fish_pos()
    return bar, fish


def run(style, bg, n=150, seed=0):
    e, sim = make(style, bg)
    rng = np.random.default_rng(seed)
    lo, hi = (160 * sim.REAL_SCALE, 900 * sim.REAL_SCALE) if style else (sg.BAR_L + 5, sg.BAR_R - 5)
    bar_ok = fish_ok = 0
    fails = []
    for i in range(n):
        sim.phase = "fight"
        sim.bw = 100 * (sim.REAL_SCALE if style else 1) if style else sim.bw
        sim.bx = rng.uniform(lo, hi - sim.bw)
        sim.fx = sim.bx + sim.bw / 2 + rng.uniform(-0.4, 0.4) * sim.bw if rng.random() < 0.6 else rng.uniform(lo, hi)
        sim._render(i * 0.37)
        sim.render_t = 1e18  # keep this rendered frame
        e.capture_fish_bar()
        bar, fish = detect(e)
        b = bar is not None and abs(bar[0] - sim.bx) < 12 and abs(bar[1] - sim.bw) < 20
        f = fish is not None and abs(fish - sim.fx) < 10
        bar_ok += b; fish_ok += f
        if not (b and f) and len(fails) < 6:
            fails.append((i, round(sim.bx), round(sim.fx), bar and (round(bar[0]), round(bar[1])), fish and round(fish)))
    print("%-14s bg=%-7s bar ok %3d%%  fish ok %3d%%  fails(i,bx,fx,bar,fish): %s"
          % (style or "normal", bg or "plain", 100 * bar_ok // n, 100 * fish_ok // n, fails))


if __name__ == "__main__":
    for style in ("", "tryhard_real"):
        for bg in ("", "colour"):
            run(style, bg)
