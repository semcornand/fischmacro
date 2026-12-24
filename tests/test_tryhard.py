"""Tryhard Rod detection on a real in-game frame (1041x675 window, fish inside the bar)."""
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish.config import PROFILE_FIELDS  # noqa: E402
from deepfish.util import ahk_round  # noqa: E402
from deepfish.vision import Vision  # noqa: E402

FIX = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "tryhard_real_frame.npz"))


def _vision(dx=0, noise=0, seed=0):
    cfg = SimpleNamespace(**{k: d for _, k, d, _t in PROFILE_FIELDS})
    cfg.SpecialRod, cfg.ControlMode, cfg.ColorSlack = "Tryhard Rod", "Precision", 6
    W, H, y0 = int(FIX["W"]), int(FIX["H"]), int(FIX["y0"])
    v = Vision(cfg)
    L, R, T, B = W / 3.3160, W / 1.4317, H / 1.1871, H / 1.1512
    v.setup((0, 0), W, H, L, R, T, B)
    strip = np.roll(FIX["strip"], dx, axis=1).astype(float)
    if noise:
        strip[..., :3] += np.random.default_rng(seed).normal(0, noise, strip[..., :3].shape)
    strip = np.clip(strip, 0, 255).astype(np.uint8)
    top = ahk_round(T) - 18 - y0
    v.set_frame(strip[top:top + v.CaptureH + 38, ahk_round(L):ahk_round(L) + v.CaptureW])
    return v


def test_wide_strip_finds_only_the_marker_on_real_frame():
    from deepfish.engine import fish_bar_geometry, tryhard_fish_candidates
    cfg = SimpleNamespace(**{k: d for _, k, d, _t in PROFILE_FIELDS})
    cfg.SpecialRod, cfg.ControlMode, cfg.ColorSlack, cfg.EnhancedDetection = "Tryhard Rod", "Precision", 6, True
    W, H, y0 = int(FIX["W"]), int(FIX["H"]), int(FIX["y0"])
    v = Vision(cfg)
    geo = fish_bar_geometry(cfg, W, H)
    v.setup((0, 0), W, H, *geo)
    top = ahk_round(geo[2]) - 18 - y0
    v.set_frame(FIX["strip"][top:top + v.CaptureH + 38, ahk_round(geo[0]):ahk_round(geo[0]) + v.CaptureW])
    assert v.bar_present() and abs(v.RunLeft - 487) <= 3
    cands, _ = tryhard_fish_candidates(v)
    assert abs(cands[0] - 537) <= 3, cands  # the marker, listed first


def test_bar_found_on_real_frame():
    v = _vision()
    assert v.bar_present()
    assert abs(v.RunLeft - 487) <= 3 and abs(v.RunWidth - 100) <= 4


def test_fish_marker_found_by_stripe_detector():
    for dx in (0, -100, 80):
        v = _vision(dx)
        cands = v.stripe_candidates()
        assert any(abs(c - (537 + dx)) <= 3 for c in cands), (dx, cands)
        assert not any(abs(c - (498 + dx)) <= 3 or abs(c - (574 + dx)) <= 3 for c in cands)  # not the arrows


def test_noisy_real_frame():
    hits = 0
    for seed in range(10):
        v = _vision(-40, noise=10, seed=seed)
        bar = (v.RunLeft, v.RunWidth) if v.bar_present() else v.tryhard_denoised_bar()
        fish_ok = any(abs(c - 497) <= 3 for c in v.stripe_candidates())
        hits += bool(bar and abs(bar[0] - 447) <= 8 and fish_ok)
    assert hits >= 9, hits


def test_snow_video_frames():
    """Frames from a real Tryhard fight over snow, where the original's track test rejected the bar."""
    from deepfish.engine import fish_bar_geometry
    d = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "tryhard_snow_video.npz"))
    W, H, y0 = int(d["W"]), int(d["H"]), int(d["y0"])
    for strip, (bl, bw, fish) in zip(d["strips"], d["truth"]):
        cfg = SimpleNamespace(**{k: dv for _, k, dv, _t in PROFILE_FIELDS})
        cfg.SpecialRod, cfg.ControlMode, cfg.ColorSlack, cfg.EnhancedDetection = "Tryhard Rod", "Precision", 6, True
        v = Vision(cfg)
        geo = fish_bar_geometry(cfg, W, H)
        v.setup((0, 0), W, H, *geo)
        top = ahk_round(geo[2]) - 18 - y0
        v.set_frame(strip[top:top + v.CaptureH + 38, ahk_round(geo[0]):ahk_round(geo[0]) + v.CaptureW])
        bar = (v.RunLeft, v.RunWidth) if v.bar_present() else v.tryhard_denoised_bar()
        assert bar and abs(bar[0] - bl) <= 4 and abs(bar[1] - bw) <= 6
        from deepfish.engine import tryhard_fish_candidates
        cands, _ = tryhard_fish_candidates(v)
        assert cands and min(abs(c - fish) for c in cands) <= 4, (fish, cands)


def _grab_from(strip, y0, W, H):
    """capture.grab stand-in that reads from a full window with the fixture's rows placed at y0."""
    canvas = np.zeros((H, W, 4), np.uint8)
    canvas[y0:y0 + strip.shape[0], :strip.shape[1]] = strip
    return lambda x, y, w, h: canvas[y:y + h, x:x + w].copy()


def test_solid_detection_on_real_frames():
    """The colour-proof path (solid bar + stripe above the track) on the real screenshot and all
    9 snow-video frames, captured the way the macro captures them (with the taller Tryhard grab)."""
    from deepfish import capture
    from deepfish.engine import fish_bar_geometry, tryhard_detect
    cfg = SimpleNamespace(**{k: d for _, k, d, _t in PROFILE_FIELDS})
    cfg.SpecialRod, cfg.ControlMode, cfg.ColorSlack, cfg.EnhancedDetection = "Tryhard Rod", "Precision", 6, True
    cfg.AutoFindBar, cfg.BarOffsetPct = True, 0
    vid = np.load(os.path.join(os.path.dirname(__file__), "fixtures", "tryhard_snow_video.npz"))
    cases = [(FIX["strip"], int(FIX["y0"]), (487, 100, 537))]
    cases += [(vid["strips"][i], int(vid["y0"]), tuple(vid["truth"][i])) for i in range(len(vid["truth"]))]
    orig = capture.grab
    try:
        for n, (strip, y0, (bl, bw, fx)) in enumerate(cases):
            W, H = 1041, 675
            capture.grab = _grab_from(strip, y0, W, H)
            v = Vision(cfg)
            v.setup((0, 0), W, H, *fish_bar_geometry(cfg, W, H))
            assert v.ExtraTop > 0
            v.capture_strip()
            band = v.marker_band_candidates()
            bar, cands = tryhard_detect(v)
            # the bar is 100 px wide at this window size in every frame (frame 5's hand label of 89 px
            # stopped at a faint mark inside the bar; its pixels show it running 364-463)
            assert bar and abs(bar[0] - bl) <= 4 and abs(bar[1] - 100) <= 6, (n, bar, (bl, bw))
            assert band and any(abs(c - fx) <= 4 for c in band), (n, band, fx)
            assert len(band) <= 2, (n, band)  # nothing else in the scenery taken for the stripe
    finally:
        capture.grab = orig
