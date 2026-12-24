"""Perfect cast: find the green marker on the cast power bar, follow the white fill, and let go
of the mouse right as the fill reaches the marker (PerfectCastRelease / PerfectAcquireGreen /
PerfectTrackFrame and the pixel finder behind them)."""
import math

import numpy as np

from . import capture, colors
from .util import ahk_round, now, precise_sleep


def pc_hits(px, rgb, tol, mode):
    """PcFindPixAhk() as a mask. mode 1 also accepts any clearly-green pixel, mode 2 any near-white."""
    b = px[..., 0].astype(np.int16)
    g = px[..., 1].astype(np.int16)
    r = px[..., 2].astype(np.int16)
    tr, tg, tb = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    hit = (np.abs(b - tb) <= tol) & (np.abs(g - tg) <= tol) & (np.abs(r - tr) <= tol)
    if mode == 1:
        hit |= (g > 80) & (g - r > 22) & (g - b > 22)
    elif mode == 2:
        mx = np.maximum(np.maximum(r, g), b)
        mn = np.minimum(np.minimum(r, g), b)
        hit |= (r > 200) & (g > 200) & (b > 200) & (mx - mn < 32)
    return hit


def row_run(mask_row):
    """PcRowRun(): longest run of hits, bridging gaps of up to two pixels -> (lo, hi) or None."""
    idx = np.flatnonzero(mask_row)
    if not idx.size:
        return None
    cuts = np.flatnonzero(np.diff(idx) > 3) + 1
    best, best_len = None, 1  # AHK starts from lo = hi = -1, i.e. a length of 1
    for s, e in zip(np.concatenate(([0], cuts)), np.concatenate((cuts - 1, [idx.size - 1]))):
        lo, hi = int(idx[s]), int(idx[e])
        if hi - lo + 1 > best_len:
            best, best_len = (lo, hi), hi - lo + 1
    return best


def _bar_px(p):
    """PcBarPx(): a dark or bright grey pixel (the bar's outline/background)."""
    mx, mn = int(max(p[0], p[1], p[2])), int(min(p[0], p[1], p[2]))
    return (mx < 100 or mn > 150) and (mx - mn) < 45


def _lum_px(p):
    return (int(p[0]) + int(p[1]) + int(p[2])) // 3


