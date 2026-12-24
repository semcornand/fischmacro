"""Special-rod detectors ported from DeepFish BETA v1.1.7 by Yato.

MiguRod (MiguBarScan / MiguScan), Remembrance (RemBarScan / RemembranceScan / RemAimX),
Verdant Oath (VerdantBarScan / VerdantFishX) and Bellona's Waraxe (BellonaScan / BellonaDrive).
Each works on the strip the Vision object captured (v.cap, BGRA), like the original's
pCaptureBits, and returns client-x positions. The logic follows the original line by line;
loops over pixels are numpy where that gives the same result.
"""
import time

import numpy as np

from . import colors


def _runs(on, gap):
    """Runs of True in `on`, bridging up to `gap` missing columns -> [(start, last)].
    Same as the original's `(x - last) > gap` run splitting (gap=0: touching columns only)."""
    idx = np.flatnonzero(on)
    if idx.size == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > gap + 1) + 1
    st = np.concatenate(([0], cuts))
    en = np.concatenate((cuts - 1, [idx.size - 1]))
    return [(int(idx[a]), int(idx[b])) for a, b in zip(st, en)]


def _bgr(v, rows=None):
    H, W = v.CaptureH, v.CaptureW
    px = v.cap[:H, :W, :3].astype(np.int16)
    if rows is not None:
        px = px[rows]
    return px[..., 0], px[..., 1], px[..., 2]


def _cached(v, name):
    """Per-frame cache like the original's *Scanned flags."""
    key = "_x_" + name
    c = getattr(v, key, None)
    if c is not None and c[0] is v.edge:
        return True, c[1]
    return False, None


def _store(v, name, val):
    setattr(v, "_x_" + name, (v.edge, val))
    return val


# ------------------------------------------------------------------------------ MiguRod --

def migu_bar(v):
    """MiguBarScan(): a peach bar on a red track. -> (left, width) or None."""
    hit, val = _cached(v, "migubar")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "migubar", None)
    rows = [int(H * 0.30), int(H * 0.50), int(H * 0.70)]
    b, g, r = _bgr(v, rows)
    trk = (r[1] > 150) & (g[1] < 110) & ((r[1] - g[1]) > 90) & ((r[1] - b[1]) > 55)
    if trk.sum() < W * 0.25:
        return _store(v, "migubar", None)
    hits = ((r > 190) & (g >= 140) & (g <= 245) & (b >= 90) & (b <= 215) & ((r - b) > 40)).sum(axis=0)
    gap = max(12, round(W * 0.035))
    minw = max(24, round(W * 0.05))
    best = max(_runs(hits >= 2, gap), key=lambda ab: ab[1] - ab[0], default=None)
    if best is None:
        return _store(v, "migubar", None)
    ln = best[1] - best[0] + 1
    if ln < minw or ln > W * 0.85:
        return _store(v, "migubar", None)
    return _store(v, "migubar", (v.FishBarLeft + best[0], ln))


