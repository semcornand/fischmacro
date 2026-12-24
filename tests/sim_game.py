"""End-to-end smoke test: run the real Engine against a simulated fishing minigame.

    python tests/sim_game.py Precision 30
Swaps the Win32 input and screen capture for a fake 1920x1080 screen whose bar moves right
while the mouse is held, like the game. Reports catches and how often the fish was in the bar.
"""
import math
import os
import sys
import tempfile
import threading
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import capture, winapi  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.engine import Engine  # noqa: E402

W, H = 1920, 1080
BAR_L, BAR_R = W / 3.3160, W / 1.4317
BAR_T, BAR_B = int(round(H / 1.1871)), int(round(H / 1.1512))


class Sim:
    def __init__(self):
        self.lock = threading.Lock()
        self.held = False
        self.phase = "idle"
        self.enters = 0
        self.t_last = time.perf_counter()
        self.t0 = self.t_last
        self.bx, self.bv, self.bw = 800.0, 0.0, 220
        self.progress = 30.0
        self.inside = self.frames = 0
        self.catches = 0
        self.done_at = 0.0
        self.cast_down = False

    def step(self):
        t = time.perf_counter()
        dt, self.t_last = t - self.t_last, t
        if self.phase == "fight":
            self.bv += (1400 if self.held else -1400) * dt
            self.bv = max(-650.0, min(650.0, self.bv))
            self.bx += self.bv * dt
            lo, hi = BAR_L, BAR_R - self.bw
            if self.bx < lo or self.bx > hi:
                self.bx, self.bv = min(max(self.bx, lo), hi), 0.0
            tt = t - self.t0
            self.fx = (BAR_L + BAR_R) / 2 + 230 * math.sin(tt * 0.9) + 90 * math.sin(tt * 2.3)
            inside = self.bx <= self.fx <= self.bx + self.bw
            self.frames += 1
            self.inside += inside
            self.progress += (28 if inside else -12) * dt
            if self.progress >= 100:
                self.phase, self.done_at, self.catches = "done", t, self.catches + 1
            elif self.progress <= 0:
                self.phase, self.done_at = "done", t
        elif self.phase == "done" and t - self.done_at > 0.15:
            self.phase = "idle"

    def screen(self, x, y, w, h):
        with self.lock:
            self.step()
            img = np.full((h, w, 4), 90, np.uint8)
            if self.phase == "fight":
                ys = np.arange(y, y + h)[:, None]
                xs = np.arange(x, x + w)[None, :]
                frame = (xs >= BAR_L - 4) & (xs <= BAR_R + 4)
                img[((ys >= BAR_T - 18) & (ys < BAR_T - 10) & frame)] = 170   # frame top border
                img[((ys >= BAR_T - 10) & (ys <= BAR_B + 12) & frame)] = 35    # dark panel
                img[((ys > BAR_B + 12) & (ys < BAR_B + 22) & frame)] = 170     # frame bottom border
                in_bar_rows = (ys >= BAR_T) & (ys <= BAR_B)
                img[in_bar_rows & (xs >= self.bx) & (xs < self.bx + self.bw)] = (0xF1, 0xF1, 0xF1, 255)
                fish = in_bar_rows & (xs >= self.fx - 2) & (xs < self.fx + 2)
                img[fish] = (0x5B, 0x4B, 0x43, 255)
            return img

    # fake winapi ---------------------------------------------------------------------
    def lbutton(self, down):
        with self.lock:
            if self.phase == "idle" and self.cast_down and not down:
                self.phase = "shake"
                self.enters = 0
            self.cast_down = down if self.phase == "idle" else self.cast_down
            self.held = down

    def key(self, name):
        with self.lock:
            if name == "enter" and self.phase == "shake":
                self.enters += 1
                if self.enters >= 6:
                    self.phase, self.progress, self.bx, self.bv = "fight", 30.0, 800.0, 0.0


def install(sim):
    patch = dict(
        find_roblox=lambda: 1, client_rect=lambda h: (0, 0, W, H), is_active=lambda h: True,
        window_exists=lambda h: True, activate=lambda h, t=2.0: True, maximize=lambda h: None,
        lbutton=sim.lbutton, rbutton=lambda d: None, key_tap=sim.key, key_down=lambda k: None,
        key_up=lambda k: None, wheel=lambda c: None, mouse_move_rel=lambda dx, dy: None,
        mouse_move_screen=lambda x, y: None, cursor_pos=lambda: (0, 0), lbutton_is_down=lambda: sim.held,
    )
    for k, v in patch.items():
        setattr(winapi, k, v)
    capture.grab = sim.screen


class QuietStatus:
    def __init__(self):
        self.lines = []

    def set(self, slot, text):
        pass

    def log(self, text):
        self.lines.append(text)


def run(mode, secs, cast="Normal"):
    d = tempfile.mkdtemp()
    cfg = Config(d)
    prof = IniFile(cfg.active_profile_file)
    for sec, k, val in (("General", "AutoLowerGraphics", "false"), ("General", "AutoZoomInCamera", "false"),
                        ("General", "AutoEnableCameraMode", "false"), ("General", "AutoLookDownCamera", "false"),
                        ("General", "HoldRodCastDuration", "150"), ("General", "WaitForBobberDelay", "150"),
                        ("General", "RestartDelay", "300"), ("General", "RodSlotKey", ""),
                        ("Minigame", "ControlMode", mode), ("Cast", "CastMode", cast)):
        prof.write(sec, k, val)
    cfg = Config(d)
    sim = Sim()
    install(sim)
    st = QuietStatus()
    eng = Engine(cfg, st)
    th = threading.Thread(target=eng.run, daemon=True)
    th.start()
    time.sleep(secs)
    eng.stop()
    th.join(5)
    ratio = sim.inside / max(1, sim.frames)
    print("%-9s catches=%d  fish-in-bar=%.0f%%  engine-logs=%s" % (mode, sim.catches, 100 * ratio, st.lines[-3:]))
    return sim.catches, ratio


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "Precision", float(sys.argv[2]) if len(sys.argv) > 2 else 30)
