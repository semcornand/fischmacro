"""Minigame-frame edge tracking (UiEdge*): learns where the frame's top and bottom borders sit,
then reports the minigame "gone" once they disappear, so the reel is let go immediately."""
import numpy as np

from .util import ahk_round, now


class UiEdge:
    def __init__(self, vision):
        self.v = vision
        self.on = True
        self.known_good = False
        self.phantom_t = 0.0
        self.gate_n = 0
        self.reset()

    def configure(self, window_height, special_rod):
        """The SetupCapture part."""
        H = self.v.CaptureH
        self.top_rows = 29
        self.bot_off = H + 5
        self.edge_h = H + 38
        self.top_start = max(2, 18 - ahk_round(window_height * 0.0095))
        self.gate_n = 0
        slow = special_rod in ("Pinions Aria", "Darkheart")
        self.latch_ms = 500 if slow else 130
        self.resume_f = 0 if slow else 0.75
        self.state = 0
        self.known_good = False

    def reset(self):
        """UiEdgeReset()."""
        self.state = 0
        self.arm_t = self.fight_t0 = 0.0
        self.last_gone = False
        self.phantom_t = 0.0
        self.gone_t = self.green_t = 0.0
        self.call_n = 0
        self.learn_t = 0.0
        self.learn_n = 0
        self.acc_t, self.acc_b, self.cnt_t, self.cnt_b = {}, {}, {}, {}
        self.latch = False
        self.edge_ty = self.edge_by = -1
        self.peak_t = self.peak_b = 0.0

    def start(self):
        """UiEdgeStart()."""
        self.reset()
        if not self.on:
            self.state = 3
            return
        self.learn_t = self.fight_t0 = now()
        self.state = 1

    def _relearn(self, t):
        self.state = 1
        self.last_gone = False
        self.learn_t = t
        self.learn_n = 0
        self.acc_t, self.acc_b, self.cnt_t, self.cnt_b = {}, {}, {}, {}
        self.gone_t = self.green_t = 0.0
        self.call_n = 1

    # ------------------------------------------------------------------------ measures --

    def frac(self, r, step):
        """UiEdgeFrac(): share of columns whose brightness jumps by >= 20 across row r."""
        lum = self.v.edge_lum
        if lum is None or r < 2 or r > self.edge_h - 3 or self.v.CaptureW < 8:
            return 0.0
        a = lum[r - 2, 0:self.v.CaptureW:step]
        b = lum[r + 2, 0:self.v.CaptureW:step]
        return float((np.abs(a - b) >= 20).sum()) / a.size if a.size else 0.0

    def band_max(self, r0, r1, rstep, cstep):
        """UiEdgeBandMax() -> (best fraction, best row)."""
        best, best_r = 0.0, r0
        for r in range(r0, r1 + 1, rstep):
            f = self.frac(r, cstep)
            if f > best:
                best, best_r = f, r
        return best, best_r

    def track_edges_visible(self):
        self.gate_n = self.gate_n + 1 if 0 <= self.gate_n < 3 else 0
        t, _ = self.band_max(2 + self.gate_n % 2, self.top_rows - 3, 2, 8)
        b, _ = self.band_max(self.bot_off + 2 + self.gate_n // 2, self.edge_h - 3, 2, 8)
        return (t >= 0.5 and b >= 0.35) or (b >= 0.5 and t >= 0.35)

    def start_gate(self):
        """UiStartGate(): frame edges visible, or a phantom timeout passed."""
        if self.track_edges_visible():
            self.phantom_t = 0.0
            return True
        t = now()
        if not self.phantom_t:
            self.phantom_t = t
            return False
        if t - self.phantom_t >= (4.0 if self.known_good else 0.5):
            self.phantom_t = 0.0
            self.known_good = False
            return True
        return False

    # ---------------------------------------------------------------------------- tick --

    def tick(self, green_corner):
        """UiEdgeTick() -> "off" | "learning" | "present" | "gone".
        green_corner: callable for GreenCornerPresent()."""
        if self.state == 0:
            return "off"
        t = now()
        self.call_n += 1
        if self.state == 1:
            if self.call_n % 2 == 0:
                rot = self.learn_n % 3
                for r in range(max(self.top_start, 2) + rot, self.top_rows - 2, 3):
                    self.acc_t[r] = self.acc_t.get(r, 0) + self.frac(r, 8)
                    self.cnt_t[r] = self.cnt_t.get(r, 0) + 1
                for r in range(self.bot_off + 2 + rot, self.edge_h - 2, 3):
                    self.acc_b[r] = self.acc_b.get(r, 0) + self.frac(r, 8)
                    self.cnt_b[r] = self.cnt_b.get(r, 0) + 1
                self.learn_n += 1
            if self.learn_n >= 9 and t - self.learn_t >= 0.5:
                bt, btv = self._best(self.acc_t, self.cnt_t)
                bb, bbv = self._best(self.acc_b, self.cnt_b)
                self.peak_t = btv if bt >= 0 else 0
                self.peak_b = bbv if bb >= 0 else 0
                if self.peak_t < 0.4 or self.peak_b < 0.4:
                    if t - self.fight_t0 < 3.0:
                        self._relearn(t)
                        return "learning"
                    self.state = 3
                    return "present"
                _, self.edge_ty = self.band_max(bt - 1, bt + 1, 1, 2)
                _, self.edge_by = self.band_max(bb - 1, bb + 1, 1, 2)
                self.state = 2
                self.arm_t = t
                self.known_good = True
            return "learning"
        if self.state == 2 and self.call_n % 2 == 0:
            st, sb = self.frac(self.edge_ty, 3), self.frac(self.edge_by, 3)
            if st >= 0.5 * self.peak_t or (st >= 0.25 * self.peak_t and sb >= 0.5 * self.peak_b):
                self.last_gone = False
                if not self.latch and (not self.gone_t or (st >= self.resume_f * self.peak_t and sb >= self.resume_f * self.peak_b)
                                       or (t - self.gone_t) * 1000 >= 500):
                    self.gone_t = self.green_t = 0.0
            else:
                self.last_gone = True
                if not self.gone_t:
                    self.gone_t = t
                elif (t - self.gone_t) * 1000 >= self.latch_ms:
                    self.latch = True
                if (not self.latch and t - self.arm_t < 1.5
                        and (self.band_max(self.top_start, self.top_rows - 3, 1, 8)[0] >= 0.5 * self.peak_t
                             or self.band_max(self.bot_off + 2, self.edge_h - 3, 1, 8)[0] >= 0.5 * self.peak_b)):
                    self._relearn(t)
                    return "learning"
        if (self.state == 3 and self.call_n % 10 == 0) or (self.state == 2 and self.gone_t and self.call_n % 3 == 0):
            if green_corner():
                if not self.green_t:
                    self.green_t = t
            else:
                self.green_t = 0.0
        gone_ms = (t - self.gone_t) * 1000 if self.gone_t else 0
        green_ms = (t - self.green_t) * 1000 if self.green_t else 0
        if self.state == 2 and gone_ms >= 500 and (self.latch or self.last_gone):
            return "gone"
        if self.state == 2 and gone_ms >= 200 and green_ms >= 200:
            return "gone"
        if self.state == 3 and green_ms >= 800:
            return "gone"
        return "present"

    @staticmethod
    def _best(acc, cnt):
        bk, bv = -1, -1.0
        for k in sorted(acc):  # AHK enumerates integer keys in ascending order
            v = acc[k] / cnt[k]
            if v > bv:
                bk, bv = k, v
        return bk, bv
