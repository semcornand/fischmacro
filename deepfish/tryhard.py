"""Tryhard Rod (TryhardScan / TryhardScanX): a red reeling bar on a dark-red track, bright red
while the fish is inside it and dark red when it isn't, with a dark marker for the fish that
sticks out above the bar.

Fish:  the marker's colour on three rows just above the bar; else a dark notch inside a bright
       bar; else a dark-red notch on the track beside the bar. A candidate must show on 2 of 3 rows.
Bar:   runs of three bar reds (plus any extra colours) on three rows, joined across small or
       bright gaps, confirmed by dark-red track on at least one side.
"""
import math

import numpy as np

from . import colors
from .perfect_cast import pc_hits
from .util import ahk_round, median_of

BAR_REDS = ((0x33030B, 14), (0x5F020A, 30), (0xBE0C0E, 66))
FISH_RED = (0x2F020C, 14)
TRACK_RED = (0x3A0608, 14)


def rod_tol(v):
    """RodTol()."""
    try:
        v = ahk_round(float(v))
    except (TypeError, ValueError):
        return 20
    return min(255, max(0, v))


def rod_cap(o, k, other, t):
    """RodCap(): shrink colour k's tolerance so it can't reach any colour in `other`."""
    for i in range(min(other.n, 9)):
        d = max(abs(int(o.r[k]) - int(other.r[i])), abs(int(o.g[k]) - int(other.g[i])), abs(int(o.b[k]) - int(other.b[i])))
        c = -1 if d == 0 else (d - 1) // 2
        t = min(t, c)
    return t


def row_runs(mask, gap, out):
    """TryRowRuns(): runs of hits, first 40 runs only, joining runs split by <= gap misses."""
    idx = np.flatnonzero(mask)
    if not idx.size:
        return
    cuts = np.flatnonzero(np.diff(idx) > 1) + 1
    starts = np.concatenate(([0], cuts))[:40]
    ends = np.concatenate((cuts - 1, [idx.size - 1]))[:40]
    s0 = e0 = -1
    for a, b in zip(starts, ends):
        s, e = int(idx[a]), int(idx[b])
        if s0 >= 0 and s - e0 - 1 <= gap:
            e0 = e
        else:
            if s0 >= 0:
                out.append([s0, e0])
            s0, e0 = s, e
    if s0 >= 0:
        out.append([s0, e0])


def runs_merge(rr, gap):
    """TryRunsMerge()."""
    rr.sort(key=lambda v: v[0])
    out = []
    for v in rr:
        if out and v[0] - out[-1][1] - 1 <= gap:
            out[-1][1] = max(out[-1][1], v[1])
        else:
            out.append([v[0], v[1]])
    rr[:] = out


def _seen_best(cands, near, dist):
    """Candidates present on at least 2 of the 3 rows; returns the one with the smallest dist()."""
    best, best_d = -1, 999999
    for c in cands:
        seen = 1 << c[1]
        for c2 in cands:
            if abs(c2[0] - c[0]) <= near:
                seen |= 1 << c2[1]
        if ((seen >> 1) & 1) + ((seen >> 2) & 1) + ((seen >> 3) & 1) >= 2:
            d = dist(c)
            if d < best_d:
                best_d, best = d, c[0]
    return best


def _track_px(r, g, b, need_g=False, relaxed=False):
    """TryTrackAt / TryTrackPx colour test for the dark-red track.
    The track is see-through: over dark wood it's #2D171C, over snow #403237, which the original's
    green < 40 test rejects. relaxed (enhanced detection) accepts any dark pixel that isn't bar-red."""
    if relaxed and max(r, g, b) < 95 and r - max(g, b) < 35:
        return True
    if need_g and g < 18:
        return False
    return r + 16 >= b and r < 70 and b < 70 and (g < 40 or (g < 48 and r >= g))


