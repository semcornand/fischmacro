"""Perfect-cast smoke test: a sawtooth power bar; report the fill % at the moment of release."""
import os, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import sim_game as sg
from deepfish.config import Config, IniFile
from deepfish.engine import Engine

GX0, GX1, GY, BOT = 1500, 1530, 250, 900
PERIOD = float(sys.argv[1]) if len(sys.argv) > 1 else 1.2


class CastSim:
    def __init__(self):
        self.t0 = time.perf_counter()
        self.released = []
        self.held = True

    def fill(self):
        return ((time.perf_counter() - self.t0) % PERIOD) / PERIOD

    def screen(self, x, y, w, h):
        img = np.full((h, w, 4), 150, np.uint8)
        ys = np.arange(y, y + h)[:, None]
        xs = np.arange(x, x + w)[None, :]
        col = (xs >= GX0) & (xs <= GX1)
        img[col & (ys > GY + 3) & (ys <= BOT)] = 50
        img[col & (ys >= GY) & (ys <= GY + 3)] = (0x4A, 0xAA, 0x60, 255)
        top = BOT - self.fill() * (BOT - GY - 4)
        img[(xs >= GX0 + 3) & (xs <= GX1 - 3) & (ys >= top) & (ys <= BOT)] = (0xF3, 0xFE, 0xFF, 255)
        return img

    def lbutton(self, down):
        if not down and self.held:
            self.released.append(self.fill() * 100)
        self.held = down


sim = sg.Sim()
sg.install(sim)
cs = CastSim()
sg.capture.grab = cs.screen
sg.winapi.lbutton = cs.lbutton
cfg = Config(__import__("tempfile").mkdtemp())
IniFile(cfg.active_profile_file).write("Cast", "CastMode", "Perfect")
cfg = Config(cfg.base_dir)
eng = Engine(cfg, sg.QuietStatus())
eng.running = True
eng.hwnd = 1
eng.calculations()
res = []
for i in range(8):
    cs.held = True
    ok = eng.pc.release()
    res.append(round(cs.released[-1], 1) if ok else None)
print("period %.1fs  fill%% at release: %s" % (PERIOD, res))
