import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish.tracking import Track  # noqa: E402


def test_follows_motion_and_estimates_velocity():
    t = Track()
    for i in range(60):
        assert t.update(i / 60, [100 + 300 * i / 60])
    assert abs(t.pos(59 / 60) - (100 + 300 * 59 / 60)) < 2
    assert abs(t.v - 300) < 15


def test_ignores_one_frame_outlier():
    t = Track()
    for i in range(30):
        t.update(i / 60, [500])
    assert not t.update(30 / 60, [900])        # sparkle / decoy far away
    assert abs(t.pos(30 / 60) - 500) < 1
    assert t.update(31 / 60, [500, 880])      # picks the near one
    assert abs(t.pos(31 / 60) - 500) < 1


def test_reacquires_real_jump():
    t = Track(confirm=3)
    for i in range(30):
        t.update(i / 60, [500])
    for k in range(3):
        t.update((30 + k) / 60, [900])
    assert abs(t.pos(32 / 60) - 900) < 1


def test_coasts_then_reports_lost():
    t = Track(coast=0.25)
    for i in range(30):
        t.update(i / 60, [200 + i])
    t.update(30 / 60 + 0.1, [])
    assert t.valid and t.pos(0.6) > 200
    t.update(30 / 60 + 0.4, [])
    assert not t.valid and t.pos(1.0) == -1


def test_reacquires_a_fast_moving_fish():
    """A fish that jumps away and keeps moving fast (25 px a frame) is taken over within a few
    frames, with its speed, instead of holding the old spot (the 'goes left' bug)."""
    from deepfish.tracking import Track
    tr = Track(0.65, 0.18, 45, 0.25)
    t = 0.0
    for _ in range(10):
        tr.update(t, [1016.0])
        t += 1 / 30
    x = 880.0
    took = None
    for k in range(8):
        tr.update(t, [x])
        if took is None and abs(tr.pos(t) - x) < 15:
            took = k
        x -= 25
        t += 1 / 30
    assert took is not None and took <= 3, took
    assert tr.v < -300  # moving left fast, like the fish


def test_still_ignores_flicker():
    from deepfish.tracking import Track
    tr = Track(0.65, 0.18, 45, 0.25)
    t = 0.0
    for k in range(30):
        cands = [500.0] + ([200.0 + 40 * k] if k % 2 else [])  # a decoy somewhere new each time
        tr.update(t, cands)
        assert abs(tr.pos(t) - 500) < 10
        t += 1 / 30