def tryhard_scan(v):
    """Sets v.TryFishX / v.TryBarL / v.TryBarW. Returns True if the bar was found."""
    cfg = v.cfg
    if v.TryScanned:
        return v.TryFound
    v.TryScanned = True
    v.TryFound = False
    v.TryFishX = -1
    W, H = v.CaptureW, v.CaptureH
    if v.cap is None or W < 40 or H < 6:
        return False
    L0 = v.FishBarLeft

    ex_b = colors.parse(getattr(cfg, "TryhardBarColors", ""))
    ex_f = colors.parse(getattr(cfg, "TryhardFishColors", ""))
    ex_t = colors.parse(getattr(cfg, "TryhardTrackColors", ""))
    nb, nf = min(ex_b.n, 9), min(ex_f.n, 9)
    bar_tol = rod_tol(getattr(cfg, "TryhardBarTol", 20))
    fish_tol = rod_tol(getattr(cfg, "TryhardFishTol", 14))
    trk_tol = rod_tol(getattr(cfg, "TryhardTrackTol", 20))
    ex_bar = [(ex_b.rgb[k], rod_cap(ex_b, k, ex_t, bar_tol)) for k in range(nb)]
    ex_fish = [(ex_f.rgb[k], fish_tol) for k in range(nf)]

    rows = [math.floor(H * 0.30), math.floor(H * 0.50), math.floor(H * 0.70)]
    cap = v.cap
    max_w = ahk_round(W * 0.02)
    near = ahk_round(W * 0.003) + 1
    last = v.LastFishX

    # --- fish marker just above the bar
    cands = []
    for i, off in enumerate((ahk_round(v.WindowHeight * 0.0028), ahk_round(v.WindowHeight * 0.0049),
                             ahk_round(v.WindowHeight * 0.0069)), 1):
        if off < 1 or off > 17:
            continue
        row = v.edge[18 - off, :W]
        rr = []
        row_runs(pc_hits(row, FISH_RED[0], FISH_RED[1], 0), 1, rr)
        for rgb, tol in ex_fish:
            row_runs(pc_hits(row, rgb, tol, 0), 1, rr)
        if nf:
            runs_merge(rr, 1)
        for s, e in rr:
            if 3 <= e - s + 1 <= max_w:
                cands.append(((s + e) / 2, i))
    if nf:
        k = ahk_round(W * 0.012) + 2
        cands = [c for c in cands if _fish_line_at(v, ahk_round(c[0]), k, rows)]
    best = _seen_best(cands, near, lambda c: abs(L0 + c[0] - last) if last >= 0 else abs(c[0] - W / 2))
    if best >= 0:
        v.TryFishX = v.LastFishX = L0 + best

    # --- the track's real ends (enhanced): where the dark track + bar band starts and stops, so a
    # bar touching an end counts as "at the edge" even when the strip is wider than the track
    relaxed = bool(getattr(cfg, "EnhancedDetection", False))
    t0, t1 = 0, W - 1
    if relaxed:
        mid = cap[rows[1], :W, :3].astype(int)
        bb, gg, rr_ = mid[:, 0], mid[:, 1], mid[:, 2]
        trackish = (np.maximum(np.maximum(rr_, gg), bb) < 95) & (rr_ - np.maximum(gg, bb) < 35)
        barish = (rr_ > gg + 30) & (rr_ > bb + 30)
        light = (rr_ > 150) & (gg > 60) & (rr_ >= bb + 8)  # the bar's pinkish arrows (snow is bluish)
        span = _longest_run(np.flatnonzero(trackish | barish | light), 8)
        if span and span[1] - span[0] + 1 >= W * 0.3:
            t0, t1 = span
            v.TryTrackL, v.TryTrackR = L0 + t0, L0 + t1

    # --- bar
    gap = ahk_round(W * 0.006)
    min_w = max(12, ahk_round(W * 0.02))
    ls, rs = [], []
    for y in rows:
        row = cap[y, :W]
        rr = []
        for rgb, tol in BAR_REDS + tuple(ex_bar):
            row_runs(pc_hits(row, rgb, tol, 0), 0, rr)
        rr.sort(key=lambda q: q[0])
        red = row[:, 2].astype(np.int32)
        a = b = s = e = -1
        for q in rr:
            if s >= 0 and (q[0] - e - 1 <= gap or _gap_bright(red, e + 1, q[0] - 1, W)):
                e = max(e, q[1])
            else:
                if s >= 0 and e - s > b - a:
                    a, b = s, e
                s, e = q
        if s >= 0 and e - s > b - a:
            a, b = s, e
        if a >= 0 and min_w <= b - a + 1 <= W * 0.6:
            ls.append(a)
            rs.append(b)
    if len(ls) < 2:
        return False
    a = median_of(ls) if len(ls) == 3 else max(ls[0], ls[1])
    b = median_of(rs) if len(rs) == 3 else min(rs[0], rs[1])
    o = ahk_round(W * 0.006) + 2
    tl, tr = _track_at(v, a - o, rows, ex_t, trk_tol, relaxed), _track_at(v, b + o, rows, ex_t, trk_tol, relaxed)
    if not (tl or a - o < t0) or not (tr or b + o > t1) or not (tl or tr):
        return False
    if best >= 0:
        mid = cap[math.floor(H * 0.50), :W, 2].astype(int)
        total = sum(int(mid[ahk_round(a + (b - a) * (i + 1) / 10)]) for i in range(1, 9))
        if total <= 8 * 90:  # dark bar: the marker can sit on its end, so trim it off
            ph = ahk_round(W * 0.006)
            if a - ph <= best <= a + ph + 2:
                a = ahk_round(best + ph + 1)
            elif b - ph - 2 <= best <= b + ph:
                b = ahk_round(best - ph - 1)
    if b - a + 1 < min_w:
        return False

    # --- fish fallback 1: a dark notch inside a bright bar
    if best < 0:
        cands = []
        for i, y in enumerate(rows, 1):
            seg = cap[y, a + 2:b - 1, :3].astype(int)  # x = a+2 .. b-2
            if seg.shape[0] <= 0:
                continue
            bb, gg, r = seg[:, 0], seg[:, 1], seg[:, 2]
            red_px = (r > gg + 60) & (r > bb + 60)
            if red_px.sum() < 8:
                continue
            ref = r[red_px].sum() / red_px.sum()
            if ref < 110:
                continue
            dark = list((r < ref * 0.72) & (gg < 40) & (bb < 40)) + [False]  # x = b-1 counts as not dark
            st = -1
            for j, d in enumerate(dark):
                x = a + 2 + j
                if d and st < 0:
                    st = x
                elif not d and st >= 0:
                    if 3 <= x - st <= max_w:
                        cands.append(((st + x - 1) / 2, i, 100000 if (st <= a + 2 or x >= b - 1) else 0))
                    st = -1
        best = _seen_best(cands, near, lambda c: (abs(L0 + c[0] - last) if last >= 0 else abs(c[0] - (a + b) / 2)) + c[2])
        if best >= 0:
            v.TryFishX = v.LastFishX = L0 + best

    # --- fish fallback 2: a dark-red notch on the track outside the bar
    if best < 0:
        cands = []
        k = ahk_round(W * 0.003) + 2
        for i, y in enumerate(rows, 1):
            row = cap[y, :W]
            rr = []
            row_runs(pc_hits(row, TRACK_RED[0], TRACK_RED[1], 0), 1, rr)
            for s, e in rr:
                if e - s + 1 < 2 or e - s + 1 > max_w:
                    continue
                if e >= a - o and s <= b + o:
                    continue
                if s - k < 0 or e + k >= W:
                    continue
                pl, pr = row[s - k], row[e + k]
                if (_track_px(int(pl[2]), int(pl[1]), int(pl[0]), True, relaxed)
                        and _track_px(int(pr[2]), int(pr[1]), int(pr[0]), True, relaxed)):
                    cands.append(((s + e) / 2, i))
        best = _seen_best(cands, near, lambda c: abs(L0 + c[0] - last) if last >= 0 else abs(c[0] - (a + b) / 2))
        if best >= 0:
            v.TryFishX = v.LastFishX = L0 + best

    v.TryBarL = L0 + a
    v.TryBarW = b - a + 1
    v.TryFound = True
    return True


