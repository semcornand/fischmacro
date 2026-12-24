"""Splitbranch Twig: detect the "pick a fish" prompt and click through its two choices
(TwigPrompt / TwigMaybePick)."""
import numpy as np

from . import capture
from .util import ahk_round


def twig_prompt(origin, ww, wh):
    """TwigPrompt() -> (left_x, right_x, label_y) in client coords, or None."""
    w, h = ahk_round(ww * 0.20), ahk_round(wh * 0.41)
    if w < 60 or h < 60:
        return None
    x0, y0 = ahk_round(ww * 0.40), ahk_round(wh * 0.17)
    img = capture.grab(origin[0] + x0, origin[1] + y0, w, h)[..., :3].astype(np.int16)

    # A white title band in the top 17 %.
    pb_h = ahk_round(h * 0.17)
    top = img[0:pb_h:2, 0:w:2]
    mx, mn = top.max(axis=2), top.min(axis=2)
    white = int(((mn > 225) & ((mx - mn) < 30)).sum())
    if white * 4 < (pb_h * w) * 0.04:
        return None

    # Bright label text next to dark pixels, near the bottom, split into left and right halves.
    yb = ahk_round(h * 0.878)
    half = w // 2
    band = img[yb:h]
    dark = (band < 70).all(axis=2)
    bright = band.max(axis=2) > 185
    rows = np.arange(0, h - yb, 2)
    xs = np.arange(3, w - 3, 2)
    near_dark = np.zeros((rows.size, xs.size), dtype=bool)
    for d in (1, 2, 3):
        near_dark |= dark[np.ix_(rows, xs - d)] | dark[np.ix_(rows, xs + d)]
    hit = bright[np.ix_(rows, xs)] & near_dark
    hy, hx = np.nonzero(hit)
    px_x, px_y = xs[hx], rows[hy] + yb
    left = px_x < half
    l_n, r_n = int(left.sum()), int((~left).sum())
    l_sum, r_sum = int(px_x[left].sum()), int(px_x[~left].sum())
    y_sum = int(px_y.sum())
    slot = ((h - yb) * half) * 0.035
    if l_n * 4 < slot or r_n * 4 < slot:
        return None
    return (x0 + ahk_round(l_sum / l_n), x0 + ahk_round(r_sum / r_n), y0 + ahk_round(y_sum / (l_n + r_n)))
