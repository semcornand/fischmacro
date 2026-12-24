"""Colour lists ("0xAABBCC,0x112233") and the pixel tests built on them.

Frames are numpy arrays of shape (H, W, 4) in BGRA order, exactly the layout of the
32-bit DIB sections the AHK script captured into (px & 0xFF = blue).
"""
import re

import numpy as np

_SPLIT = re.compile(r"[,;| \t]+")


def col_norm(v):
    """ColNorm(): parse one colour token, -1 if invalid."""
    t = str(v).strip()
    if not t:
        return -1
    had_prefix = False
    if t.startswith("#"):
        t, had_prefix = t[1:], True
    elif t[:2] in ("0x", "0X"):
        t, had_prefix = t[2:], True
    if re.fullmatch(r"[0-9a-fA-F]{6}", t):
        return int(t, 16)
    if not had_prefix and re.fullmatch(r"[0-9]{1,8}", t) and int(t) <= 0xFFFFFF:
        return int(t)
    return -1


class ColorList:
    """ColorListParse() result: parallel r/g/b arrays."""

    __slots__ = ("n", "r", "g", "b", "rgb")

    def __init__(self, s):
        vals = [col_norm(tok) for tok in _SPLIT.split(str(s or ""))]
        vals = [v for v in vals if v >= 0]
        self.n = len(vals)
        self.r = np.array([(v >> 16) & 0xFF for v in vals], dtype=np.int16)
        self.g = np.array([(v >> 8) & 0xFF for v in vals], dtype=np.int16)
        self.b = np.array([v & 0xFF for v in vals], dtype=np.int16)
        self.rgb = vals

    @classmethod
    def one(cls, rgb):
        """BarOneColor()."""
        o = cls("")
        o.n = 1
        o.r = np.array([(rgb >> 16) & 0xFF], dtype=np.int16)
        o.g = np.array([(rgb >> 8) & 0xFF], dtype=np.int16)
        o.b = np.array([rgb & 0xFF], dtype=np.int16)
        o.rgb = [rgb]
        return o

    def hits(self, px, tol):
        """Vectorised ColorListHitPx(): px is (..., >=3) BGRA uint8; returns bool mask."""
        if self.n < 1:
            return np.zeros(px.shape[:-1], dtype=bool)
        b = px[..., 0].astype(np.int16)[..., None]
        g = px[..., 1].astype(np.int16)[..., None]
        r = px[..., 2].astype(np.int16)[..., None]
        m = (np.abs(r - self.r) <= tol) & (np.abs(g - self.g) <= tol) & (np.abs(b - self.b) <= tol)
        return m.any(axis=-1)

    def hit_rgb(self, rgb, tol):
        """ColorListHitPx() for a single 0xRRGGBB value."""
        r, g, b = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
        for i in range(self.n):
            if abs(r - int(self.r[i])) <= tol and abs(g - int(self.g[i])) <= tol and abs(b - int(self.b[i])) <= tol:
                return True
        return False


_cache = {}


def parse(s):
    """Cached ColorListParse()."""
    key = str(s or "")
    o = _cache.get(key)
    if o is None:
        if len(_cache) > 96:
            _cache.clear()
        o = _cache[key] = ColorList(key)
    return o


def col_main(s):
    """ColMain(): first colour of a list as 0xRRGGBB (0 if none)."""
    o = parse(s)
    return o.rgb[0] if o.n else 0


def px_rgb(px):
    """A BGRA pixel -> 0xRRGGBB int (NumGet(...) & 0xFFFFFF)."""
    return (int(px[2]) << 16) | (int(px[1]) << 8) | int(px[0])
