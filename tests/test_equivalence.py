"""Compare the vectorised ports against literal, loop-by-loop transliterations of the AHK code
on randomised synthetic fish-bar frames.  Run: python -m pytest tests -q"""
import math
import random
import sys
import os
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import colors, perfect_cast  # noqa: E402
from deepfish.uiedge import UiEdge  # noqa: E402
from deepfish.util import ahk_round  # noqa: E402
from deepfish.vision import Vision  # noqa: E402

LEFT = 100.0


def cfg(**kw):
    d = dict(FishColor="0x434B5B", FishBarColorTolerance=3, BarLeftColor="0xF1F1F1", BarRightColor="0xF1F1F1",
             BarColorTolerance=3, ArrowColor="0x848587", ArrowColorTolerance=3, ControlMode="Precision",
             SpecialRod="None")
    d.update(kw)
    return SimpleNamespace(**d)


def frame(rng, W, H):
    """Dark track, a bright bar with jitter and holes, a dark fish line, an arrow, noise."""
    img = np.zeros((H + 38, W, 4), np.uint8)
    img[..., :3] = rng.integers(20, 70, (H + 38, W, 3))
    bl = int(rng.integers(0, W - 60))
    bw = int(rng.integers(30, min(W - bl, int(W * 0.7))))
    bar = img[18:18 + H, bl:bl + bw, :3]
    bar[:] = 0xF1 - rng.integers(0, 4, bar.shape)
    for _ in range(int(rng.integers(0, 4))):  # holes
        x = int(rng.integers(0, bw))
        bar[:, x:x + int(rng.integers(1, 9))] = rng.integers(20, 90)
    fx = int(rng.integers(5, W - 15))
    fw = int(rng.integers(1, 30))
    img[18:18 + H, fx:fx + fw, 0] = 0x5B
    img[18:18 + H, fx:fx + fw, 1] = 0x4B
    img[18:18 + H, fx:fx + fw, 2] = 0x43
    if rng.random() < 0.5:
        ax = int(rng.integers(0, W - 8))
        img[18 + H // 2, ax:ax + int(rng.integers(1, 12)), :3] = (0x87, 0x85, 0x84)
    if rng.random() < 0.5:  # salt noise
        m = rng.random((H + 38, W)) < 0.02
        img[m, :3] = rng.integers(0, 256, (int(m.sum()), 3))
    return img


def vision(img, c):
    v = Vision(c)
    H = img.shape[0] - 38
    v.setup((0, 0), 2560, 1440, LEFT, LEFT + img.shape[1], 1000.0, 1000.0 + H - 1)
    v.set_frame(img)
    return v


# ------------------------------------------------------------- literal AHK transliterations --

def px(img, y, x):
    p = img[18 + y, x]
    return (int(p[2]) << 16) | (int(p[1]) << 8) | int(p[0])


def lum(p):
    return ((p & 0xFF) + ((p >> 8) & 0xFF) + ((p >> 16) & 0xFF)) // 3


def ref_scan_row_bar(img, W, H, y, min_run):
    if y < 0 or y >= H:
        return None
    ls = [lum(px(img, y, x)) for x in range(W)]
    minL, maxL = min(ls), max(ls)
    if maxL - minL < 40:
        return None
    thr = minL + (maxL - minL) * 0.55
    maxGap = max(6, ahk_round(W * 0.06))
    bestStart, bestLen, spanStart, spanEnd, gap = -1, 0, -1, -1, 0
    for x in range(W):
        if ls[x] > thr:
            if spanStart < 0:
                spanStart = x
            spanEnd, gap = x, 0
        elif spanStart >= 0:
            gap += 1
            if gap > maxGap:
                if spanEnd - spanStart + 1 > bestLen:
                    bestLen, bestStart = spanEnd - spanStart + 1, spanStart
                spanStart = spanEnd = -1
                gap = 0
    if spanStart >= 0 and spanEnd - spanStart + 1 > bestLen:
        bestLen, bestStart = spanEnd - spanStart + 1, spanStart
    if bestLen < min_run:
        return None
    return LEFT + bestStart, bestLen


def ref_find_bar_relative(img, W, row):
    ls = [lum(px(img, row, x)) for x in range(W)]
    s, mx = sum(ls), max(ls)
    avg = s // W
    thr = max(30, (mx - avg) * 35 // 100) + avg
    if mx < thr:
        return None
    bestW, bestS, bestE, runS, runE, gap = 0, -1, -1, -1, -1, 0
    for x in range(W):
        if ls[x] >= thr:
            if runS < 0:
                runS = x
            runE, gap = x, 0
        elif runS >= 0:
            gap += 1
            if gap > 4:
                if runE - runS + 1 > bestW:
                    bestW, bestS, bestE = runE - runS + 1, runS, runE
                runS, gap = -1, 0
    if runS >= 0 and runE - runS + 1 > bestW:
        bestW, bestS, bestE = runE - runS + 1, runS, runE
    if bestW < 8 or bestW > W * 0.6:
        return None
    return bestS, bestE


def ref_find_fish_relative(img, L, R, row):
    if R - L < 20:
        return -1
    ps = [px(img, row, x) for x in range(L, R + 1)]
    n = len(ps)
    mB = sum(p & 0xFF for p in ps) // n
    mG = sum((p >> 8) & 0xFF for p in ps) // n
    mR = sum((p >> 16) & 0xFF for p in ps) // n
    dd = [abs((p & 0xFF) - mB) + abs(((p >> 8) & 0xFF) - mG) + abs(((p >> 16) & 0xFF) - mR) for p in ps]
    thr = max(16, (sum(dd) // n) * 3)
    best, bS, bE, runS, runE, runSum = 0, -1, -1, -1, -1, 0
    for i, d in enumerate(dd):
        x = L + i
        if d >= thr:
            if runS < 0:
                runS, runSum = x, 0
            runE = x
            runSum += d
        elif runS >= 0:
            if runE - runS + 1 <= 25 and runSum > best:
                best, bS, bE = runSum, runS, runE
            runS = -1
    if runS >= 0 and runE - runS + 1 <= 25 and runSum > best:
        best, bS, bE = runSum, runS, runE
    return -1 if bS < 0 else LEFT + (bS + bE) / 2


def ref_hit(o, p, tol):
    b, g, r = p & 0xFF, (p >> 8) & 0xFF, (p >> 16) & 0xFF
    return any(abs(r - int(o.r[i])) <= tol and abs(g - int(o.g[i])) <= tol and abs(b - int(o.b[i])) <= tol for i in range(o.n))


def ref_center_x(img, W, H, o, tol, y, xf, xt):
    if o.n < 1 or y < 0 or y >= H:
        return -1
    xf, xt = max(0, xf), min(W - 1, xt)
    rs = re_ = -1
    for x in range(xf, xt + 1):
        if ref_hit(o, px(img, y, x), tol):
            if rs < 0:
                rs = x
            re_ = x
        elif rs >= 0 and x - re_ > 4:
            break
    return -1 if rs < 0 else LEFT + (rs + re_) / 2


def ref_fish_line_visible(img, W, H, o, tol, row):
    x = 0
    while x < W:
        if ref_hit(o, px(img, row, x), tol):
            s = x
            while x < W and ref_hit(o, px(img, row, x), tol):
                x += 1
            ln = x - s
            if ln > 25:
                continue
            cx = s + ln // 2
            hits = sum(1 for i in range(1, 8) if ref_hit(o, px(img, min(math.floor(H * (i * 2 - 1) / 14), H - 1), cx), tol))
            if hits >= 5:
                return True
            continue
        x += 1
    return False


def ref_track_run_at(img, W, row):
    ls = [lum(px(img, row, x)) for x in range(W)]
    hist = [0] * 64
    for v in ls:
        hist[v // 4] += 1
    acc = med = 0
    for b in range(64):
        acc += hist[b]
        if acc >= W // 2:
            med = b * 4 + 2
            break
    thr = max(med * 2, med + 15)
    bestLen, bestS, runS, runE = 0, -1, -1, -1
    for x in range(W + 1):
        on = x < W and ls[x] > thr
        if on:
            if runS < 0:
                runS = x
            runE = x
        elif runS >= 0 and (x - runE > 20 or x == W):
            if runE - runS + 1 > bestLen:
                bestLen, bestS = runE - runS + 1, runS
            runS = -1
    if bestS < 0 or bestLen < 40:
        return None
    return bestS, bestS + bestLen - 1


def ref_line_list(img, W, H):
    hits = [0] * W
    rows = 0
    for y in range(0, H, 3):
        prev = None
        for x in range(W):
            p = px(img, y, x)
            cur = (p & 0xFF) + ((p >> 8) & 0xFF) + ((p >> 16) & 0xFF)
            if prev is not None and abs(cur - prev) > 54:
                hits[x] += 1
            prev = cur
        rows += 1
    need = max(2, ahk_round(rows * 0.5))
    out, s, p = [], -1, -1
    for x in range(1, W):
        if hits[x] >= need:
            if s < 0:
                s = p = x
            elif x - p <= 3:
                p = x
            else:
                out.append((s + p) // 2)
                s = p = x
    if s >= 0:
        out.append((s + p) // 2)
    return out


def ref_fish_band(img, W, H, last_fish):
    ys = [min(math.floor(H * (i * 2 - 1) / 14), H - 1) for i in range(1, 8)]
    off = max(10, ahk_round(W * 0.025))
    xf, xt = off, W - off - 1
    means, sds = {}, {}
    for x in range(xf - off, xt + off + 1):
        ls = [lum(px(img, y, x)) for y in ys]
        m = sum(ls) / len(ls)
        means[x] = m
        sds[x] = math.sqrt(sum((v - m) ** 2 for v in ls) / len(ls))
    bestC, bestScore, bandStart = -1, -1, -1
    for x in range(xf, xt + 2):
        ok = False
        if x <= xt and sds[x] <= 25:
            dl, dr = means[x] - means[x - off], means[x] - means[x + off]
            if min(abs(dl), abs(dr)) >= 8 and ((dl > 0) == (dr > 0)):
                ok = True
        if ok:
            if bandStart < 0:
                bandStart = x
        elif bandStart >= 0:
            w = x - bandStart
            if 5 <= w <= 14:
                c = ahk_round(bandStart + w / 2)
                pk = min(abs(means[c] - means[c - off]), abs(means[c] - means[c + off]))
                score = (100000 - abs(LEFT + c - last_fish)) if last_fish >= 0 else pk
                if score > bestScore:
                    bestScore, bestC = score, c
            bandStart = -1
    return -1 if bestC < 0 else LEFT + bestC


def ref_pc_row_run(hits):
    w = len(hits)

    def find(start, n, want):
        for i in range(max(0, n)):
            if start + i >= w:
                return -1
            if hits[start + i] == want:
                return i
        return -1

    lo = hi = -1
    x = 0
    while x < w:
        i = find(x, w - x, True)
        if i < 0:
            break
        rs = x + i
        re_ = rs
        while True:
            j = find(re_ + 1, w - re_ - 1, False)
            if j < 0:
                re_ = w - 1
                break
            re_ += j
            k = find(re_ + 1, min(3, w - re_ - 1), True)
            if k < 0 or k > 2:
                break
            re_ += 1 + k
        if re_ - rs + 1 > hi - lo + 1:
            lo, hi = rs, re_
        x = re_ + 2
    return (lo, hi) if lo >= 0 else None


# ------------------------------------------------------------------------------- tests --

SEEDS = range(400)


def _cases():
    for s in SEEDS:
        rng = np.random.default_rng(s)
        W = int(rng.integers(90, 400))
        H = int(rng.integers(8, 50))
        yield rng, W, H, frame(rng, W, H)


def test_scan_row_bar_and_calibrate():
    for rng, W, H, img in _cases():
        v = vision(img, cfg())
        for y in (0, H // 2, H - 1):
            want = ref_scan_row_bar(img, W, H, y, 6)
            got = (v.RunLeft, v.RunWidth) if v.scan_row_bar(y, 6) else None
            assert got == want, (W, H, y, got, want)


def test_bar_relative_and_fish_relative():
    for rng, W, H, img in _cases():
        v = vision(img, cfg())
        v.BarScanRow = int(rng.integers(0, H))
        want = ref_find_bar_relative(img, W, v.BarScanRow)
        ok = v.find_bar_relative()
        assert (ok and (v.RelBarL, v.RelBarR)) == (want or False), ((v.RelBarL, v.RelBarR), want)
        if ok:
            assert v.find_fish_relative() == ref_find_fish_relative(img, v.RelBarL, v.RelBarR, v.RelBarRow)


def test_color_center_and_fish_line():
    for rng, W, H, img in _cases():
        c = cfg(FishBarColorTolerance=int(rng.integers(0, 20)))
        v = vision(img, c)
        o = colors.parse(c.FishColor)
        for y in (0, H // 3, H - 1):
            x0, x1 = int(rng.integers(-20, W)), int(rng.integers(0, W + 20))
            assert v.color_center_x(o, c.FishBarColorTolerance, y, x0, x1) == ref_center_x(img, W, H, o, c.FishBarColorTolerance, y, x0, x1)
        v.BarScanRow = int(rng.integers(0, H))
        assert v.fish_line_visible() == ref_fish_line_visible(img, W, H, o, c.FishBarColorTolerance, v.BarScanRow)


def test_track_run_at():
    for rng, W, H, img in _cases():
        v = vision(img, cfg())
        for y in (1, H // 2):
            if W >= 40:
                assert v.track_run_at(y) == ref_track_run_at(img, W, y)


def test_line_list():
    for rng, W, H, img in _cases():
        v = vision(img, cfg(ControlMode="Lines"))
        v.line_scan()
        assert v.LineList == ref_line_list(img, W, H)


def test_fish_band():
    for rng, W, H, img in _cases():
        v = vision(img, cfg())
        last = -1 if rng.random() < 0.5 else LEFT + float(rng.integers(0, W))
        v.LastFishX = last
        assert v.find_fish_band(0, W - 1) == ref_fish_band(img, W, H, last)


def test_pc_row_run():
    rnd = random.Random(7)
    for _ in range(3000):
        n = rnd.randint(1, 80)
        p = rnd.random()
        hits = [rnd.random() < p for _ in range(n)]
        assert perfect_cast.row_run(np.array(hits)) == ref_pc_row_run(hits), hits


def test_ui_edge_frac():
    for rng, W, H, img in _cases():
        v = vision(img, cfg())
        ui = UiEdge(v)
        ui.configure(1440, "None")
        for r in (2, 5, H + 10, H + 35):
            want = 0.0
            if 2 <= r <= H + 35 and W >= 8:
                n = hit = 0
                for x in range(0, W, 8):
                    a = img[r - 2, x, :3].astype(int).sum() // 3
                    b = img[r + 2, x, :3].astype(int).sum() // 3
                    hit += abs(a - b) >= 20
                    n += 1
                want = hit / n
            assert abs(ui.frac(r, 8) - want) < 1e-12


def test_ahk_round():
    assert [ahk_round(x) for x in (0.5, 1.5, 2.5, -0.5, -2.5, 2.4999)] == [1, 2, 3, -1, -3, 2]


def test_color_first_last_and_spread():
    for rng, W, H, img in _cases():
        c = cfg()
        v = vision(img, c)
        o = colors.parse("0xF1F1F1,0x848587")
        tol = int(rng.integers(0, 10))
        y = int(rng.integers(0, H))
        x0, x1 = int(rng.integers(-10, W)), int(rng.integers(0, W + 10))
        lo, hi = max(0, x0), min(W - 1, x1)
        hits = [x for x in range(lo, hi + 1) if ref_hit(o, px(img, y, x), tol)]
        assert v.color_first_x(o, tol, y, x0, x1) == (LEFT + hits[0] if hits else -1)
        assert v.color_last_x(o, tol, y, x0, x1) == (LEFT + hits[-1] if hits else -1)
        e, fcx = int(rng.integers(0, W)), int(rng.integers(0, W))
        a, b = max(0, e - 120), min(W, e - 6)
        ya, yb = (H // 3, H) if H < 22 else (8, 22)
        sums = [[sum(int(img[18 + yy, x, ch]) for yy in range(ya, yb, 2)) for ch in (2, 1, 0)]
                for x in range(a, b, 2) if abs(x - fcx) > 14]
        want = -1 if len(sums) < 10 else sum(max(s[i] for s in sums) - min(s[i] for s in sums) for i in range(3)) / 7
        assert v.col_spread(e - 120, e - 6, fcx) == want


def test_twig_label_scan(monkeypatch):
    from deepfish import twig
    for s in range(60):
        rng = np.random.default_rng(1000 + s)
        ww, wh = 1280, 720
        w, h = ahk_round(ww * 0.20), ahk_round(wh * 0.41)
        img = np.zeros((h, w, 4), np.uint8)
        img[..., :3] = rng.integers(0, 256, (h, w, 3))
        img[: int(h * 0.17), : int(w * rng.random())] = 240
        monkeypatch.setattr(twig.capture, "grab", lambda *a, _i=img: _i)
        got = twig.twig_prompt((0, 0), ww, wh)
        # literal loop
        x0, y0 = ahk_round(ww * 0.40), ahk_round(wh * 0.17)
        pbH = ahk_round(h * 0.17)
        white = 0
        for y in range(0, pbH, 2):
            for x in range(0, w, 2):
                p = img[y, x, :3].astype(int)
                if p.min() > 225 and p.max() - p.min() < 30:
                    white += 1
        if white * 4 < (pbH * w) * 0.04:
            assert got is None
            continue
        yb, half = ahk_round(h * 0.878), w // 2
        lN = rN = lS = rS = yS = 0
        for y in range(yb, h, 2):
            for x in range(3, w - 3, 2):
                if img[y, x, :3].max() > 185:
                    dark = any((img[y, x + d, :3] < 70).all() for d in (-3, -2, -1, 1, 2, 3))
                    if dark:
                        if x < half:
                            lN, lS = lN + 1, lS + x
                        else:
                            rN, rS = rN + 1, rS + x
                        yS += y
        slot = ((h - yb) * half) * 0.035
        if lN * 4 < slot or rN * 4 < slot:
            assert got is None
        else:
            assert got == (x0 + ahk_round(lS / lN), x0 + ahk_round(rS / rN), y0 + ahk_round(yS / (lN + rN)))


def test_cast_bar_fill_columns():
    """The white-fill bottom walk in PerfectTrackFrame (gaps of up to 16 rows bridged)."""
    rnd = random.Random(3)
    for _ in range(2000):
        h = rnd.randint(5, 120)
        col = [rnd.random() < 0.3 for _ in range(h)]
        top = next((i for i, c in enumerate(col) if c), None)
        if top is None:
            continue
        # literal
        cb, y = top - 1, top
        while True:
            k = next((i for i in range(min(17, h - y)) if col[y + i]), -1)
            if k < 0 or k > 16:
                break
            y += k
            j = next((i for i in range(h - y - 1) if not col[y + 1 + i]), -1)
            if j < 0:
                cb = h - 1
                break
            cb = y + j
            y = cb + 1
        # port (same code path as PerfectCast.track_frame)
        arr = np.array(col)
        pcb, py = top - 1, top
        while True:
            seg = np.flatnonzero(arr[py:min(h, py + 17)])
            if not seg.size:
                break
            py += int(seg[0])
            miss = np.flatnonzero(~arr[py + 1:])
            if not miss.size:
                pcb = h - 1
                break
            pcb = py + int(miss[0])
            py = pcb + 1
        assert pcb == cb