class PerfectCast:
    def __init__(self, engine):
        self.e = engine
        self.cfg = engine.cfg
        self.LastGoodY = -1
        self.GreenY = self.GreenL = self.GreenR = -1
        self.WhiteTop = self.WhiteBottom = 0
        self.SearchTop = self.SearchBottom = 0
        self.VerifyOff = False
        self.CapT = 0.0
        self.full = None

    def set_search(self):
        wh = self.e.WindowHeight
        self.SearchTop = ahk_round(wh * 0.13)
        self.SearchBottom = ahk_round(wh * 0.90)

    # -------------------------------------------------------------------------- finding --

    def cap_verify(self, g_row, lo, hi):
        """PcCapVerify(): the green run must sit on a vertical grey bar with crisp sides."""
        if self.VerifyOff:
            return True
        img = self.full
        h, w = img.shape[:2]
        cx = (lo + hi) // 2
        edge = max(4, ahk_round(w * 0.0023))
        if lo - edge < 0 or hi + edge >= w or hi - lo < 3:
            return False
        ok = tried = 0
        for fr in (0.020, 0.040, 0.070, 0.100, 0.145, 0.190):
            y = g_row + ahk_round(self.e.WindowHeight * fr)
            if y >= h:
                break
            tried += 1
            row = img[y]
            li = lo + 2 if lo + 2 < cx else cx
            ri = hi - 2 if hi - 2 > cx else cx
            if not (_bar_px(row[cx]) and _bar_px(row[li]) and _bar_px(row[ri])):
                continue
            if abs(_lum_px(row[lo + 1]) - _lum_px(row[lo - edge])) < 25:
                continue
            if abs(_lum_px(row[hi - 1]) - _lum_px(row[hi + edge])) < 25:
                continue
            ok += 1
        if tried < 3:
            return ok > 0 and ok == tried
        return ok >= 3

    def acquire_green(self):
        """PerfectAcquireGreen()."""
        e = self.e
        w, h = e.WindowWidth, self.SearchBottom - self.SearchTop
        if w < 8 or h < 8:
            return False
        ox, oy = e.client_origin()
        self.full = capture.grab(ox, oy + self.SearchTop, w, h)
        gm = pc_hits(self.full, colors.col_main(self.cfg.PerfectGreenColor), self.cfg.PerfectGreenTolerance, 1)
        row_any = gm.any(axis=1)
        found = None
        for attempt in (1, 2):
            narrow = attempt == 1 and self.LastGoodY >= 0
            if narrow:
                y0 = max(0, self.LastGoodY - self.SearchTop - 70)
                y1 = min(h, self.LastGoodY - self.SearchTop + 70)
            else:
                y0, y1 = 0, h
            y = y0
            while y < y1:
                if not row_any[y]:
                    y += 1
                    continue
                run = row_run(gm[y])
                if run is None:
                    y += 1
                    continue
                lo, hi = run
                if 6 <= hi - lo + 1 < 60 and self.cap_verify(y, lo, hi):
                    found = (y, lo, hi)
                    break
                y += 1
                while y < h and row_any[y]:
                    y += 1
            if found or not narrow:
                break
        if not found:
            return False
        self.GreenY = self.SearchTop + found[0]
        self.GreenL, self.GreenR = found[1], found[2]
        self.LastGoodY = self.GreenY
        return True

    def track_frame(self):
        """PerfectTrackFrame() -> 0 lost, 1 bar empty, 2 fill measured (WhiteTop/WhiteBottom)."""
        e, cfg = self.e, self.cfg
        w = 160
        mid = ahk_round((self.GreenL + self.GreenR) / 2)
        sx = max(0, mid - 80)
        if sx + w > e.WindowWidth:
            sx = e.WindowWidth - w
        if sx < 0:
            return 0
        sy = max(0, self.GreenY - 50)
        h = self.SearchBottom - sy
        if h < 8:
            return 0
        ox, oy = e.client_origin()
        self.CapT = now()
        img = capture.grab(ox + sx, oy + sy, w, h)
        h = img.shape[0]
        scan_to = h if h < 110 else 110
        gm = pc_hits(img[:scan_to], colors.col_main(cfg.PerfectGreenColor), cfg.PerfectGreenTolerance, 1)

        def green_at(y):
            if 0 <= y < scan_to:
                run = row_run(gm[y])
                if run and 6 <= run[1] - run[0] + 1 < 60:
                    return run
            return None

        y_prev = self.GreenY - sy
        g_row, run = -1, None
        for y in (y_prev, y_prev - 1, y_prev + 1, y_prev - 2, y_prev + 2):
            run = green_at(y)
            if run:
                g_row = y
                break
        if g_row < 0:
            for y in range(scan_to):
                run = green_at(y)
                if run:
                    g_row = y
                    break
        if g_row < 0:
            return 0
        gl, gr = run
        self.GreenY, self.GreenL, self.GreenR = sy + g_row, sx + gl, sx + gr

        wm = pc_hits(img, colors.col_main(cfg.PerfectWhiteColor), cfg.PerfectWhiteTolerance, 2)
        cx = (gl + gr) // 2
        x0, x1 = max(0, cx - 6), min(w - 1, cx + 5)
        top = -1
        for x in range(x0, x1 + 1):
            idx = np.flatnonzero(wm[g_row:, x])
            if idx.size and (top < 0 or g_row + idx[0] < top):
                top = g_row + int(idx[0])
        if top < 0:
            return 1
        bot = top
        for x in range(x0, x1 + 1):
            col = wm[:, x]
            cb, y = top - 1, top
            while True:
                seg = np.flatnonzero(col[y:min(h, y + 17)])
                if not seg.size:
                    break
                y += int(seg[0])
                miss = np.flatnonzero(~col[y + 1:])
                if not miss.size:
                    cb = h - 1
                    break
                cb = y + int(miss[0])
                y = cb + 1
            bot = max(bot, cb)
        self.WhiteTop, self.WhiteBottom = sy + top, sy + bot
        return 2

    # ------------------------------------------------------------------------- release --

    def release(self):
        """PerfectCastRelease: call with the mouse already held. Returns True if it let go."""
        e, cfg = self.e, self.cfg
        self.set_search()
        self.GreenY = self.GreenL = self.GreenR = -1
        reached_bottom = False
        last_fill = -1.0
        speed_sum, speed_count = 0.0, 0
        avg_speed = 0.0
        lost = valid = 0
        frame_dt = 0.0
        tip_t = 0.0
        cycles = 0
        saw_top = False
        direction = 0
        dir_ref = -1.0
        wait_n = cfg.PerfectWaitCycles
        if wait_n < 0 or wait_n > 5:
            wait_n = 1
        start = now()
        last_t = self.CapT = start
        timing = cfg.PerfectReleaseTiming

        while True:
            try:
                e.check()  # keeps the focus/runtime timer alive during the cast
            except Exception:
                return False
            el = now() - start
            if el > cfg.PerfectFailTimeout:
                e.status.set("action", "Perfect cast timed out - released")
                return False
            if self.GreenY < 0:
                self.VerifyOff = el > 1.5
                if not self.acquire_green():
                    e.status.set("action", "Looking for cast bar")
                    continue
                lost = 0
            state = self.track_frame()
            if state == 0:
                lost += 1
                if lost >= 6:
                    self.GreenY = -1
                    lost = 0
                continue
            lost = 0
            if state == 1:
                e.status.set("action", "Perfect cast - bar empty, waiting")
                continue
            total = self.WhiteBottom - self.GreenY
            if total <= 0:
                continue
            fill = (1 - ((self.WhiteTop - self.GreenY) / total)) * 100
            if fill >= 90:
                saw_top = True
            if saw_top and fill <= 10:
                cycles += 1
                saw_top = False

            offset = 0.0
            if last_fill >= 0:
                dt = self.CapT - last_t
                if dt > 0.0005:
                    frame_dt = dt
                    change = fill - last_fill
                    # The AHK compared consecutive frames (change > 0.5). Python captures faster,
                    # so a slow bar never moved 0.5 % per frame; compare against the last
                    # reference fill instead (identical at AHK frame rates).
                    if dir_ref < 0:
                        dir_ref = last_fill
                    if fill - dir_ref > 0.5:
                        direction, dir_ref = 1, fill
                    elif fill - dir_ref < -0.5:
                        direction, dir_ref = -1, fill
                    if change < -50:
                        speed_sum, speed_count = 0.0, 0
                        reached_bottom = False
                        valid = 0
                        last_fill = -1
                    else:
                        if change > 0:
                            speed_sum += change / dt
                            speed_count += 1
                            if speed_count > 20:
                                speed_sum = speed_sum * 20 / speed_count
                                speed_count = 20
                        if speed_count > 0:
                            avg_speed = speed_sum / speed_count
                            offset = 1.5 * math.log(1 + avg_speed / 25.0)
                            if timing < 0:
                                base = 1.0 - (timing / 5.0)
                                scale = min(6.0, (avg_speed / 100.0) ** 2)
                                offset *= base + (base - 1.0) * scale
                            offset = min(offset, 50.0)
            predicted = fill + offset

            if not reached_bottom:
                valid += 1
                if predicted <= 5.0 + offset or valid >= 3:
                    reached_bottom = True
                    last_fill = -1
                    speed_sum, speed_count = 0.0, 0

            threshold = 95.5 if timing <= 0 else min(100, 95.5 + (timing / 50.0) * 4.5)
            armed = reached_bottom and cycles >= wait_n and direction > 0
            if armed and predicted >= threshold:
                e.lbutton(False)
                return True
            if armed and speed_count >= 3 and avg_speed > 1 and frame_dt > 0:
                lead = ((threshold - predicted) / avg_speed) + 0.010
                latency = now() - self.CapT
                if lead < frame_dt + latency:
                    wait_ms = min(250, (lead - latency) * 1000)
                    if wait_ms > 0:
                        precise_sleep(wait_ms)
                    e.lbutton(False)
                    return True

            if self.CapT - tip_t >= 0.12:
                tip_t = self.CapT
                gate = "armed" if reached_bottom else "arming"
                if cycles < wait_n:
                    gate = "watching swing %d/%d" % (cycles + 1, wait_n)
                e.status.set("action", "Perfect %d%% / %s%% (%s)" % (ahk_round(predicted), round(threshold, 2), gate))
            last_fill = fill
            last_t = self.CapT

    def charge_check(self):
        """CastChargeCheck core: is a cast bar on screen (the rod got charged by accident)?"""
        self.set_search()
        self.VerifyOff = False
        for i in range(2):
            if i == 1:
                import time
                time.sleep(0.04)
            self.LastGoodY = -1
            self.GreenY = -1
            if not self.acquire_green() or self.track_frame() != 2:
                return False
        return True
