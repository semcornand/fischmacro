"""Pinion's Aria notes: white music notes that fall straight down onto the bar (measured on a real
video: ~0.7 window heights per second, landing at the x they appear at). Catching one (the bar is
under it when it lands) gives extra progress speed."""
import numpy as np

from . import capture
from .util import ahk_round, now


def _groups(idx, gap):
    if idx.size == 0:
        return []
    out, s, p = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - p > gap:
            out.append((s, p))
            s = i
        p = i
    out.append((s, p))
    return out


class NoteTracker:
    def __init__(self):
        self.prev = []  # [(x, y)] bright blobs of the last scan (client coords)
        self.prev_t = 0.0
        self.target = None  # (x, landing time)

    def reset(self):
        self.prev, self.prev_t, self.target = [], 0.0, None

    def scan(self, v, origin):
        """Grab the area above the bar and return falling notes as [(x, seconds to land)]."""
        H = v.WindowHeight
        top = ahk_round(v.FishBarTop - H * 0.58)
        bottom = ahk_round(v.FishBarTop - H * 0.07)  # stop above the fish's bird icon
        if bottom - top < 20:
            return []
        img = capture.grab(origin[0] + ahk_round(v.FishBarLeft), origin[1] + top, v.CaptureW, bottom - top)
        img = img[::2, ::2, :3].astype(np.int16)
        mn, mx = img.min(axis=2), img.max(axis=2)
        mask = (mn >= 195) & (mx - mn <= 60)
        t = now()
        blobs = []
        for s, e in _groups(np.flatnonzero(mask.any(axis=0)), 6):
            if (e - s + 1) * 2 > v.WindowWidth * 0.06:  # too wide for a note
                continue
            rows = np.flatnonzero(mask[:, s:e + 1].any(axis=1))
            blobs.append((v.FishBarLeft + (s + e + 1), top + 2 * (rows[0] + rows[-1]) / 2))
        notes = []
        dt = t - self.prev_t
        if self.prev and 0.005 < dt < 0.25:
            for x, y in blobs:
                best = None
                for px, py in self.prev:
                    if abs(px - x) <= v.WindowWidth * 0.02:
                        speed = (y - py) / dt
                        if speed >= H * 0.25 and (best is None or speed > best):
                            best = speed
                if best:
                    notes.append((x, y, best))
        self.prev, self.prev_t = blobs, t
        # a note's stems show as separate blobs: merge falling blobs close together
        merged = []
        for x, y, sp in sorted(notes):
            if merged and abs(x - merged[-1][0]) <= v.WindowWidth * 0.03 and abs(y - merged[-1][1]) <= H * 0.04:
                mx_, my_, ms_, n = merged[-1]
                merged[-1] = ((mx_ * n + x) / (n + 1), max(my_, y), max(ms_, sp), n + 1)
            else:
                merged.append((x, y, sp, 1))
        return [(x, max(0.0, (v.FishBarTop - y) / sp)) for x, y, sp, _ in merged]

    def update(self, v, origin):
        """Keep the note the bar should go for: the one landing first. Returns its x or None."""
        t = now()
        notes = []
        if t - self.prev_t >= 0.025:  # a scan every 25 ms is plenty (notes fall for ~0.7 s)
            try:
                notes = self.scan(v, origin)
            except Exception:
                notes = []
        if notes:
            x, eta = min(notes, key=lambda n: n[1])
            self.target = (x, t + eta)
        if self.target and t > self.target[1] + 0.15:  # landed (caught or missed)
            self.target = None
        return self.target[0] if self.target else None


def aim_point(fish_x, note_x, bar_w, mode):
    """Where the bar should centre: the fish, moved toward a falling note when both fit in the bar.
    mode: "Keep fish" (default), "Always" (go for the note even if the fish leaves the bar), "Off"."""
    if note_x is None or mode == "Off" or bar_w <= 0:
        return fish_x
    margin = bar_w * 0.12
    span = bar_w - 2 * margin  # fish and note both this far inside the bar's ends
    if abs(note_x - fish_x) <= span:
        return (fish_x + note_x) / 2
    if mode == "Always":
        return note_x
    return fish_x