def migu_fish(v):
    """MiguScan(): the fish-coloured line, ignoring the narrow black notches. -> client x or -1."""
    hit, val = _cached(v, "migufish")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "migufish", -1)
    rows = [int(H * 0.30), int(H * 0.55), int(H * 0.85)]
    b, g, r = _bgr(v, rows)
    dark = ((r < 110) & (g < 35) & (b < 40)).any(axis=0)
    minw, maxw = max(3, round(W * 0.005)), max(12, round(W * 0.034))
    gap, pad = max(3, round(W * 0.006)), max(2, round(W * 0.004))
    mask = np.zeros(W, bool)
    for a, last in _runs(dark, gap):
        w = last - a + 1
        if minw <= w <= maxw:
            mask[max(0, a - pad):min(W, last + pad + 1)] = True
    lst = colors.parse(v.cfg.FishColor)
    if lst.n < 1:
        return _store(v, "migufish", -1)
    tol = max(6, int(v.cfg.FishBarColorTolerance))
    min_r, min_g = int(lst.r.min()) - tol, int(lst.g.min()) - tol
    frows = [min(H - 1, int(H * (k * 2 - 1) / 10)) for k in range(1, 6)]
    full = v.cap[:H, :W]
    fh = lst.hits(full[frows], tol) & ~mask  # (5, W)
    fw = max(8, round(W * 0.03))
    cands = []
    for ri in (2, 1, 3):  # the original's rows 3, 2, 4 (1-based)
        y = frows[ri]
        row = full[y, :, :3].astype(np.int16)
        on = fh[ri] & (row[:, 2] >= min_r) & (row[:, 1] >= min_g)
        for a, last in _runs(on, 0):
            rw = last - a + 1
            if 2 <= rw <= fw:
                cx = a + rw // 2
                lo, hi = max(0, cx - 5), min(W - 1, cx + 5)
                votes = int(fh[:, lo:hi + 1].any(axis=1).sum())
                if votes >= 4:
                    cands.append((cx, votes))
        if cands:
            break
    if not cands:
        return _store(v, "migufish", -1)
    bestv = max(c[1] for c in cands)
    last_x = getattr(v, "MiguLastX", -1)
    best_x, near = -1, 1e9
    if last_x >= 0:
        for cx, vv in cands:
            d = abs(v.FishBarLeft + cx - last_x)
            if vv >= bestv and d < near and d <= W * 0.25:
                near, best_x = d, cx
    if best_x < 0:
        best_x = min(cx for cx, vv in cands if vv >= bestv)
    v.MiguLastX = v.FishBarLeft + best_x
    return _store(v, "migufish", v.MiguLastX)


# -------------------------------------------------------------------------- Remembrance --

def rem_bar(v):
    """RemBarScan(): a grey bar (light for Living, dark for Departed). -> (left, width) or None."""
    hit, val = _cached(v, "rembar")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "rembar", None)
    lo_l, hi_l = (55, 110) if v.cfg.RemembranceMode == "Departed" else (145, 235)
    rows = [int(H * 0.2), int(H * 0.5), int(H * 0.8)]
    b, g, r = _bgr(v, rows)
    lum = (r + g + b) // 3
    hits = ((np.abs(r - g) <= 10) & (np.abs(g - b) <= 10) & (lum >= lo_l) & (lum <= hi_l)).sum(axis=0)
    ring = getattr(v, "RemBarRing", None)
    if ring is None:
        ring = v.RemBarRing = []
    have = len(ring) >= 3
    ref = round(float(np.median(ring))) if have else round(W * 0.206)
    acc_lo = round(ref * 0.7) if have else round(W * 0.08)
    acc_hi = round(ref * 1.3) if have else round(W * 0.35)
    gap = max(6, round(W * 0.018))
    best = max(_runs(hits >= 2, gap), key=lambda ab: ab[1] - ab[0], default=None)
    if best is not None:
        ln = best[1] - best[0] + 1
        if acc_lo <= ln <= acc_hi:
            ring.append(ln)
            del ring[:-5]
            return _store(v, "rembar", (v.FishBarLeft + best[0], ln))
    # fallback: the window of the expected width with the most grey
    if ref < 1 or ref > W:
        return _store(v, "rembar", None)
    cs = np.concatenate(([0], np.cumsum(hits)))
    sums = cs[ref:] - cs[:-ref]
    i = int(np.argmax(sums))
    if sums[i] < ref * 3 * 0.45:
        return _store(v, "rembar", None)
    return _store(v, "rembar", (v.FishBarLeft + i, ref))


