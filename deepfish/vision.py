"""Bar / fish / arrow detection on the captured fish-bar strip.

Every method keeps the name and behaviour of its AHK counterpart (ScanRowBar -> scan_row_bar ...).
Coordinates returned are window-client X positions, like the original (FishBarLeft + column).

Buffer layout mirrors the AHK DIB:
    edge  rows 0..17            : 18 rows above the bar (UI-edge detection)
    cap   rows 0..CaptureH-1    : the fish bar itself
          rows CaptureH..+19    : 20 rows below it
"""
import math
import time

import numpy as np

from . import extra_rods as xr

from . import capture, colors
from .tryhard import tryhard_scan
from .util import ahk_round, median_of, now, tick_ms


def _groups(idx, maxdiff):
    """Split sorted indices into runs whose consecutive gaps are <= maxdiff -> [(start, end)]."""
    if idx.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > maxdiff) + 1
    starts = np.concatenate(([0], cuts))
    ends = np.concatenate((cuts - 1, [idx.size - 1]))
    return [(int(idx[s]), int(idx[e])) for s, e in zip(starts, ends)]


def _longest(groups):
    """Longest (start, end) run; the first one wins ties (AHK uses strict >)."""
    best, best_len = None, 0
    for s, e in groups:
        if e - s + 1 > best_len:
            best, best_len = (s, e), e - s + 1
    return best


