"""Replay recorded frames through the real engine fight loop, in real time, and log every decision.

    from replay_fight import replay
    stats = replay(strips, fps=30, geometry=(W, H, left, right, top, bottom), rod="Tryhard Rod")

strips: list of edge buffers ((CaptureH + 38) x CaptureW x 4 BGRA), exactly what the bot captures
(also what --record saves). The input the bot sends doesn't change the recording, so this checks
detection, tracking, hands-off and fight-end decisions, not catching.
"""
import os
import sys
import tempfile
import threading
import time


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import winapi  # noqa: E402
from deepfish.config import Config, IniFile  # noqa: E402
from deepfish.engine import Engine  # noqa: E402


class _Status:
    def __init__(self):
        self.lines = []

    def set(self, *a):
        pass

    def log(self, text):
        self.lines.append(text)


def replay(strips, fps, geometry, rod="None", control="Precision", extra=(), start=0.0):
    W, H, left, right, top, bottom = geometry
    d = tempfile.mkdtemp()
    cfg = Config(d)
    prof = IniFile(cfg.active_profile_file)
    for sec, k, v in (("Minigame", "SpecialRod", rod), ("Minigame", "ControlMode", control),
                      ("General", "RestartDelay", "100")) + tuple(extra):
        prof.write(sec, k, v)
    cfg = Config(d)
    held = {"v": False}
    for k, f in dict(find_roblox=lambda: 1, client_rect=lambda h: (0, 0, W, H), is_active=lambda h: True,
                     window_exists=lambda h: True, lbutton=lambda dn: held.__setitem__("v", dn),
                     rbutton=lambda dn: None, key_tap=lambda k: None, key_down=lambda k: None, key_up=lambda k: None,
                     lbutton_is_down=lambda: held["v"]).items():
        setattr(winapi, k, f)
    eng = Engine(cfg, _Status())
    eng.hwnd = 1
    eng.running = True
    eng.calculations()
    v = eng.v
    v.setup((0, 0), W, H, left, right, top, bottom)
    eng.ui.configure(H, rod)
    t0 = [time.perf_counter()]
    n = len(strips)

    def frame_now():
        i = int((time.perf_counter() - t0[0]) * fps + start * fps)
        if i >= n:
            eng.running = False
            i = n - 1
        return strips[i], i

    log = []

    def cap(origin=None):
        f, i = frame_now()
        v.set_frame(f)
        log_frame[0] = i
    log_frame = [0]
    v.capture_strip = cap
    eng.green_corner = lambda: False

    orig_hands = eng.ui_hands_off

    def hands(do_tick):
        r = orig_hands(do_tick)
        log.append((time.perf_counter() - t0[0], log_frame[0], "handsoff" if r else "ok", eng.bar_trk.valid if hasattr(eng, "bar_trk") else None,
                    eng.fish_trk.pos(time.perf_counter()) if hasattr(eng, "fish_trk") and eng.fish_trk.valid else -1,
                    eng.ui.state, held["v"]))
        return r
    eng.ui_hands_off = hands
    why = {}

    def over(reason):
        why["reason"] = reason
        why["t"] = time.perf_counter() - t0[0]
        why["frame"] = log_frame[0]
        eng.running = False
    eng.over = over
    th = threading.Thread(target=lambda: _safe(eng.fight, 100), daemon=True)
    th.start()
    th.join(n / fps + 5)
    eng.running = False
    return dict(log=log, over=why, status=eng.status.lines)


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception as e:
        if type(e).__name__ != "Stopped":
            import traceback
            traceback.print_exc()