def _dark_notch(lum, x, off):
    """IsDarkNotch() on one row of luminance."""
    W = lum.size
    if x < off or x >= W - off:
        return False
    c, ln, rn = int(lum[x]), int(lum[x - off]), int(lum[x + off])
    margin = max(8, round(((ln + rn) // 2) * 0.25))
    return ln - c >= margin and rn - c >= margin


def rem_scan(v):
    """RemembranceScan(): white fish (FishColor) and the dark fish -> (white x, dark x, aim x) or None."""
    hit, val = _cached(v, "remscan")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "remscan", None)
    rrows = [min(H - 1, int(H * (k * 2 - 1) / 10)) for k in range(1, 6)]
    lst = colors.parse(v.cfg.FishColor)
    if lst.n < 1:
        lst = colors.parse("0xFFFFFF")
    one = colors.ColorList.one(lst.rgb[0])
    tol = max(6, int(v.cfg.FishBarColorTolerance))
    full = v.cap[:H, :W]
    wh = one.hits(full[rrows], tol)  # (5, W)
    maxw = max(8, round(W * 0.03))
    best_x, best_v = -1, 0
    for ri in (2, 1, 3):
        for a, last in _runs(wh[ri], 0):
            rw = last - a + 1
            if 2 <= rw <= maxw:
                cx = a + rw // 2
                lo, hi = max(0, cx - 5), min(W - 1, cx + 5)
                votes = int(wh[:, lo:hi + 1].any(axis=1).sum())
                if votes > best_v:
                    best_v, best_x = votes, cx
        if best_v >= 4:
            break
    if best_v < 4:
        return _store(v, "remscan", None)
    white = v.FishBarLeft + best_x
    off = max(8, round(W * 0.02))
    lum = v.lum[:H, :W]
    scan_row = min(H - 1, max(0, int(getattr(v, "BarScanRow", H // 2))))
    bx, bv = -1, 0
    for x in range(off, W - off):
        if _dark_notch(lum[scan_row], x, off):
            votes = sum(1 for y in rrows if _dark_notch(lum[y], x, off))
            if votes >= 3 and votes > bv:
                bv, bx = votes, x
    black = v.FishBarLeft + bx if bx >= 0 else -1
    return _store(v, "remscan", (white, black, rem_aim(v, white, black)))


def rem_aim(v, wx, bx):
    """RemAimX(): keep the white fish in the bar and the dark one out of it."""
    half = v.RunWidth / 2
    if half < 4 or bx < 0:
        return wx
    dep = v.cfg.RemembranceMode == "Departed"
    clear = half + (v.RunWidth * 0.15 if dep else v.RunWidth * 0.06)
    if abs(bx - wx) > clear + half:
        return wx
    if bx > wx:
        aim = bx - clear
        if not dep:
            aim = max(aim, wx - half + 2)
        return aim
    aim = bx + clear
    if not dep:
        aim = min(aim, wx + half - 2)
    return aim


# ------------------------------------------------------------------------- Verdant Oath --

def _col_avg(v, x):
    """LineColAvg(): mean colour of a column (every 12th row) -> (r, g, b) or None."""
    H, W = v.CaptureH, v.CaptureW
    if x < 0 or x >= W:
        return None
    c = v.cap[0:H:12, x, :3].astype(np.float64)
    if c.size == 0:
        return None
    m = c.mean(axis=0)
    return m[2], m[1], m[0]


def _brown_at(v, x):
    c = _col_avg(v, x)
    return bool(c and c[0] > c[1] + 10 and c[0] > c[2] + 20)


def verdant_bar(v):
    """VerdantBarScan(): the green part of the bar (#3B8113 or any clearly green pixel), with
    the brown wood next to one of its ends. -> (left, width) or None."""
    hit, val = _cached(v, "vgbar")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "vgbar", None)
    ls, rs = [], []
    for y in (int(H * 0.30), int(H * 0.50), int(H * 0.70)):
        row = v.cap[y, :W, :3].astype(np.int16)
        b, g, r = row[:, 0], row[:, 1], row[:, 2]
        on = (np.abs(r - 0x3B) <= 0) & (np.abs(g - 0x81) <= 0) & (np.abs(b - 0x13) <= 0)
        on |= (g > 80) & ((g - r) > 22) & ((g - b) > 22)
        idx = np.flatnonzero(on)
        if idx.size == 0:
            continue
        a, bb = int(idx[0]), int(idx[-1])
        if W * 0.04 <= bb - a + 1 <= W * 0.85:
            ls.append(a)
            rs.append(bb)
    if len(ls) < 2:
        return _store(v, "vgbar", None)
    a = int(np.median(ls)) if len(ls) == 3 else max(ls)
    bb = int(np.median(rs)) if len(rs) == 3 else min(rs)
    if bb - a + 1 < W * 0.04:
        return _store(v, "vgbar", None)
    o = round(W * 0.005) + 1
    if not _brown_at(v, a - o) and not _brown_at(v, bb + o):
        return _store(v, "vgbar", None)
    return _store(v, "vgbar", (v.FishBarLeft + a, bb - a + 1))


def verdant_fish(v):
    """VerdantFishX(): narrow runs of the fish colour, nearest the last fish. -> client x or -1."""
    hit, val = _cached(v, "vgfish")
    if hit:
        return val
    H, W = v.CaptureH, v.CaptureW
    if W < 40 or H < 6:
        return _store(v, "vgfish", -1)
    lst = colors.parse(v.cfg.FishColor)
    if lst.n < 1:
        return _store(v, "vgfish", -1)
    maxw = round(W * 0.04)
    tol = int(v.cfg.FishBarColorTolerance)
    last = getattr(v, "LastFishX", -1)
    for y in (int(H * 0.50), int(H * 0.30), int(H * 0.70)):
        row = v.cap[y:y + 1, :W]
        best, best_d = -1, 1e9
        for k in range(lst.n):
            on = colors.ColorList.one(lst.rgb[k]).hits(row, tol)[0]
            for a, e in _runs(on, 0)[:24]:
                if 3 <= e - a + 1 <= maxw:
                    c = (a + e) / 2
                    d = abs(v.FishBarLeft + c - last) if last >= 0 else 0
                    if d < best_d:
                        best_d, best = d, c
        if best >= 0:
            v.LastFishX = v.FishBarLeft + best
            return _store(v, "vgfish", v.LastFishX)
    return _store(v, "vgfish", -1)


# --------------------------------------------------------------------- Bellona's Waraxe --

def bellona_scan(v):
    """BellonaScan(): two minigames side by side (left half: left mouse, right half: right
    mouse). -> (state, sides) with state 2 = a bar found, 1 = something like it, 0 = nothing;
    sides[i] = (a, b, fish) in strip px or None."""
    H, W = v.CaptureH, v.CaptureW
    step = 4
    ncol = W // step
    if ncol < 8 or H < 12:
        return 0, [None, None]
    ys = np.arange(5, H - 5, 4)
    if ys.size == 0:
        return 0, [None, None]
    px = v.cap[ys][:, 0:ncol * step:step, :3].astype(np.int32)
    col = (px.sum(axis=2) // 3).sum(axis=0) // ys.size  # mean of the per-pixel // 3, as the original
    pref = np.concatenate(([0], np.cumsum(col)))
    halfc = ncol // 2
    gapmax = max(4, round(ncol * 0.035))
    minw, maxw = round(halfc * 0.15), round(halfc * 0.85)
    seen = False
    sides = [None, None]
    for sd in (0, 1):
        lo, hi = (0, halfc) if sd == 0 else (halfc, ncol)
        seg = col[lo:hi]
        k = seg.size
        hist = np.bincount(np.clip(seg // 4, 0, 63), minlength=64)
        cum = np.cumsum(hist)
        bg = int(np.searchsorted(cum, round(k * 0.20))) * 4
        pk = int(np.searchsorted(cum, round(k * 0.98))) * 4
        thr = max(bg + (pk - bg) * 0.40, bg + 25)
        best = None
        for a, e in _runs(seg >= thr, gapmax):
            if best is None or e - a > best[1] - best[0]:
                best = (a, e)
        if best is None:
            continue
        bs, be = best[0] + lo, best[1] + lo
        barw = be - bs + 1
        best_in = (pref[be + 1] - pref[bs]) / barw
        sc = best_in - bg
        if minw <= barw <= maxw and sc >= 28:
            seen = True
        if not (minw <= barw <= maxw and sc >= 120):
            continue
        fhi = best_in * 0.62
        flo = bg + max(20, (pk - bg) * 0.15)
        wcap = max(2, round(halfc * 0.10))
        s0, s1 = max(lo, bs - 3), min(hi - 1, be + 3)
        fbest, fs, fe, cs = 99999, -1, -1, -1
        for i in range(s0, s1 + 2):
            isf = i <= s1 and flo <= col[i] < fhi
            if isf:
                if cs < 0:
                    cs = i
            elif cs >= 0:
                ce = i - 1
                if ce - cs <= wcap and cs > lo and ce < hi - 1 and col[cs - 1] >= fhi and col[ce + 1] >= fhi:
                    cm = (pref[ce + 1] - pref[cs]) / (ce - cs + 1)
                    if cm < fbest:
                        fbest, fs, fe = cm, cs, ce
                cs = -1
        fish = ((fs + fe) * step) // 2 if fs >= 0 else -1
        sides[sd] = (bs * step, be * step, fish)
    state = 2 if (sides[0] or sides[1]) else (1 if seen else 0)
    return state, sides


class BellonaDriver:
    """BellonaDrive() / BellonaSet() for both sides: left side = left mouse, right = right mouse."""

    def __init__(self, press, min_click_s=0.017):
        self.press = press  # press(side, down)
        self.min_click = min_click_s
        self.reset()

    def reset(self):
        self.down = [False, False]
        self.changed = [0.0, 0.0]
        self.prev_t = [0.0, 0.0]
        self.prev_f = [0.0, 0.0]
        self.prev_b = [0.0, 0.0]
        self.vel = [0.0, 0.0]
        self.bvel = [0.0, 0.0]
        self.side = [0, 0]
        self.bias = [0.0, 0.0]
        self.acc = [0.0, 0.0]
        self.duty_t = [0.0, 0.0]

    def drive(self, sd, a, b, fish, ww):
        bar = (a + b) / 2
        if fish < 0:
            if self.side[sd] == 0:
                return
            self.set(sd, self.side[sd] > 0)
            return
        rs = ww / 2560 if ww > 0 else 1
        self.side[sd] = 1 if fish > bar else -1
        tn = time.perf_counter()
        dt = 0.0
        if self.prev_t[sd] > 0:
            dt = tn - self.prev_t[sd]
            if 0.0005 < dt < 0.5:
                self.vel[sd] = self.vel[sd] * 0.4 + ((fish - self.prev_f[sd]) / dt) * 0.6
                self.bvel[sd] = self.bvel[sd] * 0.4 + ((bar - self.prev_b[sd]) / dt) * 0.6
        self.prev_t[sd], self.prev_f[sd], self.prev_b[sd] = tn, fish, bar
        e = bar - fish
        rel = self.bvel[sd] - self.vel[sd]
        if abs(e) <= 36 * rs and abs(rel) <= 120 * rs:
            kp, kd = 0.0122 / rs, 0.00488 / rs
            if 0 < dt < 0.1:
                self.bias[sd] = min(0.2, max(-0.2, self.bias[sd] - 0.25 * kp * e * dt))
            duty = min(1.0, max(0.0, 0.463 + self.bias[sd] - kp * e - kd * rel))
            # time-based duty (the original added `duty` once per loop pass)
            ddt = min(0.05, tn - self.duty_t[sd]) if self.duty_t[sd] else 0.0
            self.duty_t[sd] = tn
            self.acc[sd] = min(0.05, max(-0.05, self.acc[sd] + (duty - (1.0 if self.down[sd] else 0.0)) * ddt))
            want = self.acc[sd] > 0 if self.down[sd] else self.acc[sd] >= 0
        else:
            want = (e + rel * 0.5) < 0
        self.set(sd, want)

    def set(self, sd, want):
        if want == self.down[sd]:
            return
        t = time.perf_counter()
        if t - self.changed[sd] < self.min_click:
            return
        self.press(sd, want)
        self.down[sd] = want
        self.changed[sd] = t

    def release(self):
        for sd in (0, 1):
            self.press(sd, False)
        self.down = [False, False]