class Vision:
    def __init__(self, cfg):
        self.cfg = cfg
        self.mg_in_play = False
        # geometry (set by setup())
        self.FishBarLeft = self.FishBarTop = 0.0
        self.CaptureW = self.CaptureH = 1
        self.WindowWidth = self.WindowHeight = 0
        self.client_origin = (0, 0)
        self.edge = self.cap = None
        self.edge_lum = self.lum = None
        # detection state (globals in the AHK script)
        self.RunLeft = 0.0
        self.RunWidth = 0
        self.BarScanRow = -1
        self.BarRowAgreement = 0
        self.BarWidthTrusted = True
        self.RelLock = None  # "" in AHK until the first fight resets it to 0
        self.RelBarL = self.RelBarR = self.RelBarRow = 0
        self.LastFishX = -1
        self.LastBarL = self.LastBarR = -1
        self.BarLiveL = self.BarLiveR = -1
        self.BarLiveMiss = 0
        self.BarWLive = -1
        self.BarLiveOnlyAt = 0
        self.BarColRing = []
        self.BarColT = 0.0
        # Lines mode
        self.LineScanned = False
        self.LineFound = False
        self.LineFishSeen = False
        self.LineFishX = -1
        self.LineList = []
        self.LineBarL = 0.0
        self.LineBarW = -1
        self.LineBarAge = 99
        # Darkheart
        self.DarkHoldN = 0
        self.DarkFlashing = False
        self.DarkAcc = 0.0
        # Tryhard Rod
        self.TryScanned = self.TryFound = False
        self.TryFishX = -1
        self.TryBarL, self.TryBarW = -1, 0
        self.TryTrackL = self.TryTrackR = -1
        # Tryhard: extra rows grabbed above the usual 18, so the fish stripe is always seen where it
        # sticks out above the see-through track (its most reliable part on colourful scenery)
        self.ExtraTop = 0
        self.top_full = None
        self.band_rows = (0, 0)
        self.ShakeExtra = 0
        self.ShakeRef = None
        self.ShakeCols = None
        self.ShakeDy = 0
        self.CastStatic = False
        self._cast_prev, self._cast_same_t = None, 0.0
        # enhanced detection
        self._med_src = None
        self._prev_cap = None
        self.med = self.med_lum = None
        self.noise = 0.0

    # ------------------------------------------------------------------------- capture --

    def setup(self, origin, ww, wh, bar_left, bar_right, bar_top, bar_bottom):
        """SetupCapture (core part)."""
        self.client_origin = origin
        self.WindowWidth, self.WindowHeight = ww, wh
        self.FishBarLeft, self.FishBarTop = bar_left, bar_top
        self.CaptureW = max(1, ahk_round(bar_right - bar_left))
        self.CaptureH = max(1, ahk_round(bar_bottom - bar_top) + 1)
        self.UiEdgeH = self.CaptureH + 38
        cfg = self.cfg
        # shake compensation: rows grabbed above and below to follow a shaking minigame
        self.ShakeExtra = max(6, ahk_round(wh * 0.035)) if getattr(cfg, "ShakeFollow", False) else 0
        self.shake_clear()
        if cfg.SpecialRod == "Halibut Harpoon":
            # the "!" circle shows up to 7.5 % of the height above the strip
            self.ExtraTop = max(18, ahk_round(wh * 0.08)) - 18
            self.band_rows = (0, 0)
        elif cfg.SpecialRod == "Pinions Aria":
            # the fish line's cyan top sits up to 2 % of the height above the strip
            self.ExtraTop = max(18, ahk_round(wh * 0.024)) - 18
            self.band_rows = (0, 0)
        elif cfg.SpecialRod == "Tryhard Rod" and getattr(cfg, "EnhancedDetection", False):
            above = max(18, ahk_round(wh * 0.042))  # rows grabbed above the strip
            self.ExtraTop = above - 18
            # the band just above the track's top edge, where the stripe always shows (real frames:
            # the track starts 1.3 % of the height above the strip, the stripe 1.9-4.8 % above it,
            # depending on where the fish icon bobs)
            self.band_rows = (max(0, above - ahk_round(wh * 0.028)), max(1, above - ahk_round(wh * 0.016)))
        else:
            self.ExtraTop = 0

    def capture_strip(self, origin=None):
        """CaptureStrip(): grab the bar plus 18 rows above and 20 below. With shake compensation
        a few more rows are grabbed above and below, and the strip follows the minigame when it
        jumps up or down (some rods and effects shake the whole minigame)."""
        if origin is not None:
            self.client_origin = origin
        cx, cy = self.client_origin
        x = self.ExtraTop
        se = self.ShakeExtra
        buf = capture.grab(cx + ahk_round(self.FishBarLeft), cy + ahk_round(self.FishBarTop) - 18 - x - se,
                           self.CaptureW, self.CaptureH + 38 + x + 2 * se)
        dy = self._shake_dy(buf) if se else 0
        base = se + dy
        win = buf[base:base + x + self.CaptureH + 38]
        self.set_frame(win[x:] if x else win)
        if x:
            self.top_full = win

    # ---------------------------------------------------------------- shake following --

    def _shake_profile(self, buf):
        """Vertical brightness profile of the grabbed rows (every 8th column is plenty)."""
        cols = buf[:, ::8, 1]  # the green channel alone follows brightness well enough
        return cols.mean(axis=1, dtype=np.float32)

    def _shake_dy(self, buf):
        """How many rows the minigame moved from the reference (0 when there is none yet)."""
        se = self.ShakeExtra
        prof = self._shake_profile(buf)
        if self.ShakeRef is None:
            self._shake_last_prof = prof
            return 0
        ref = self.ShakeRef
        n = ref.size
        lo = self.ExtraTop + 18 - 6  # match the strip rows and a little around them
        if prof.size < 2 * se + lo + n:
            return 0
        # all candidate moves at once: a sliding window over the profile against the reference
        win = np.lib.stride_tricks.sliding_window_view(prof[lo:lo + 2 * se + n], n)  # (2se+1, n)
        sad = np.abs(win - ref).mean(axis=1)
        dys = np.arange(-se, se + 1)
        ok = sad <= sad.min() + 0.5
        best_dy = int(dys[ok][np.argmin(np.abs(dys[ok]))])  # ties: the smaller move
        self.ShakeDy = best_dy
        return best_dy

    def shake_set_reference(self, cols=None):
        """Remember how the minigame looks now (call when it is known to be in place, e.g. at the
        start of the fight). cols: (start, end) strip columns to watch, e.g. the bar's span."""
        if not self.ShakeExtra:
            return
        self.ShakeCols = cols
        se = self.ShakeExtra
        cx, cy = self.client_origin
        x = self.ExtraTop
        buf = capture.grab(cx + ahk_round(self.FishBarLeft), cy + ahk_round(self.FishBarTop) - 18 - x - se,
                           self.CaptureW, self.CaptureH + 38 + x + 2 * se)
        prof = self._shake_profile(buf)
        lo = x + 18 - 6
        self.ShakeRef = prof[se + lo:se + lo + self.CaptureH + 12].copy()
        self.ShakeDy = 0

    def shake_clear(self):
        self.ShakeRef = None
        self.ShakeCols = None
        self.ShakeDy = 0

    def set_frame(self, edge):
        """Install a BGRA buffer of shape (CaptureH + 38, CaptureW, 4). Also used by the tests."""
        self.edge = edge
        self.cap = edge[18:]
        self.top_full = None
        e = edge.astype(np.int16)
        self.edge_lum = (e[..., 0] + e[..., 1] + e[..., 2]) // 3
        self.lum = self.edge_lum[18:]

    def new_frame(self):
        """The per-frame cache flags CaptureFishBar clears (CaptureStrip alone does not)."""
        self.LineScanned = False
        self.TryScanned = False

    # ---------------------------------------------------------------------- primitives --

    def _row(self, y):
        return 0 <= y < self.CaptureH

    def _bar_row(self):
        r = self.BarScanRow
        return r if 0 <= r < self.CaptureH else self.CaptureH // 2

    def bar_pix_at(self, x, y):
        """BarPixAt(): 0xRRGGBB or -1."""
        if x < 0 or x >= self.CaptureW or y < 0 or y >= self.CaptureH:
            return -1
        return colors.px_rgb(self.cap[y, x])

    def color_first_x(self, o, tol, y, x0, x1):
        if o.n < 1 or not self._row(y):
            return -1
        x0, x1 = max(0, int(x0)), min(self.CaptureW - 1, int(x1))
        if x1 < x0:
            return -1
        idx = np.flatnonzero(o.hits(self.cap[y, x0:x1 + 1], tol))
        return self.FishBarLeft + x0 + int(idx[0]) if idx.size else -1

    def color_last_x(self, o, tol, y, x0, x1):
        if o.n < 1 or not self._row(y):
            return -1
        x0, x1 = max(0, int(x0)), min(self.CaptureW - 1, int(x1))
        if x1 < x0:
            return -1
        idx = np.flatnonzero(o.hits(self.cap[y, x0:x1 + 1], tol))
        return self.FishBarLeft + x0 + int(idx[-1]) if idx.size else -1

    def color_center_x(self, o, tol, y, x0, x1):
        """ColorListCenterX(): centre of the first run (misses of up to 4px bridged)."""
        if o.n < 1 or not self._row(y):
            return -1
        x0, x1 = max(0, int(x0)), min(self.CaptureW - 1, int(x1))
        if x1 < x0:
            return -1
        idx = np.flatnonzero(o.hits(self.cap[y, x0:x1 + 1], tol))
        if not idx.size:
            return -1
        s, e = _groups(idx, 5)[0]
        return self.FishBarLeft + ((x0 + s + x0 + e) / 2)

    # ----------------------------------------------------------------- bar by brightness --

    def scan_row_bar(self, y, min_run):
        """ScanRowBar()."""
        if not self._row(y):
            return False
        lum = self.lum[y, :self.CaptureW]
        mn, mx = int(lum.min()), int(lum.max())
        if mx - mn < 40:
            return False
        thr = mn + (mx - mn) * 0.55
        max_gap = max(6, ahk_round(self.CaptureW * 0.06))
        best = _longest(_groups(np.flatnonzero(lum > thr), max_gap + 1))
        if best is None or best[1] - best[0] + 1 < min_run:
            return False
        self.RunLeft = self.FishBarLeft + best[0]
        self.RunWidth = best[1] - best[0] + 1
        return True

    def calibrate_bar_row(self, min_run):
        """CalibrateBarRow()."""
        best_len, best_row, best_left = 0, -1, 0.0
        runs = {}
        for y in range(self.CaptureH):
            if self.scan_row_bar(y, min_run):
                runs[y] = (self.RunLeft, self.RunWidth)
                if self.RunWidth > best_len:
                    best_len, best_row, best_left = self.RunWidth, y, self.RunLeft
        if best_row < 0:
            self.BarRowAgreement = 0
            return False
        centre = best_left + best_len / 2
        agree = sum(1 for l, w in runs.values()
                    if abs(l + w / 2 - centre) <= self.CaptureW * 0.15 and best_len * 0.5 <= w <= best_len * 1.5)
        self.BarRowAgreement = agree
        self.BarScanRow = best_row
        self.RunLeft, self.RunWidth = best_left, best_len
        return True

    def find_bar_relative(self):
        """FindBarRelative()."""
        row = self._bar_row()
        lum = self.lum[row, :self.CaptureW]
        mx = int(lum.max())
        avg = int(lum.sum()) // self.CaptureW
        thr = max(30, (mx - avg) * 35 // 100) + avg
        if mx < thr:
            return False
        best = _longest(_groups(np.flatnonzero(lum >= thr), 5))
        if best is None:
            return False
        w = best[1] - best[0] + 1
        if w < 8 or w > self.CaptureW * 0.6:
            return False
        self.RunLeft, self.RunWidth = self.FishBarLeft + best[0], w
        self.RelBarL, self.RelBarR, self.RelBarRow = best[0], best[1], row
        return True

    def find_fish_relative(self):
        """FindFishRelative(): the most distinct short run inside the relative bar."""
        if self.RelBarR - self.RelBarL < 20:
            return -1
        seg = self.cap[self.RelBarRow, self.RelBarL:self.RelBarR + 1, :3].astype(np.int32)
        n = seg.shape[0]
        m = seg.sum(axis=0) // n
        d = np.abs(seg - m).sum(axis=1)
        thr = max(16, (int(d.sum()) // n) * 3)
        best_score, best = 0, None
        for s, e in _groups(np.flatnonzero(d >= thr), 1):
            sc = int(d[s:e + 1].sum())
            if e - s + 1 <= 25 and sc > best_score:
                best_score, best = sc, (s, e)
        if best is None:
            return -1
        fx = self.FishBarLeft + self.RelBarL + (best[0] + best[1]) / 2
        self.LastFishX = fx
        return fx

    # ------------------------------------------------------------------- bar by colour --

    def track_run_at(self, row):
        """TrackRunAt(): longest bright run against the row's median brightness."""
        if not self._row(row) or self.CaptureW < 40:
            return None
        lum = self.lum[row, :self.CaptureW]
        hist = np.bincount(lum // 4, minlength=64)
        b = int(np.argmax(np.cumsum(hist) >= self.CaptureW // 2))
        med = b * 4 + 2
        thr = max(med * 2, med + 15)
        best = _longest(_groups(np.flatnonzero(lum > thr), 21))
        if best is None or best[1] - best[0] + 1 < 40:
            return None
        return best

    def bar_by_track_contrast(self, row):
        """BarByTrackContrast() -> (left, width) or None."""
        r0 = self.track_run_at(row)
        if r0 is None:
            return None
        s0, e0 = r0
        w0 = e0 - s0 + 1
        slack = max(6, ahk_round(w0 * 0.06))
        dy = max(2, ahk_round(self.CaptureH * 0.15))
        for sgn in (-1, 1):
            ry = min(max(row + sgn * dy, 1), self.CaptureH - 2)
            if ry == row:
                continue
            r1 = self.track_run_at(ry)
            if r1 is None or abs(r1[0] - s0) > slack or abs(r1[1] - e0) > slack:
                return None
        return self.FishBarLeft + s0, w0

    def bar_end_inside(self, row, x, d):
        """BarEndInside()."""
        if not self._row(row):
            return False
        xo, xi = x + d * 10, x - d * 18
        if not (0 <= xo < self.CaptureW and 0 <= xi < self.CaptureW):
            return False
        po = self.cap[row, xo, :3].astype(int)
        pi = self.cap[row, xi, :3].astype(int)
        return bool((np.abs(po - pi) <= 40).all())

    @staticmethod
    def _bar_live_ok(px, po, tol, prev):
        """BarLiveOk()."""
        if po < 0:
            return prev
        if (abs(((px >> 16) & 0xFF) - ((po >> 16) & 0xFF)) <= tol and abs(((px >> 8) & 0xFF) - ((po >> 8) & 0xFF)) <= tol
                and abs((px & 0xFF) - (po & 0xFF)) <= tol):
            return -1
        return px

    def max_bar_frac(self):
        """Widest believable bar, as a share of the strip. A bar with its own preset colours (e.g.
        Nates Blade, whose bar grows to ~90 % of the track) is proven by its colour; the plain white
        bar keeps the original 75 % so bright scenery isn't taken for it."""
        c = str(self.cfg.BarLeftColor or "").upper()
        return 1.0 if c and c not in ("0XF1F1F1", "F1F1F1") else 0.75

    def find_bar_by_color(self):
        """FindBarByColor(): the bar's left/right end colours, with live-colour tracking."""
        cfg = self.cfg
        if cfg.BarLeftColor == "" or cfg.BarRightColor == "":
            return False
        row = self._bar_row()
        l_list, r_list = colors.parse(cfg.BarLeftColor), colors.parse(cfg.BarRightColor)
        if l_list.n < 1 or r_list.n < 1:
            return False
        tol = cfg.BarColorTolerance
        ad_tol = tol + 24
        l_live = colors.ColorList.one(self.BarLiveL) if (self.mg_in_play and self.BarLiveL >= 0) else None
        r_live = colors.ColorList.one(self.BarLiveR) if (self.mg_in_play and self.BarLiveR >= 0) else None
        W, L0 = self.CaptureW, self.FishBarLeft

        l = r = -1
        if self.LastBarL >= 0:
            lx = ahk_round(self.LastBarL - L0)
            if l_live:
                l = self.color_first_x(l_live, ad_tol, row, lx - 70, lx + 70)
            if l < 0:
                l = self.color_first_x(l_list, tol, row, lx - 70, lx + 70)
        if self.LastBarR >= 0:
            rx = ahk_round(self.LastBarR - L0)
            if r_live:
                r = self.color_last_x(r_live, ad_tol, row, rx - 70, rx + 70)
            if r < 0:
                r = self.color_last_x(r_list, tol, row, rx - 70, rx + 70)
        if l < 0:
            l = self.color_first_x(l_list, tol, row, 0, W - 1)
        if r < 0:
            r = self.color_last_x(r_list, tol, row, 0, W - 1)
        if l < 0 or r < 0:
            for i in range(1, 4):
                y2 = math.floor(self.CaptureH * (i * 2 - 1) / 6)
                if l < 0:
                    l = self.color_first_x(l_list, tol, y2, 0, W - 1)
                if r < 0:
                    r = self.color_last_x(r_list, tol, y2, 0, W - 1)
                if l >= 0 and r >= 0:
                    break

        tc_used = False
        ref_w = median_of(self.BarColRing) if len(self.BarColRing) >= 3 else 0
        tc_now = now()
        if self.mg_in_play and ref_w > 8 and self.BarColT and (tc_now - self.BarColT) <= 3.0:
            cur_w = (r - l + 1) if (l >= 0 and r > l) else 0
            if cur_w < ref_w * 0.9:
                tc = self.bar_by_track_contrast(row)
                if tc and abs(tc[1] - ref_w) <= ref_w * 0.25:
                    l, r, tc_used = tc[0], tc[0] + tc[1] - 1, True
        if not tc_used and l >= 0 and r > l:
            if self.bar_end_inside(row, ahk_round(r - L0), 1) or self.bar_end_inside(row, ahk_round(l - L0), -1):
                tc = self.bar_by_track_contrast(row)
                if tc and (r - l + 1) * 1.3 <= tc[1] <= W * self.max_bar_frac():
                    if tc[0] <= l + 10 and (tc[0] + tc[1] - 1) >= r - 10:
                        l, r, tc_used = tc[0], tc[0] + tc[1] - 1, True

        if l < 0 or r < 0 or r <= l or (r - l + 1) > W * self.max_bar_frac():
            self.LastBarL = self.LastBarR = -1
            self.BarLiveMiss += 1
            if self.BarLiveMiss > 12:
                self.BarLiveL = self.BarLiveR = self.BarWLive = -1
                self.BarLiveOnlyAt = 0
            return False
        self.LastBarL, self.LastBarR = (-1, -1) if tc_used else (l, r)
        self.RunLeft = l
        self.RunWidth = r - l + 1
        if not tc_used:
            self.BarColRing.append(self.RunWidth)
            if len(self.BarColRing) > 5:
                self.BarColRing.pop(0)
            self.BarColT = tc_now
        self.BarScanRow = row
        self.BarLiveMiss = 0

        pl = self.bar_pix_at(ahk_round(l - L0) + 2, row)
        pr = self.bar_pix_at(ahk_round(r - L0) - 2, row)
        cfg_ok = (pl >= 0 and l_list.hit_rgb(pl, tol)) or (pr >= 0 and r_list.hit_rgb(pr, tol))
        if cfg_ok:
            self.BarLiveOnlyAt = 0
        elif not self.BarLiveOnlyAt:
            self.BarLiveOnlyAt = tick_ms()
        elif tick_ms() - self.BarLiveOnlyAt > 6000:
            self.BarLiveL = self.BarLiveR = self.BarWLive = -1
            self.BarLiveOnlyAt = 0
            self.LastBarL = self.LastBarR = -1
            return False
        if self.BarWLive <= 0 or abs(self.RunWidth - self.BarWLive) <= self.BarWLive * 0.35:
            if pl >= 0:
                self.BarLiveL = self._bar_live_ok(pl, self.bar_pix_at(ahk_round(l - L0) - 10, row), ad_tol, self.BarLiveL)
            if pr >= 0:
                self.BarLiveR = self._bar_live_ok(pr, self.bar_pix_at(ahk_round(r - L0) + 10, row), ad_tol, self.BarLiveR)
        self.BarWLive = self.RunWidth
        return True

    # ------------------------------------------------------------------ top-level tests --

    def bar_present(self):
        """BarPresent() for the default rod family and Lines mode."""
        cfg = self.cfg
        self.BarWidthTrusted = True
        if cfg.SpecialRod == "Duskwire":
            m = self.duskwire_bar()
            if m:
                self.RunLeft, self.RunWidth = m
            return m is not None
        if cfg.SpecialRod in ("MiguRod", "Remembrance", "Verdant Oath"):
            m = (xr.migu_bar if cfg.SpecialRod == "MiguRod" else
                 xr.rem_bar if cfg.SpecialRod == "Remembrance" else xr.verdant_bar)(self)
            if m:
                self.RunLeft, self.RunWidth = m
            return m is not None
        if cfg.SpecialRod == "Castbound":
            cb = self.castbound_scan()
            if cb:
                self.RunLeft, self.RunWidth = cb[0], cb[1]
            return cb is not None
        if cfg.SpecialRod == "Milk Rod":
            mk = self.milk_scan()
            if mk:
                self.RunLeft, self.RunWidth = mk[0], mk[1]
            return mk is not None
        if cfg.SpecialRod == "Halibut Harpoon":
            hb = self.halibut_scan()
            if hb:
                self.RunLeft, self.RunWidth = hb[0], hb[1]
            return hb is not None
        if cfg.SpecialRod == "Pinions Aria":
            m = self.pinion_bar()
            if m:
                self.RunLeft, self.RunWidth = m
            return m is not None
        if cfg.SpecialRod == "Tryhard Rod":
            if tryhard_scan(self):
                self.RunLeft, self.RunWidth = self.TryBarL, self.TryBarW
                return True
            return False
        if cfg.ControlMode == "Lines":
            if self.line_scan() or (self.LineFishSeen and self.LineBarW >= 1):
                self.RunLeft, self.RunWidth = self.LineBarL, self.LineBarW
                return True
            return False
        if cfg.BarLeftColor != "" and cfg.BarRightColor != "" and self.RelLock != 1:
            if self.find_bar_by_color():
                self.RelLock = 2
                return True
            if self.RelLock == 2:
                return False
        if self.RelLock != 2:
            ok = self.find_bar_relative()
            if ok and self.RelLock == 0 and self.find_fish_relative() >= 0:
                self.RelLock = 1
            if self.RelLock == 1:
                return ok
        self.BarWidthTrusted = False
        if self.scan_row_bar(self.BarScanRow, 6):
            return True
        return self.calibrate_bar_row(6)

    def minigame_visible(self, min_run):
        """MinigameVisible()."""
        cfg = self.cfg
        if cfg.SpecialRod == "Bellona's Waraxe":
            return xr.bellona_scan(self)[0] == 2
        if cfg.SpecialRod in ("Tryhard Rod", "Pinions Aria", "Halibut Harpoon", "Duskwire", "Milk Rod", "Castbound",
                              "MiguRod", "Remembrance", "Verdant Oath"):
            return self.bar_present()
        if cfg.BarLeftColor != "" and cfg.BarRightColor != "":
            return self.find_bar_by_color()
        if not self.calibrate_bar_row(min_run) or self.BarRowAgreement < 3:
            return False
        return self.RunWidth <= self.CaptureW * self.max_bar_frac()

    def fish_line_visible(self):
        """FishLineVisible()."""
        cfg = self.cfg
        if cfg.SpecialRod == "Duskwire":
            return bool(self.duskwire_fish())
        if cfg.SpecialRod == "Bellona's Waraxe":
            st, sides = xr.bellona_scan(self)
            return any(sd and sd[2] >= 0 for sd in sides)
        if cfg.SpecialRod == "Remembrance":
            return xr.rem_scan(self) is not None
        if cfg.SpecialRod == "MiguRod":
            return xr.migu_fish(self) >= 0 and self.bar_present()
        if cfg.SpecialRod == "Verdant Oath":
            return xr.verdant_fish(self) >= 0 and xr.verdant_bar(self) is not None
        if cfg.SpecialRod == "Castbound":
            cb = self.castbound_scan()
            return bool(cb and cb[2] >= 0)
        if cfg.SpecialRod == "Milk Rod":
            mk = self.milk_scan()
            return bool(mk and mk[2] >= 0)
        if cfg.SpecialRod == "Halibut Harpoon":
            hb = self.halibut_scan()
            return bool(hb and hb[2] >= 0)
        if cfg.SpecialRod == "Pinions Aria":
            return bool(self.pinion_fish())
        if cfg.SpecialRod == "Tryhard Rod":
            return tryhard_scan(self) and self.TryFishX >= 0
        if cfg.ControlMode == "Lines":
            self.line_scan()
            return self.LineFishSeen
        f = colors.parse(cfg.FishColor)
        if f.n < 1:
            return False
        tol = cfg.FishBarColorTolerance
        H = self.CaptureH
        rows = [min(math.floor(H * (i * 2 - 1) / 14), H - 1) for i in range(1, 8)]
        row_hits = f.hits(self.cap[self._bar_row(), :self.CaptureW], tol)
        for s, e in _groups(np.flatnonzero(row_hits), 1):
            ln = e - s + 1
            if ln > 25:
                continue
            cx = s + ln // 2
            if int(f.hits(self.cap[rows, cx], tol).sum()) >= 5:
                return True
        return False

    def find_arrow_x(self):
        """FindArrowX()."""
        cfg = self.cfg
        if cfg.ArrowColor == "":
            return -1
        tol = max(8, cfg.ArrowColorTolerance)
        a = colors.parse(cfg.ArrowColor)
        if a.n < 1:
            return -1
        ax = self.color_center_x(a, tol, self._bar_row(), 0, self.CaptureW - 1)
        if ax >= 0:
            return ax
        for i in range(1, 6):
            ax = self.color_center_x(a, tol, math.floor(self.CaptureH * (i * 2 - 1) / 10), 0, self.CaptureW - 1)
            if ax >= 0:
                return ax
        return -1

    def find_color_x(self, target_hex, tol):
        """FindColorX(): note the AHK reads target_hex as BGR."""
        tb, tg, tr = (target_hex >> 16) & 0xFF, (target_hex >> 8) & 0xFF, target_hex & 0xFF
        for i in range(1, 6):
            y = min(max(math.floor(self.CaptureH * (i * 2 - 1) / 10), 0), self.CaptureH - 1)
            px = self.cap[y, :self.CaptureW, :3].astype(np.int16)
            m = (np.abs(px[:, 0] - tb) <= tol) & (np.abs(px[:, 1] - tg) <= tol) & (np.abs(px[:, 2] - tr) <= tol)
            idx = np.flatnonzero(m)
            if idx.size:
                return self.FishBarLeft + int(idx[0])
        return -1

    def find_fish_band(self, x_from, x_to, bar_known=True):
        """FindFishBand(): a 5-14px vertical band darker/brighter than both sides."""
        W, H = self.CaptureW, self.CaptureH
        ys = [min(math.floor(H * (i * 2 - 1) / 14), H - 1) for i in range(1, 8)]
        off = max(10, ahk_round(W * 0.025))
        x_from, x_to = max(x_from, off), min(x_to, W - off - 1)
        if x_from > x_to:
            return -1
        cols = self.lum[ys, :W].astype(np.float64)
        means, sds = cols.mean(axis=0), cols.std(axis=0)
        xs = np.arange(x_from, x_to + 1)
        dl, dr = means[xs] - means[xs - off], means[xs] - means[xs + off]
        ok = (sds[xs] <= 25) & (np.minimum(np.abs(dl), np.abs(dr)) >= 8) & ((dl > 0) == (dr > 0))
        best_c, best_score = -1, -1
        for s, e in _groups(xs[ok], 1):
            w = e - s + 1
            if 5 <= w <= 14:
                c = ahk_round(s + w / 2)
                pk = min(abs(means[c] - means[c - off]), abs(means[c] - means[c + off]))
                score = (100000 - abs((self.FishBarLeft + c) - self.LastFishX)) if self.LastFishX >= 0 else pk
                if score > best_score:
                    best_score, best_c = score, c
        return -1 if best_c < 0 else self.FishBarLeft + best_c

    def get_fish_pos(self):
        """GetFishPos(): may return a stale LastFishX, exactly like the original."""
        cfg = self.cfg
        if cfg.SpecialRod == "Duskwire":
            f = self.duskwire_fish()
            return f[0] if f else -1
        if cfg.SpecialRod == "Remembrance":
            rm = xr.rem_scan(self)
            return rm[2] if rm else -1
        if cfg.SpecialRod == "MiguRod":
            return xr.migu_fish(self)
        if cfg.SpecialRod == "Verdant Oath":
            return xr.verdant_fish(self)
        if cfg.SpecialRod == "Castbound":
            cb = self.castbound_scan()
            return cb[2] if cb else -1
        if cfg.SpecialRod == "Milk Rod":
            mk = self.milk_scan()
            return mk[2] if mk else -1
        if cfg.SpecialRod == "Halibut Harpoon":
            hb = self.halibut_scan()
            return hb[2] if hb else -1
        if cfg.SpecialRod == "Pinions Aria":
            f = self.pinion_fish()
            if not f:
                return -1
            ref = self.LastFishX if self.LastFishX >= 0 else f[0]
            self.LastFishX = min(f, key=lambda c: abs(c - ref))
            return self.LastFishX
        if cfg.SpecialRod == "Tryhard Rod":
            tryhard_scan(self)
            return self.TryFishX
        if cfg.ControlMode == "Lines":
            self.line_scan()
            if self.LineFishX >= 0:
                return self.LineFishX
        if self.RelLock == 1:
            rfx = self.find_fish_relative()
            if rfx >= 0:
                return rfx
        f = colors.parse(cfg.FishColor)
        tol = cfg.FishBarColorTolerance
        row = self._bar_row()
        if self.LastFishX >= 0:
            lx = ahk_round(self.LastFishX - self.FishBarLeft)
            fx = self.color_center_x(f, tol, row, lx - 55, lx + 55)
            if fx >= 0:
                self.LastFishX = fx
                return fx
        fx = self.color_center_x(f, tol, row, 0, self.CaptureW - 1)
        if fx < 0:
            for i in range(1, 4):
                fx = self.color_center_x(f, tol, math.floor(self.CaptureH * (i * 2 - 1) / 6), 0, self.CaptureW - 1)
                if fx >= 0:
                    break
        if fx < 0:
            fx = self.find_fish_band(0, self.CaptureW - 1, True)
        if fx >= 0:
            self.LastFishX = fx
            return fx
        return self.LastFishX

    # --------------------------------------------------------------------- Lines mode --

    def darkheart_fish(self):
        """Darkheart fish from the rows just above and below the bar: there the scene is near
        black and the fish capsule is the only thing, two light outline lines ~7/1041 of the window
        width apart (the bar's arrows don't reach these rows). -> client x or -1."""
        e, CH, W = self.edge, self.CaptureH, self.CaptureW
        if e is None or W < 20:
            return -1
        bands = [e[3:15, :W, :3], e[18 + CH + 3:18 + CH + 16, :W, :3]]
        fw = max(4.0, self.WindowWidth * 7 / 1041)
        found = []
        for band in bands:
            if band.shape[0] < 3:
                continue
            lum = np.median(band.astype(np.int16).sum(axis=2) / 3, axis=0)
            k = 3
            x = np.arange(k, W - k)
            # an outline line: bright, and well above at least one side (the capsule's dark inside)
            peak = (lum[x] >= 45) & (np.maximum(lum[x] - lum[x - k], lum[x] - lum[x + k]) >= 25)
            cols = [(a + b) / 2 for a, b in _groups(x[peak], 1)]
            pairs = []
            for i in range(len(cols) - 1):
                for j in range(i + 1, min(len(cols), i + 3)):  # skip a neighbouring arrow line
                    a, b = cols[i], cols[j]
                    if not (0.5 * fw <= b - a <= 2.2 * fw):
                        continue
                    inner = lum[int(a) + 2:int(b) - 1]
                    pk = min(lum[max(0, int(a) - 1):int(a) + 2].max(), lum[max(0, int(b) - 1):int(b) + 2].max())
                    if inner.size and np.median(inner) <= 35 and np.median(inner) <= pk - 30:
                        pairs.append((a + b) / 2)  # two light lines with the dark capsule between
            found.append(pairs)
        above, below = (found + [[], []])[:2]
        both = [a for a in above if any(abs(a - b) <= 4 for b in below)]
        pick = both or (above if len(above) == 1 else []) or (below if len(below) == 1 else [])
        if not pick:
            return -1
        if self.LineFishX >= 0:
            pick = sorted(pick, key=lambda c: abs(self.FishBarLeft + c - self.LineFishX))
        return self.FishBarLeft + pick[0]

    def requiem_fish(self):
        """Requiem fish from the rows just above and below the track: the fish line (dark teal,
        #13362B at the top to #21634F at the bottom) sticks out of the track there; the black
        arrows on the bar don't. -> client x or -1."""
        e, CH, W = self.edge, self.CaptureH, self.CaptureW
        if e is None or W < 20:
            return -1
        fw = max(4.0, self.WindowWidth * 0.0042)  # ~8 px of an 805 px track in the wiki image
        found = []
        for band in (e[2:14, :W, :3], e[18 + CH + 4:18 + CH + 18, :W, :3]):
            if band.shape[0] < 3:
                found.append([])
                continue
            m = np.median(band.astype(np.int16), axis=0)  # BGR per column
            B, G, R = m[:, 0], m[:, 1], m[:, 2]
            k = max(3, int(round(fw)))
            x = np.arange(k, W - k)
            teal = (G[x] - R[x] >= 20) & (G[x] >= 35) & (G[x] >= B[x] - 5)
            stands = (G[x] - G[x - k] >= 15) & (G[x] - G[x + k] >= 15)
            hits = []
            for a, b in _groups(x[teal & stands], 2):
                if b - a + 1 <= 2.5 * fw:
                    hits.append((a + b) / 2)
            found.append(hits)
        above, below = found
        both = [a for a in above if any(abs(a - b) <= 5 for b in below)]
        pick = both or (above if len(above) == 1 else []) or (below if len(below) == 1 else [])
        if not pick:
            return -1
        if self.LineFishX >= 0:
            pick = sorted(pick, key=lambda c: abs(self.FishBarLeft + c - self.LineFishX))
        return self.FishBarLeft + pick[0]

    def frame_is_dark(self):
        """FrameIsDark(): >= 85% of sampled pixels below luminance 40."""
        s = self.lum[0:self.CaptureH:2, 0:self.CaptureW:4]
        if s.size < 1:
            return False
        return (int((s < 40).sum()) * 100 // s.size) >= 85

    def line_hits(self):
        """LineHitsAhk(): per column, how many sampled rows have a sharp brightness edge there.
        With enhanced detection the edges are read from the denoised median row instead."""
        if getattr(self.cfg, "EnhancedDetection", False):
            self._prep()
            rows = len(range(0, self.CaptureH, 3))
            hits = np.zeros(self.CaptureW, dtype=np.int32)
            hits[1:] = (np.abs(np.diff(self.med.sum(axis=1))) > 54) * rows
            return hits, rows
        px = self.cap[0:self.CaptureH:3, :self.CaptureW, :3].astype(np.int16)
        s = px.sum(axis=2)
        hits = np.zeros(self.CaptureW, dtype=np.int32)
        hits[1:] = (np.abs(np.diff(s, axis=1)) > 54).sum(axis=0)
        return hits, s.shape[0]

    def col_spread(self, x0, x1, fish_x):
        """ColSpread(): colour variety of the columns in [x0, x1) away from the fish."""
        x0, x1 = max(0, int(x0)), min(self.CaptureW, int(x1))
        H = self.CaptureH
        ya, yb = (H // 3, H) if H < 22 else (8, 22)
        acc = []
        for x in range(x0, x1, 2):
            if abs(x - fish_x) > 14:
                acc.append(self.cap[ya:yb:2, x, :3].astype(np.int64).sum(axis=0))
        if len(acc) < 10:
            return -1
        a = np.array(acc)
        return float((a.max(axis=0) - a.min(axis=0)).sum()) / 7

    def line_scan(self):
        """LineScan(): bar and fish from the thin vertical edge lines (Lines control mode)."""
        if self.LineScanned:
            return self.LineFound
        self.LineScanned = True
        if self.cfg.SpecialRod == "Darkheart":
            if self.frame_is_dark():
                self.DarkHoldN += 1
                if self.DarkHoldN <= 45 and self.LineBarW >= 1:
                    if not self.DarkFlashing:
                        self.DarkAcc = 0
                    self.DarkFlashing = True
                    return self.LineFound
            else:
                self.DarkHoldN = 0
                self.DarkFlashing = False
        self.LineFound = self.LineFishSeen = False
        self.LineFishX = -1
        W = self.CaptureW
        hits, rows = self.line_hits()
        need = max(2, ahk_round(rows * 0.5))
        lst = [(s + e) // 2 for s, e in _groups(np.flatnonzero(hits[1:] >= need) + 1, 3)]
        self.LineList = lst

        best_gap, fi = 999, -1
        for i in range(len(lst) - 1):
            gap = lst[i + 1] - lst[i]
            if 4 <= gap <= 20 and gap < best_gap:
                best_gap, fi = gap, i
        rod = self.cfg.SpecialRod
        dfx = self.darkheart_fish() if rod == "Darkheart" else (self.requiem_fish() if rod == "Requiem" else -1)
        if dfx >= 0:
            # Darkheart's and Requiem's bars have arrows whose edges look like a fish outline (and sit
            # closer together than the real one): take the pair where the fish really is
            rel = dfx - self.FishBarLeft
            near = [i for i in range(len(lst) - 1)
                    if 4 <= lst[i + 1] - lst[i] <= 24 and abs((lst[i] + lst[i + 1]) / 2 - rel) <= 10]
            if near:
                fi = min(near, key=lambda i: abs((lst[i] + lst[i + 1]) / 2 - rel))
            else:
                # no edge pair there in the strip: use the fish from above/below the bar, and
                # keep its lines out of the bar's edge list
                self.LineFishX = dfx
                self.LineFishSeen = True
                lst = [x for x in lst if abs(x - rel) > 12]
                self.LineList = lst
                fi = -2
        if fi == -1:
            self.LineBarAge += 1
            return False
        fcx = (lst[fi] + lst[fi + 1]) / 2 if fi >= 0 else dfx - self.FishBarLeft
        self.LineFishX = self.FishBarLeft + fcx
        self.LineFishSeen = True
        others = [v for i, v in enumerate(lst) if i not in (fi, fi + 1)] if fi >= 0 else list(lst)

        if len(others) >= 2:
            exp_w = self.LineBarW if self.LineBarW >= 40 else 0
            lo = hi = -1
            best_score = 999999
            # The AHK outer loop stops at the first left edge that pairs with anything.
            for i in range(len(others) - 1):
                if lo >= 0:
                    break
                for j in range(i + 1, len(others)):
                    sep = others[j] - others[i]
                    if sep >= 40:
                        score = abs(sep - exp_w) if exp_w > 0 else abs(sep - 200)
                        if score < best_score:
                            best_score, lo, hi = score, others[i], others[j]
            if lo >= 0:
                self.LineBarL = self.FishBarLeft + lo
                self.LineBarW = hi - lo + 1
                self.LineBarAge = 0
            else:
                self.LineBarAge += 1
        elif len(others) == 1:
            e = others[0]
            side = ""
            ext = self.LineBarW if self.LineBarW >= 40 else 200
            if self.LineBarW >= 40:
                hl, hr = e - self.LineBarW + 1, e + self.LineBarW - 1
                ok_l, ok_r = hl >= -12, hr <= W + 11
                if ok_l and ok_r:
                    if self.LineBarAge <= 3:
                        prev_l = self.LineBarL - self.FishBarLeft
                        side = "L" if abs(hl - prev_l) <= abs(e - prev_l) else "R"
                    elif abs(hl - fcx) <= 14 or hl <= 2:
                        side = "L"
                    elif abs(hr - fcx) <= 14 or hr >= W - 3:
                        side = "R"
                elif ok_l:
                    side = "L"
                elif ok_r:
                    side = "R"
            if side == "":
                sp_l = self.col_spread(e - 120, e - 6, fcx)
                sp_r = self.col_spread(e + 6, e + 120, fcx)
                if sp_l > sp_r and sp_l > 0:
                    side = "L"
                elif sp_r > 0:
                    side = "R"
            if side == "L":
                bl = max(0, e - ext + 1)
                self.LineBarL, self.LineBarW, self.LineBarAge = self.FishBarLeft + bl, e - bl + 1, 0
            elif side == "R":
                br = min(W - 1, e + ext - 1)
                self.LineBarL, self.LineBarW, self.LineBarAge = self.FishBarLeft + e, br - e + 1, 0
            else:
                self.LineBarAge += 1
        else:
            self.LineBarAge += 1

        if self.LineBarW < 1 or self.LineBarAge > 12:
            return False
        self.LineFound = True
        return True

    # ------------------------------------------------------------- enhanced detection --
    # The bar and the fish line are full-height vertical shapes, so the median of every column
    # over all bar rows is a near noise-free 1-D picture of the minigame: pixel noise, sparkles,
    # particles and short decoys vanish, and the colour matching can then tolerate the measured
    # noise and brightness flicker instead of demanding +-3 on a single raw row.

    def frame_changed(self):
        """False when the game has not drawn a new frame since the last capture."""
        cur = self.cap[:self.CaptureH, :self.CaptureW]
        prev, self._prev_cap = self._prev_cap, cur
        return prev is None or prev.shape != cur.shape or not np.array_equal(prev, cur)

    def _prep(self):
        if self._med_src is self.edge:
            return
        self._med_src = self.edge
        H, W = self.CaptureH, self.CaptureW
        self.med = np.median(self.cap[:H, :W, :3], axis=0)
        self.med_lum = self.med.sum(axis=1) / 3
        d = np.abs(np.diff(self.lum[:H, :W], axis=0))
        # robust per-pixel noise sigma, then the (much smaller) noise left in a column median
        sigma = 1.4826 * float(np.median(d)) / 1.4142 if d.size else 0.0
        self.noise = sigma
        self.med_noise = 1.25 * sigma / math.sqrt(max(1, H))

    def _med_hits(self, o, tol):
        """Per-column colour match on the median row, with slack for noise and brightness flicker."""
        if o.n < 1:
            return np.zeros(self.CaptureW, dtype=bool)
        slack = tol + getattr(self.cfg, "ColorSlack", 6) + 3 * self.med_noise
        m = self.med[:, None, :]
        t = np.stack([o.b, o.g, o.r], axis=1)[None, :, :].astype(np.float64)
        return (np.abs(m - t) <= slack + 0.08 * t).all(axis=2).any(axis=1)

    def fish_candidates(self):
        """-> (colour candidates, shape candidates) as client X positions.
        Shape = a thin line that differs from both sides, whatever its colour."""
        self._prep()
        W, L0 = self.CaptureW, self.FishBarLeft
        f = colors.parse(self.cfg.FishColor)
        by_colour = [L0 + (s + e) / 2 for s, e in _groups(np.flatnonzero(self._med_hits(f, self.cfg.FishBarColorTolerance)), 2)
                     if e - s + 1 <= 25]
        off = 6
        by_shape = []
        if W > 2 * off + 2:
            lm = self.med_lum
            x = np.arange(off, W - off)
            dl, dr = lm[x] - lm[x - off], lm[x] - lm[x + off]
            thr = max(18.0, 5 * self.med_noise)
            m = np.minimum(np.abs(dl), np.abs(dr))
            # both sides must look alike (a line on the bar or on the track), which rules out the
            # highlight band at a bar end: bright bar on one side, dark track on the other
            ok = (np.sign(dl) == np.sign(dr)) & (m >= thr) & (np.abs(lm[x - off] - lm[x + off]) < 0.5 * m)
            by_shape = [L0 + (s + e) / 2 for s, e in _groups(x[ok], 1) if e - s + 1 <= 14]
        return by_colour, by_shape

    def stripe_candidates(self, x0=0, x1=None, darker=True, sticks_out=False):
        """Colour-independent fish marker: a vertical stripe whose colour differs from both sides
        (any channel, so red-on-red works), with matching sides. Width scales with the strip.
        darker=True keeps only stripes darker than their surroundings (skips the bar's light arrows).
        Returns client X positions, optionally limited to columns [x0, x1]."""
        self._prep()
        W, L0 = self.CaptureW, self.FishBarLeft
        off = max(6, ahk_round(self.WindowWidth * 0.008))  # ~2 % of the normal strip, whatever its width
        if W <= 2 * off + 2:
            return []
        m = self.med
        x = np.arange(off, W - off)
        dl, dr = m[x] - m[x - off], m[x] - m[x + off]
        same = ((dl < 0) & (dr < 0)) if darker else (np.sign(dl) == np.sign(dr))
        both = np.where(same, np.minimum(np.abs(dl), np.abs(dr)), 0).max(axis=1)
        alike = np.abs(m[x - off] - m[x + off]).max(axis=1)
        ok = (both >= max(15.0, 5 * self.med_noise)) & (alike < 0.5 * both)
        out = []
        for s, e in _groups(x[ok], 1):
            if e - s + 1 <= max(14, 2 * off):
                c = (s + e) / 2
                if x1 is None or x0 <= c <= x1:
                    out.append(L0 + c)
        if sticks_out and out:
            # Tryhard marker: always reddish (bright bar #610102, dark bar #441618, track #390B0D),
            # unlike dark poles or shadows seen through the track. Markers that also poke out above
            # the track (where the fish icon sits) are listed first.
            above = np.median(self.edge[0:9, :W, :3].astype(np.float64), axis=0)
            first, rest = [], []
            for cx in out:
                c = int(round(cx - L0))
                if not self.marker_red(c):
                    continue
                a, b = max(0, c - off), min(W - 1, c + off)
                d1, d2 = above[c] - above[a], above[c] - above[b]
                pokes = (np.where((d1 < 0) & (d2 < 0), np.minimum(-d1, -d2), 0)).max() >= 12
                (first if pokes else rest).append(cx)
            out = first + rest
        return out

    # ------------------------------------------------------------------------ Duskwire --

    DUSK_BAR_FRAC = 77 / 775  # bar width / track width (control is capped at -0.15 by the game)

    def duskwire_fish(self):
        """Duskwire fish: a pure white line (#FFFFFF) on the near-black track. -> [client x]."""
        self._prep()
        lum = self.med.sum(axis=1) / 3
        out = []
        for a, b in _groups(np.flatnonzero(lum >= 200), 2):
            if b - a + 1 <= max(4, self.WindowWidth * 0.012):
                out.append(self.FishBarLeft + (a + b) / 2)
        return out

    def duskwire_bar(self):
        """Duskwire bar: a bright left edge line, then a grey gradient that fades into the black
        track (its right end can't be seen), so the width comes from its fixed share of the track.
        -> (left, width) or None."""
        self._prep()
        W = self.CaptureW
        lum = self.med.sum(axis=1) / 3
        if W < 40 or np.median(lum) > 30:  # the track is near black; anything else: no minigame
            return None
        fish = [int(round(f - self.FishBarLeft)) for f in self.duskwire_fish()]
        bw = self.DUSK_BAR_FRAC * W
        best = None
        for x in range(2, W - 6):
            if any(abs(x - f) <= 8 for f in fish):
                continue
            if lum[x] >= 40 and lum[x - 2] <= 15:
                # then it must fade: brighter just after the edge than a third of the way in
                seg = [lum[i] for i in range(x + 2, min(W, x + int(bw * 0.4))) if all(abs(i - f) > 6 for f in fish)]
                if len(seg) >= 4 and seg[0] >= 12 and seg[0] > seg[-1] + 8:
                    score = lum[x]
                    if best is None or score > best[1]:
                        best = (x, score)
        if best is None:
            # the white fish can cover the bright left edge: then the fade starts right after the
            # fish, with plain dark track just before it
            fw = max(4.0, self.WindowWidth * 0.0045)
            for f in fish:
                a, b = int(f - fw / 2) - 3, int(f + fw / 2) + 3
                if a < 1 or b + 8 >= W:
                    continue
                after = lum[b:min(W, b + int(bw * 0.4))]
                if lum[a] <= 15 and after.size >= 4 and after[0] >= 25 and after[0] > after[-1] + 8:
                    best = (max(0, a + 2), 0)
                    break
        if best is None:
            return None
        left = best[0]
        return self.FishBarLeft + left, min(bw, W - left)

    # ----------------------------------------------------------------------- Castbound --
    # Port of DeepFish's CastboundScan(): a rainbow bar on a purple track, the fish is a deep
    # violet sword marker (#5522A3) standing on the bar.

    def castbound_scan(self):
        """-> (bar left, bar width, fish x or -1) in client px when the minigame shows, else None.
        Also keeps CastStatic: bar and sword unchanged for 0.25 s (the frozen start)."""
        if getattr(self, "_cast_src", None) is self.edge:
            return self._cast_res
        self._cast_src = self.edge
        self._cast_res = None
        H, W, L0 = self.CaptureH, self.CaptureW, self.FishBarLeft
        if W < 80 or H < 6:
            return None
        px = self.cap[:H, :W, :3].astype(np.int16)  # BGR
        b, g, r = px[..., 0], px[..., 1], px[..., 2]
        sm = b + g + r
        trk = ((b - g) > 20) & ((r - g) > 5) & (sm >= 180) & (sm <= 340)
        sw = (g < 90) & (b > 130) & ((b - g) > 80) & (r < 160)
        # the sword when it burns (fire effect): the same deep violet, darker and redder
        sw |= (g < 45) & (b > 60) & ((b - g) > 40) & ((r - g) > 30) & (r < 140)
        mid = H // 2
        t_idx = np.flatnonzero(trk[mid])
        if t_idx.size < W * 0.10 or (t_idx[-1] - t_idx[0] + 1) < W * 0.45:
            return None
        bar_l, bar_w = -1, 0
        rows = [H // 3, H // 2, (H * 2) // 3]
        hit = ((~trk[rows]) & (~sw[rows]) & (sm[rows] >= 110)).sum(axis=0) >= 2
        gap_max = max(30, int(round(W * 0.035)))
        # a dark block that moves across the minigame can cover part of the bar: dark columns
        # don't split the bar (the original split it there and kept only the longer piece)
        dark = (sm[rows] < 110).sum(axis=0) >= 2
        best = None
        for a, b2 in _groups(np.flatnonzero(hit | dark), gap_max + 1):
            hs = np.flatnonzero(hit[a:b2 + 1])
            if hs.size == 0:
                continue
            a2, b3 = a + int(hs[0]), a + int(hs[-1])
            if best is None or b3 - a2 > best[1] - best[0]:
                best = (a2, b3)
        if best is not None:
            ln = best[1] - best[0] + 1
            if 24 <= ln <= W * 0.85:
                bar_l, bar_w = best[0], ln
        if bar_w <= 0:
            # fallback: the gap the bar leaves in the purple track
            t_gap = max(10, int(round(W * 0.02)))
            runs = _groups(np.flatnonzero(~trk[mid]), t_gap + 1)
            best = max(runs, key=lambda ab: ab[1] - ab[0], default=None)
            if best is not None:
                ln = best[1] - best[0] + 1
                if t_idx.size >= W * 0.25 and W * 0.05 <= ln <= W * 0.9:
                    bar_l, bar_w = best[0], ln
        fish = -1
        srows = [H // 6, H // 2, (H * 5) // 6]
        shit = sw[srows].sum(axis=0) >= 2
        best = max(_groups(np.flatnonzero(shit), 7), key=lambda ab: ab[1] - ab[0], default=None)
        if best is not None and best[1] - best[0] + 1 >= 6:
            fish = (best[0] + best[1]) // 2
        res = (L0 + bar_l, bar_w, L0 + fish if fish >= 0 else -1) if bar_w > 0 else None
        key = res and (round(res[0]), res[1], res[2])
        t = time.perf_counter()
        if key and key == getattr(self, "_cast_prev", None):
            if not self._cast_same_t:
                self._cast_same_t = t
        else:
            self._cast_same_t = 0.0
        self._cast_prev = key
        self.CastStatic = bool(self._cast_same_t and t - self._cast_same_t >= 0.25)
        self._cast_res = res
        return res

    def castbound_reset(self):
        self._cast_prev, self._cast_same_t, self.CastStatic = None, 0.0, False

    # ------------------------------------------------------------------------ Milk Rod --
    # Measured from a real 1918 px recording: purple track, the bar is a white spoon (bowl on the
    # left, a diamond tip on the right) with white "PURPLE WAS HERE" text scrolling on the track
    # behind it, so the track rows can't tell bar from text. Below the track only two light
    # things stick out: the spoon's bowl (~51 px wide, its left edge 40 px right of the spoon's
    # left end) and the fish line's stub (~8 px wide).
    MILK_BAR_FRAC = 462 / 761      # spoon length / track width
    MILK_BOWL_OFF = 40 / 761       # spoon left end -> left edge of the bowl
    MILK_BOWL_W = 51 / 761

    def milk_scan(self):
        """-> (bar left, bar width, fish x or -1) in client px, or None when it isn't showing."""
        if getattr(self, "_milk_src", None) is self.edge:
            return self._milk_res
        self._milk_src = self.edge
        self._milk_res = None
        H, W, L0 = self.CaptureH, self.CaptureW, self.FishBarLeft
        if W < 60 or H < 6:
            return None
        trk = self.cap[:H, :W, :3].astype(np.int16)  # BGR
        purple = (trk[..., 0] > 120) & (trk[..., 1] < 90) & (trk[..., 2] > 70)
        if purple.mean() < 0.15:
            return None
        r0 = H + max(1, int(round(H * 0.07)))
        r1 = min(self.cap.shape[0], H + max(4, int(round(H * 0.48))), H + 19)
        if r1 - r0 < 3:
            return None
        below = self.cap[r0:r1, :W, :3].min(axis=2) > 170
        light = below.mean(axis=0) > 0.5
        k = W / 761.0
        bowl_w = self.MILK_BOWL_W * W
        bowls, fish = [], []
        for a, b in _groups(np.flatnonzero(light), 2):
            w = b - a + 1
            if 0.75 * bowl_w <= w <= 1.15 * bowl_w:
                bowls.append((a, b))
            elif 3 * k <= w <= 15 * k:
                fish.append((a + b) / 2)
            elif 1.15 * bowl_w < w <= bowl_w + 18 * k:
                # the fish stub touching the bowl: one end is the bowl, the other the fish
                prev = getattr(self, "_milk_bowl", None)
                left_bowl = (a, a + bowl_w)
                right_bowl = (b - bowl_w, b)
                if prev is not None and abs(right_bowl[0] - prev) < abs(left_bowl[0] - prev):
                    bowls.append((int(right_bowl[0]), b))
                    fish.append(a + 3 * k)
                else:
                    bowls.append((a, int(left_bowl[1])))
                    fish.append(b - 3 * k)
        if not bowls:
            return None
        prev = getattr(self, "_milk_bowl", None)
        a, b = min(bowls, key=lambda ab: abs(ab[0] - prev)) if prev is not None else bowls[0]
        self._milk_bowl = a
        left = a - self.MILK_BOWL_OFF * W
        bw = self.MILK_BAR_FRAC * W
        fx = -1
        if fish:
            ref = left + bw / 2
            fx = L0 + min(fish, key=lambda f: abs(f - ref))
        self._milk_res = (L0 + left, bw, fx)
        return self._milk_res

    # ----------------------------------------------------------------- Halibut Harpoon --

    def halibut_scan(self):
        """HalibutBarScan / HalibutBarRows: purple bar (#5348A0) on a dark-blue track (#2A2675),
        fish = the narrow dark-grey harpoon line. -> (bar left, bar width, fish x or -1) or None."""
        H, W, L0 = self.CaptureH, self.CaptureW, self.FishBarLeft
        if W < 40 or H < 8:
            return None
        rows = [math.floor(H * f) for f in (0.28, 0.38, 0.78, 0.88)]
        px = self.cap[rows, :W, :3].astype(np.int16)  # BGR
        b, g, r = px[..., 0], px[..., 1], px[..., 2]
        bar = ((np.abs(r - 0x53) <= 12) & (np.abs(g - 0x48) <= 12) & (np.abs(b - 0xA0) <= 14)).sum(axis=0)
        trk = ((np.abs(r - 0x2A) <= 12) & (np.abs(g - 0x26) <= 12) & (np.abs(b - 0x75) <= 14)).sum()
        mx, mn = px.max(axis=2), px.min(axis=2)
        dark = ((mx < 60) & (mx - mn <= 10)).sum(axis=0)
        if trk < W * 0.6:
            return None
        gap = max(12, ahk_round(W * 0.03))
        best = _longest(_groups(np.flatnonzero(bar >= 2), gap))
        if best is None:
            return None
        blen = best[1] - best[0] + 1
        if blen < W * 0.08 or blen > W * 0.85:
            return None
        fish, best_hits = -1, 0
        max_fw = max(12, ahk_round(W * 0.02))
        for s_, e_ in _groups(np.flatnonzero(dark >= 2), 1):
            hits = int(dark[s_:e_ + 1].sum())
            if e_ - s_ + 1 <= max_fw and hits > best_hits:
                best_hits, fish = hits, L0 + (s_ + e_) / 2
        return L0 + best[0], blen, fish

    def halibut_circle(self):
        """HalibutFindCircle: the blue "!" circle just above the bar -> client x or -1."""
        buf, top = self._full_rows()
        WH, W, L0 = self.WindowHeight, self.CaptureW, self.FishBarLeft
        nh = ahk_round(WH * 0.075)
        y0 = max(0, top - nh)
        reg = buf[y0:top, :W, :3].astype(np.int16)
        nh = reg.shape[0]
        if nh < 20 or W < 20:
            return -1
        b, g, r = reg[..., 0], reg[..., 1], reg[..., 2]
        blue = (b >= 90) & (b - r >= 45) & (b - g >= 45) & (r <= 90) & (g <= 90)
        D = WH * 0.040
        for s_, e_ in _groups(np.flatnonzero(blue.any(axis=0)), max(1, ahk_round(D * 0.3))):
            if not (D * 0.35 <= e_ - s_ + 1 <= D * 1.5):
                continue
            x0, x1 = max(0, s_ - ahk_round(D * 0.3)), min(W - 1, e_ + ahk_round(D * 0.3))
            ys, xs = np.nonzero(blue[:, x0:x1 + 1])
            if ys.size < 16:
                continue
            w = xs.max() - xs.min() + 1
            h = ys.max() - ys.min() + 1
            if not (D * 0.45 <= w <= D * 1.4 and D * 0.45 <= h <= D * 1.4):
                continue
            if abs(w - h) > 0.3 * max(w, h) or ys.size / (0.7854 * w * h) < 0.6:
                continue
            cy = (ys.min() + ys.max()) / 2
            if cy < nh * 0.3 or cy > nh * 0.8 or ys.max() >= nh - 3:
                continue
            return L0 + x0 + (xs.min() + xs.max()) / 2
        return -1

    # ------------------------------------------------------------------- Pinion's Aria --

    def _full_rows(self):
        """(buffer with any extra rows above, row index of the strip's top in it)."""
        if self.top_full is not None:
            return self.top_full, 18 + self.ExtraTop
        return self.edge, 18

    def pinion_fish(self):
        """Pinion's Aria fish: a narrow line that is cyan (#55FBF8) where it starts just above the
        bar and magenta (#C37DF4) where it ends just below it (measured on real frames)."""
        buf, top = self._full_rows()
        H, W, L0 = self.WindowHeight, self.CaptureW, self.FishBarLeft
        a = buf[:, :W, :3].astype(np.int16)  # BGR
        up = a[max(0, top - ahk_round(H * 0.020)):top + ahk_round(H * 0.005)]
        dn = a[top + ahk_round(H * 0.020):top + ahk_round(H * 0.045)]
        if up.shape[0] < 2 or dn.shape[0] < 2:
            return []
        cyan = ((up[..., 1] - up[..., 2] >= 80) & (up[..., 0] >= 200)).sum(axis=0)
        mag = ((dn[..., 2] - dn[..., 1] >= 55) & (dn[..., 0] >= 220) & (dn[..., 2] >= 160)).sum(axis=0)
        both = (cyan >= 2) & (mag >= 2)
        ok = both if both.any() else ((cyan >= 3) | (mag >= 3))
        out = []
        for s_, e_ in _groups(np.flatnonzero(ok), 2):
            if e_ - s_ + 1 <= max(4, self.WindowWidth * 0.012):
                out.append(L0 + (s_ + e_) / 2)
        return out

    def pinion_bar(self):
        """Pinion's Aria bar -> (left, width) or None. Bright lilac with the fish inside, dim pink
        outside; always with a light-cyan rim just under it, which the pale track never has. Its
        width changes during the fight, so no width check against earlier frames."""
        buf, top = self._full_rows()
        H, W, L0 = self.WindowHeight, self.CaptureW, self.FishBarLeft
        CH = self.CaptureH
        a = buf[:, :W, :3].astype(np.int16)
        strip = a[top:top + CH]
        if strip.shape[0] < 2:
            return None
        med = np.median(strip, axis=0)
        Bc = med[:, 0]
        lum = med.sum(axis=1) / 3
        if (lum >= 130).mean() < 0.6:  # the pale track isn't there: no minigame
            return None
        bot = top + CH - 1
        rim = a[bot + max(1, ahk_round(H * 0.002)):bot + max(4, ahk_round(H * 0.016)) + 1]
        rimc = ((rim[..., 1] >= 215) & (rim[..., 0] >= 225) & (rim[..., 1] - rim[..., 2] >= 35)).any(axis=0)
        mask = rimc | (np.abs(Bc - np.median(Bc)) >= 22)
        for fx in self.pinion_fish():  # the glowing fish line isn't part of the bar
            c = int(round(fx - L0))
            mask[max(0, c - 5):c + 6] = False
        best = _longest(_groups(np.flatnonzero(mask), 12))
        if best is None or best[1] - best[0] + 1 < self.WindowWidth * 0.04:
            return None
        return L0 + best[0], best[1] - best[0] + 1

    def marker_band_candidates(self):
        """Tryhard fish from the band above the track, where the stripe shows over the scenery at
        full strength: a narrow dark-red column, different from both sides, that also looks like the
        marker inside the track. None when the band wasn't grabbed (other rods, tests)."""
        if self.top_full is None:
            return None
        a, b = self.band_rows
        W, L0 = self.CaptureW, self.FishBarLeft
        band = self.top_full[a:b, :W, :3].astype(np.int16)
        if band.shape[0] < 2 or W < 20:
            return []
        B, G, R = band[..., 0], band[..., 1], band[..., 2]
        # real stripe above the track: (62,10,13) over dark water, (88,36,39) over snow - always
        # dark red, never bright, and darker than the scenery on both sides
        like = (R - np.maximum(G, B) >= 18) & (G <= 55) & (R <= 105)
        frac = like.mean(axis=0)
        mb = np.median(band, axis=0)
        lum = mb.sum(axis=1)
        sw = max(3.0, self.WindowWidth * 11 / 1041)  # stripe width on real frames
        off = max(4, ahk_round(sw * 1.2))
        x = np.arange(off, W - off)
        dl = np.abs(mb[x] - mb[x - off]).sum(axis=1)
        dr = np.abs(mb[x] - mb[x + off]).sum(axis=1)
        darker = (lum[x] <= lum[x - off] - 24) & (lum[x] <= lum[x + off] - 24)
        ok = (frac[x] >= 0.5) & (dl >= 30) & (dr >= 30) & darker
        self._prep()
        out = []
        for s, e in _groups(x[ok], 2):
            if not (max(2, 0.3 * sw) <= e - s + 1 <= 2.2 * sw):
                continue
            c = int(round((s + e) / 2))
            bb, gg, rr = self.med[c]
            if not (rr - max(gg, bb) >= 12 and gg <= 60):
                continue
            # the real stripe is solid, so it also stands out inside the see-through track; scenery
            # seen through the track is faded to a fraction and hardly does
            a2, b2 = max(0, c - off), min(W - 1, c + off)
            cl = np.abs(self.med[c] - self.med[a2]).sum()
            cr = np.abs(self.med[c] - self.med[b2]).sum()
            if cl >= 20 and cr >= 20:
                out.append(L0 + c)
        return out

    def marker_red(self, c):
        """Tryhard marker colour on the denoised strip: dark red (#5F0102, #441618, #390B0D...)."""
        if self.med is None or not 0 <= c < self.CaptureW:
            return False
        b, g, r = self.med[c]
        return r - max(g, b) >= 10 and g < 45 and b < 45

    def tryhard_denoised_bar(self):
        """The Tryhard bar logic run on the denoised strip -> (left, width) or None."""
        import copy
        self._prep()
        H, W = self.CaptureH, self.CaptureW
        d = copy.copy(self)
        cap = self.cap.copy()
        cap[:H, :W, :3] = np.clip(np.round(self.med), 0, 255).astype(np.uint8)[None, :, :]
        d.cap, d.TryScanned = cap, False
        return (d.TryBarL, d.TryBarW) if tryhard_scan(d) else None

    def bar_measure(self):
        """Bar on the median row -> (left, width) or None. Colour ends first, then brightness."""
        self._prep()
        cfg, W, L0 = self.cfg, self.CaptureW, self.FishBarLeft
        lm = self.med_lum
        if cfg.BarLeftColor != "" and cfg.BarRightColor != "":
            hl = np.flatnonzero(self._med_hits(colors.parse(cfg.BarLeftColor), cfg.BarColorTolerance))
            hr = np.flatnonzero(self._med_hits(colors.parse(cfg.BarRightColor), cfg.BarColorTolerance))
            if hl.size and hr.size:
                l, r = int(hl[0]), int(hr[-1])
                if r > l + 4 and r - l + 1 <= W * self.max_bar_frac():
                    inside = lm[l:r + 1]
                    outside = np.concatenate((lm[:l], lm[r + 1:]))
                    base = float(np.median(outside)) if outside.size else 0.0
                    if (inside > base + 30).mean() >= 0.6:
                        return L0 + l, r - l + 1
        mn, mx = float(lm.min()), float(lm.max())
        if mx - mn < 40:
            return None
        best = _longest(_groups(np.flatnonzero(lm > mn + (mx - mn) * 0.55), 31))
        if best is None or best[1] - best[0] + 1 < 8 or best[1] - best[0] + 1 > W * 0.75:
            return None
        return L0 + best[0], best[1] - best[0] + 1

    # ------------------------------------------------------------------- other regions --

    def green_corner_present(self, origin, ww, wh):
        """GreenCornerPresent(): the green 'caught' badge in the bottom-left corner."""
        gw, gh = max(8, ahk_round(ww * 0.045)), max(8, ahk_round(wh * 0.10))
        img = capture.grab(origin[0], origin[1] + ahk_round(wh * 0.90), gw, gh)[::3, ::3]
        g, r, b = img[..., 1], img[..., 2], img[..., 0]
        m = (g >= 240) & (r >= 140) & (r <= 170) & (b >= 140) & (b <= 170)
        return int(m.sum()) >= 3