def _longest_run(idx, maxgap):
    if not idx.size:
        return None
    cuts = np.flatnonzero(np.diff(idx) > maxgap) + 1
    best, blen = None, 0
    for a, b in zip(np.concatenate(([0], cuts)), np.concatenate((cuts - 1, [idx.size - 1]))):
        if idx[b] - idx[a] + 1 > blen:
            best, blen = (int(idx[a]), int(idx[b])), idx[b] - idx[a] + 1
    return best


def _gap_bright(red, a, b, W):
    """TryGapBright(): a gap that is (mostly) bright red, e.g. the bar's arrows."""
    if a > b or b - a + 1 > W * 0.06:
        return False
    n = b - a + 1
    hi = int((red[a:b + 1] >= 140).sum())
    return hi == n or (n <= W * 0.03 and hi >= 2 and hi * 5 >= n)


def _track_at(v, x, rows, ex_t, tol, relaxed=False):
    """TryTrackAt / TryTrackAtX: dark-red track at column x on 2 of the 3 rows."""
    if x < 0 or x >= v.CaptureW:
        return False
    n = 0
    for y in rows:
        p = v.cap[y, int(x)]
        b, g, r = int(p[0]), int(p[1]), int(p[2])
        if _track_px(r, g, b, relaxed=relaxed) or (ex_t.n and ex_t.hit_rgb((r << 16) | (g << 8) | b, tol)):
            n += 1
    return n >= 2


