"""A harsher simulated minigame, closer to real conditions, used to score detection changes.

    python tests/sim_hard.py Precision 40 [--level 0-3]

Adds what a real Roblox frame has and the easy simulator lacks:
  * the game renders at 60 fps, so a capture shows the state of the last game frame
  * input lag: a mouse press reaches the game 35 ms later
  * per-pixel noise, whole-frame brightness flicker, a bar shaded along its length
  * sparkle particles crossing the track, a fish line that drops out on some frames,
    and a fish-coloured decoy streak that appears now and then
Reports catches, fish-in-bar %, and the error of the fish position the controller acted on.
"""
import os
import sys
import threading
import time
import argparse
import collections

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import sim_game as sg  # noqa: E402

LEVELS = {  # noise sigma, flicker, sparkles, dropout prob, decoy prob, input lag s
    0: (0, 0.0, 0, 0.0, 0.0, 0.0),
    1: (4, 0.04, 2, 0.05, 0.02, 0.035),
    2: (8, 0.08, 4, 0.12, 0.06, 0.035),
    3: (12, 0.12, 7, 0.20, 0.12, 0.050),
}


class HardSim(sg.Sim):
    def __init__(self, level=2, seed=1):
        super().__init__()
        self.noise, self.flicker, self.sparkles, self.drop, self.decoy, self.lag = LEVELS[level]
        self.rng = np.random.default_rng(seed)
        self.inputs = collections.deque()  # (time effective, held)
        self.game_held = False
        self.render_t = 0.0
        self.snap = None
        self.truth = []  # (t, fish_x) of each rendered frame
        self.fx = 960.0
        self.fish_rgb = (0x43, 0x4B, 0x5B)  # the game's 0x434B5B
        self.bg = ""  # "colour": a moving, saturated rainbow scene behind the see-through track
        self.ox = self.oy = 0  # where the window's client area is on the screen
        self.ydrift = 0  # draw the whole minigame this many px lower than the usual spot

    def shift_fish_colour(self, d):
        """Make the on-screen fish colour differ from the profile's (lighting, graphics, mutations)."""
        self.fish_rgb = tuple(int(min(255, max(0, c + d))) for c in self.fish_rgb)

    def lbutton(self, down):
        super().lbutton(down)
        with self.lock:
            self.inputs.append((time.perf_counter() + self.lag, down))

    def step(self):
        if getattr(self, "style", "") == "tryhard_real":
            return self._step_real()
        t = time.perf_counter()
        if getattr(self, "frame60", False):
            # the real game runs its minigame once per frame (60 fps): it only sees the button
            # state at that moment, not how often it flipped in between
            nf = getattr(self, "_next_frame", 0.0)
            if t < nf:
                return
            self._next_frame = max(nf + 1 / 60, t) if nf else t + 1 / 60
        frz = getattr(self, "freeze", 0)
        if frz or getattr(self, "ability", 0):
            # Real Fisch: the bar is frozen ~2 s at the start of a fight, and the minigame only reacts
            # to press/release *changes*; a change made during the freeze is lost, and pressing again
            # while the button is already down is no change.
            if self.phase != "fight":
                self._fight_t0 = None
            elif getattr(self, "_fight_t0", None) is None:
                self._fight_t0 = t
            frozen = self.phase == "fight" and (t - self._fight_t0 < frz or self._in_ability(t))
            while self.inputs and self.inputs[0][0] <= t:
                d = self.inputs.popleft()[1]
                if d != getattr(self, "os_down", False):
                    self.os_down = d
                    if not frozen:
                        self.game_held = d
            if frozen:  # nothing moves or scores while frozen; only the fish line is drawn
                keep = (self.bx, self.progress, self.frames, self.inside)
                real_held, self.held = self.held, self.game_held
                super().step()
                self.held = real_held
                self.bx, self.progress, self.frames, self.inside = keep
                self.bv = 0.0
                return
        else:
            while self.inputs and self.inputs[0][0] <= t:
                self.game_held = self.inputs.popleft()[1]
        real_held, self.held = self.held, self.game_held  # physics sees the lagged input
        super().step()
        self.held = real_held

    def _render(self, t):
        if getattr(self, "style", "") in ("tryhard", "tryhard_real"):
            return self._render_tryhard(t)
        return self._render_normal(t)

    # Real Tryhard behaviour, measured from a 30 fps recording of an actual fight (1041 px window):
    # held +780 px/s^2, released -616 px/s^2, ~33 ms input delay, speeds about +-475 px/s, and the
    # fish's own recorded path. Scaled to this 1920 px simulated window.
    REAL_SCALE = 1920 / 1041

    def _step_real(self):
        t = time.perf_counter()
        while self.inputs and self.inputs[0][0] <= t + self.lag - 0.033:
            self.game_held = self.inputs.popleft()[1]
        dt, self.t_last = t - self.t_last, t
        dt = min(dt, 0.05)
        if self.phase == "fight":
            s = self.REAL_SCALE
            self.bv += (780 * s if self.game_held else -616 * s) * dt
            self.bv = max(-560 * s, min(560 * s, self.bv))
            self.bx += self.bv * dt
            lo, hi = 148 * s, 920 * s - self.bw
            if self.bx < lo or self.bx > hi:
                self.bx, self.bv = min(max(self.bx, lo), hi), 0.0
            if not hasattr(self, "path"):
                p = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "tryhard_fish_path.npy"))[0]
                p = p[~np.isnan(p)] * s
                self.path = np.concatenate([p, p[::-1]])
                self.fight_t0 = t
            k = (t - self.fight_t0) * 30
            i0 = int(k) % len(self.path)
            i1 = (i0 + 1) % len(self.path)
            self.fx = self.path[i0] + (self.path[i1] - self.path[i0]) * (k - int(k))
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
            if hasattr(self, "path"):
                del self.path

    def _background(self, y0, y1, x0, x1, t, default):
        """The scene behind the minigame. With bg="colour" it's a drifting rainbow with bright
        blobs (sunsets, auroras, neon events, lava...), otherwise a flat colour."""
        h, w = y1 - y0, x1 - x0
        if self.bg != "colour":
            return np.broadcast_to(np.array(default, float), (h, w, 3)).copy()
        tex = self._bg_texture()
        dx = int(t * 90) % (tex.shape[1] - sg.W - 2)  # the scene drifts sideways and up/down
        dy = int(150 + 140 * np.sin(t * 0.6))
        ys = np.clip(np.arange(y0, y1) + dy, 0, tex.shape[0] - 1)
        xs = np.clip(np.arange(x0, x1) + dx, 0, tex.shape[1] - 1)
        return tex[ys[:, None], xs[None, :]].astype(float)

    def _bg_texture(self):
        tex = getattr(self, "_tex", None)
        if tex is None:
            H, W = sg.H + 320, sg.W * 3
            ys = np.arange(H)[:, None].astype(np.float32)
            xs = np.arange(W)[None, :].astype(np.float32)
            hue = (xs / 420.0 + ys / 260.0) % 1.0
            val = 150 + 90 * np.sin(xs / 37.0) * np.cos(ys / 23.0)
            k = (hue[..., None] * 6 + np.array([0, 4, 2], np.float32)) % 6
            rgb = val[..., None] * (1 - np.clip(np.minimum(k, 4 - k), 0, 1))
            rng = np.random.default_rng(7)
            for i in range(40):  # bright blobs
                cx, cy = rng.uniform(0, W), rng.uniform(0, H)
                blob = np.exp(-(((xs - cx) / 60) ** 2 + ((ys - cy) / 25) ** 2))
                rgb += blob[..., None] * rng.uniform(80, 255, 3).astype(np.float32)
            tex = self._tex = np.clip(rgb, 0, 255).astype(np.uint8)
        return tex

    def _render_tryhard(self, t):
        """Tryhard Rod look, measured from a real frame: dark-red track, red bar (bright while the
        fish is inside, dark when not) with two light arrows, and a dark marker stripe that runs
        above and below the bar."""
        x0, x1 = (int(sg.W * 0.05), int(sg.W * 0.95)) if self.style == "tryhard_real" else (int(sg.BAR_L) - 30, int(sg.BAR_R) + 30)
        y0, y1 = int(sg.H * 0.74), int(sg.H * 0.95)
        img = self._background(y0, y1, x0, x1, t, (60.0, 50, 70))
        if self.phase == "fight":
            ys = np.arange(y0, y1)[:, None]
            xs = np.arange(x0, x1)[None, :]
            bt, bb = sg.H * 0.827, sg.H * 0.889
            if self.style == "tryhard_real":
                track = (ys >= bt) & (ys <= bb) & (xs >= 148 * self.REAL_SCALE) & (xs <= 920 * self.REAL_SCALE)
            else:
                track = (ys >= bt) & (ys <= bb) & (xs >= sg.BAR_L - 300) & (xs <= sg.BAR_R + 300)
            img[track] = 0.75 * np.array((45, 23, 28)) + 0.25 * img[track]  # see-through track
            inside = self.bx <= self.fx <= self.bx + self.bw
            bar = (ys >= bt) & (ys <= bb) & (xs >= self.bx) & (xs < self.bx + self.bw)
            img[bar] = (179, 6, 7) if inside else (95, 2, 10)
            aw = max(3, int(self.bw * 0.06))
            for fr in ((0.13, 0.87) if inside else ()):  # real frames: the dark bar has no arrows
                ax = self.bx + self.bw * fr
                img[bar & (np.abs(xs - ax) < aw / 2) & (np.abs(ys - (bt + bb) / 2) < (bb - bt) * 0.25)] = (186, 82, 83)
            sw = sg.W * 11 / 1041
            if self.rng.random() > self.drop:
                stripe = (np.abs(xs - self.fx) < sw / 2) & (ys >= sg.H * 0.80) & (ys <= sg.H * 0.90)
                img[stripe & bar] = (97, 1, 2)
                img[stripe & ~bar] = (52, 7, 7)
            for _ in range(self.sparkles):
                sx, sy = self.rng.uniform(x0, x1), self.rng.uniform(bt - 5, bb + 5)
                r = self.rng.integers(1, 4)
                img[(np.abs(xs - sx) <= r) & (np.abs(ys - sy) <= r)] = self.rng.integers(0, 256, 3)
            img *= 1 + self.rng.uniform(-self.flicker, self.flicker)
        if self.noise:
            img += self.rng.normal(0, self.noise, img.shape)
        out = np.zeros(img.shape[:2] + (4,), np.uint8)
        out[..., :3] = np.clip(img, 0, 255)[..., ::-1]
        self.snap = (x0, y0, out)
        self.truth.append((t, self.fx if self.phase == "fight" else None))

    def _render_normal(self, t):
        """The full fish-bar area as the game drew it on its last 60 fps frame."""
        x0, x1 = int(sg.BAR_L) - 30, int(sg.BAR_R) + 30
        y0, y1 = sg.BAR_T - 30, sg.BAR_B + 40
        img = self._background(y0, y1, x0, x1, t, (90.0, 90, 90))
        if self.phase == "fight":
            ys = np.arange(y0, y1)[:, None]
            xs = np.arange(x0, x1)[None, :]
            frame = (xs >= sg.BAR_L - 4) & (xs <= sg.BAR_R + 4)
            img[(ys >= sg.BAR_T - 18) & (ys < sg.BAR_T - 10) & frame] = 170
            dark = (ys >= sg.BAR_T - 10) & (ys <= sg.BAR_B + 12) & frame
            img[dark] = 35 * 0.7 + 0.3 * img[dark]  # see-through dark track
            img[(ys > sg.BAR_B + 12) & (ys < sg.BAR_B + 22) & frame] = 170
            rows = (ys >= sg.BAR_T) & (ys <= sg.BAR_B)
            inbar = rows & (xs >= self.bx) & (xs < self.bx + self.bw)
            if getattr(self, "bar_hide", 0) and (t % 2.0) < self.bar_hide:  # glare washes the bar out
                inbar = inbar & False
            shade = 241 - 18 * np.clip((xs - self.bx) / self.bw, 0, 1) * (np.abs(xs - self.bx - self.bw / 2) < self.bw / 2 - 6)
            img[inbar] = np.broadcast_to(shade[..., None], img.shape)[inbar]
            if self.rng.random() > self.drop:
                fish = rows & (xs >= self.fx - 2) & (xs < self.fx + 2)
                img[fish] = self.fish_rgb
            if self.rng.random() < self.decoy:
                dx = self.rng.uniform(sg.BAR_L, sg.BAR_R)
                img[rows & (xs >= dx) & (xs < dx + 3) & (ys < sg.BAR_T + 12)] = self.fish_rgb
            for _ in range(self.sparkles):
                sx, sy = self.rng.uniform(x0, x1), self.rng.uniform(sg.BAR_T - 5, sg.BAR_B + 5)
                r = self.rng.integers(1, 4)
                img[(np.abs(xs - sx) <= r) & (np.abs(ys - sy) <= r)] = self.rng.integers(0, 256, 3)
            img *= 1 + self.rng.uniform(-self.flicker, self.flicker)
        if self.noise:
            img += self.rng.normal(0, self.noise, img.shape)
        out = np.zeros(img.shape[:2] + (4,), np.uint8)
        out[..., :3] = np.clip(img, 0, 255)[..., ::-1]  # RGB -> BGR
        self.snap = (x0, y0, out)
        self.truth.append((t, self.fx if self.phase == "fight" else None))

    def _in_ability(self, t):
        """A rod/fish ability every `ability` s of a fight: for 0.7 s the minigame freezes (input
        changes are lost) and jumps around, up/down and sideways."""
        ab = getattr(self, "ability", 0)
        t0 = getattr(self, "_fight_t0", None)
        if not ab or t0 is None or self.phase != "fight":
            return False
        k = t - t0 - 2.5
        return k > 0 and (k % ab) > ab - 0.7

    def screen(self, x, y, w, h):
        with self.lock:
            self.step()
            t = time.perf_counter()
            if self.snap is None or t - self.render_t >= 1 / 60:
                self.render_t = t
                self._render(t)
            x0, y0, img = self.snap
            x, y = x - self.ox, y - self.oy
            y0 += self.ydrift
            if getattr(self, "shake", 0):  # the whole minigame jumps up and down (rod effects)
                k = int(t * 12)
                rng = np.random.default_rng(k)
                y0 += int(rng.integers(-self.shake, self.shake + 1)) if rng.random() < 0.6 else 0
            if self._in_ability(t):
                rng = np.random.default_rng(int(t * 15))
                y0 += int(rng.integers(-16, 17))
                x0 += int(rng.integers(-25, 26))
            out = np.full((h, w, 4), 90, np.uint8)
            if self.bg == "colour":
                out[..., :3] = self._background(y, y + h, x, x + w, t, 90)[..., ::-1].astype(np.uint8)
            ax0, ay0 = max(x, x0), max(y, y0)
            ax1, ay1 = min(x + w, x0 + img.shape[1]), min(y + h, y0 + img.shape[0])
            if ax1 > ax0 and ay1 > ay0:
                out[ay0 - y:ay1 - y, ax0 - x:ax1 - x] = img[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
            return out


def run(mode, secs, level, seed=1, profile_extra=(), shift=0, style="", ydrift=0, move=0.0, bg="", bar_hide=0.0, eng_attrs=None, shake=0, freeze=0.0, ability=0.0, frame60=False):
    import tempfile
    from deepfish.config import Config, IniFile
    from deepfish.engine import Engine
    d = tempfile.mkdtemp()
    cfg = Config(d)
    prof = IniFile(cfg.active_profile_file)
    for sec, k, val in (("General", "AutoLowerGraphics", "false"), ("General", "AutoZoomInCamera", "false"),
                        ("General", "AutoEnableCameraMode", "false"), ("General", "AutoLookDownCamera", "false"),
                        ("General", "HoldRodCastDuration", "150"), ("General", "WaitForBobberDelay", "150"),
                        ("General", "RestartDelay", "300"), ("General", "RodSlotKey", ""),
                        ("Minigame", "ControlMode", mode)) + tuple(profile_extra):
        prof.write(sec, k, val)
    cfg = Config(d)
    sim = HardSim(level, seed)
    sim.shift_fish_colour(shift)
    sim.style = style
    if style == "tryhard_real":
        sim.bw = int(100 * sim.REAL_SCALE)
        sim.bx = 500 * sim.REAL_SCALE
    sg.install(sim)
    sim.ydrift = ydrift
    sim.bg = bg
    sim.bar_hide = bar_hide
    sim.shake = shake
    sim.freeze = freeze
    sim.ability = ability
    sim.frame60 = frame60
    from deepfish import winapi
    winapi.client_rect = lambda h: (sim.ox, sim.oy, sg.W, sg.H)
    stop_move = threading.Event()
    if move:
        def mover():  # drag the window to a new place every `move` seconds
            k = 0
            while not stop_move.wait(move):
                k += 1
                with sim.lock:
                    sim.ox, sim.oy = (137 * k) % 400, (61 * k) % 200
        threading.Thread(target=mover, daemon=True).start()
    st = sg.QuietStatus()
    eng = Engine(cfg, st)
    for k, val in (eng_attrs or {}).items():
        setattr(eng, k, val)
    errs, frames = [], [0]
    orig_cap = eng.capture_fish_bar

    def cap():
        orig_cap()
        frames[0] += 1
    eng.capture_fish_bar = cap

    for name in ("precision_control", "manual_control"):
        orig = getattr(eng, name)

        def wrapped(*a, _o=orig, _n=name):
            fx = a[1] if _n == "precision_control" else eng.FishX
            tr = sim.truth[-1][1] if sim.truth else None
            if tr is not None and fx is not None and fx >= 0:
                errs.append(abs(fx - tr))
            return _o(*a)
        setattr(eng, name, wrapped)

    th = threading.Thread(target=eng.run, daemon=True)
    th.start()
    time.sleep(secs)
    eng.stop()
    stop_move.set()
    th.join(5)
    e = np.array(errs) if errs else np.array([np.nan])
    res = dict(catches=sim.catches, inbar=sim.inside / max(1, sim.frames), err_med=float(np.median(e)),
               err_p95=float(np.percentile(e, 95)), big=float((e > 25).mean()), fps=frames[0] / secs)
    print("%-9s%s L%d%s catches=%2d  fish-in-bar=%3.0f%%  fish err median=%.1fpx p95=%.1fpx  >25px=%4.1f%%  capture fps=%.0f"
          % (mode, (" " + style if style else "") + (" ydrift%+d" % ydrift if ydrift else "") + (" move/%gs" % move if move else "") + (" bg=" + bg if bg else ""), level, (" shift%+d" % shift) if shift else "", res["catches"], 100 * res["inbar"], res["err_med"], res["err_p95"], 100 * res["big"], res["fps"]))
    res["offset_pct"] = cfg.BarOffsetPct
    res["log"] = list(getattr(st, "lines", []))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="Precision")
    ap.add_argument("secs", nargs="?", type=float, default=40)
    ap.add_argument("--level", type=int, default=2)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--shift", type=int, default=0, help="offset the fish colour on screen")
    ap.add_argument("--style", default="", help="'tryhard' for the Tryhard Rod look (also set Minigame.SpecialRod)")
    ap.add_argument("--ydrift", type=int, default=0, help="draw the minigame this many px lower")
    ap.add_argument("--bg", default="", help="'colour' for a colourful scene behind the track")
    ap.add_argument("--move", type=float, default=0, help="move the window every N seconds")
    ap.add_argument("--set", action="append", default=[], help="Section.Key=value profile override")
    a = ap.parse_args()
    extra = []
    for s in a.set:
        k, v = s.split("=", 1)
        sec, key = k.split(".", 1)
        extra.append((sec, key, v))
    run(a.mode, a.secs, a.level, a.seed, extra, a.shift, a.style, a.ydrift, a.move, a.bg)