def _fish_line_at(v, c, k, rows):
    """TryFishLineAt(): the column differs from its neighbours on 2 of the 3 bar rows."""
    W = v.CaptureW
    if c < 0 or c >= W:
        return False
    n = 0
    for y in rows:
        row = v.cap[y]
        val = row[c, :3].astype(float)
        lft = row[c - k, :3].astype(float) if c - k >= 0 else None
        rgt = row[c + k, :3].astype(float) if c + k < W else None
        if lft is None:
            lft = rgt
        if rgt is None:
            rgt = lft
        if lft is None:
            continue
        if np.abs(val - (lft + rgt) / 2).max() >= 8:
            n += 1
    return n >= 2


def tryhard_bar_solid(v, expect_w=None, near=None):
    """Tryhard bar from what scenery seen through the track can't fake: the bright bar's solid red,
    or a dark bar of the right width with sharp, solid edges. -> (left, width) client X, or None."""
    v._prep()
    m = v.med
    W = v.CaptureW
    if m is None or W < 20:
        return None
    B, G, R = m[:, 0], m[:, 1], m[:, 2]
    exp = float(expect_w) if expect_w else v.WindowWidth * 100 / 1041
    lo_w, hi_w = (0.55 * exp, 1.45 * exp) if expect_w else (v.WindowWidth * 0.04, v.WindowWidth * 0.2)

    def runs(mask, gap):
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            return []
        out, s, p = [], idx[0], idx[0]
        for i in idx[1:]:
            if i - p > gap + 1:
                out.append((s, p))
                s = i
            p = i
        out.append((s, p))
        return [(a, b) for a, b in out if lo_w <= b - a + 1 <= hi_w]

    def pick(cands):
        if not cands:
            return None
        if near is not None:
            a, b = min(cands, key=lambda r: abs(v.FishBarLeft + (r[0] + r[1]) / 2 - near))
        else:
            a, b = max(cands, key=lambda r: r[1] - r[0])
        return v.FishBarLeft + a, b - a + 1

    # bright (fish inside): nothing behind a see-through dark track gets this red; bridge the
    # arrows and the fish stripe that interrupt it
    bright = (R >= 115) & (G <= 50) & (B <= 50) & (R - G >= 75)
    # the fish stripe on the bar (#610102-ish) can cover one end: count it as bar when it touches
    stripe = (R >= 55) & (G <= 20) & (B <= 25) & (R - np.maximum(G, B) >= 40)
    reach = int(max(4, v.WindowWidth * 18 / 1041))
    ext = bright.copy()
    idx = np.flatnonzero(bright)
    if idx.size:
        for start, direction in ((idx[0], -1), (idx[-1], 1)):
            x = start + direction
            n = 0
            while 0 <= x < W and stripe[x] and n < reach:
                ext[x] = True
                x += direction
                n += 1
    got = pick(runs(ext, max(4, int(0.22 * exp))))
    if got:
        return got
    # dark (fish outside): red scenery through the track can match its colour and even touch it,
    # so cut the strip at sharp edges and take a solid, even section of the right width
    dark = (R >= 45) & (R <= 110) & (G <= 40) & (B <= 42) & (R - np.maximum(G, B) >= 28)
    k = 3
    xs = np.arange(k, W - k)
    step = np.abs(m[xs + k] - m[xs - k]).sum(axis=1)
    edges = []
    for i in np.flatnonzero(step >= 40):
        x = int(xs[i])
        if step[i] == step[max(0, i - k):i + k + 1].max() and (not edges or x - edges[-1] > k):
            edges.append(x)
    col = v.cap[:v.CaptureH, :W, 2].astype(np.float32)
    good = []
    for i, a in enumerate(edges):
        for b in edges[i + 1:]:
            wdt = b - a
            if wdt > hi_w:
                break
            if wdt < lo_w:
                continue
            seg = slice(a + 3, b - 2)
            if dark[seg].mean() < 0.9 or _longest_false(dark[seg]) > 2:
                continue  # a gap of plain track inside means it's not one bar (e.g. bar + fish marker)
            even = R[seg].std()
            solid = col[:, seg].std(axis=0).mean()
            if even <= 10 and solid <= 10:
                good.append((a + 1, b - 1, even + solid))
    if not good:
        return None
    # a faint arrow ghost on the real dark bar splits it: keep the whole bar, not a piece of it
    good = [g for g in good if not any(o is not g and o[0] <= g[0] and o[1] >= g[1] for o in good)]
    if near is not None:
        a, b, _ = min(good, key=lambda r: abs(v.FishBarLeft + (r[0] + r[1]) / 2 - near) + 3 * r[2])
    else:
        a, b, _ = min(good, key=lambda r: r[2])
    return v.FishBarLeft + a, b - a + 1


def _longest_false(mask):
    best = cur = 0
    for ok in mask:
        cur = 0 if ok else cur + 1
        best = max(best, cur)
    return best
