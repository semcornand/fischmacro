"""The macro loop: StartMacroFlow -> RestartMacro -> cast -> NavigationShakeMode -> BarMinigame
-> BarMinigameOver, with the Manual and Precision/Lines reel controllers.

AHK labels and gotos are mapped to methods; "goto Idle" becomes the Stopped exception.
"""
import math
import time

import numpy as np

from . import capture
from . import winapi as w
from .notes import NoteTracker, aim_point
from .perfect_cast import PerfectCast
from .tracking import Track
from .twig import twig_prompt
from .uiedge import UiEdge
from .util import ahk_round, clamp_pct, median_of, now, tick_ms
from .vision import Vision
from . import extra_rods as xr
from .tryhard import tryhard_bar_solid

SUPPORTED_RODS = ("None", "Splitbranch Twig", "Dreambreaker", "Requiem", "Darkheart", "Tryhard Rod",
                  "Pinions Aria", "Halibut Harpoon", "Duskwire", "Milk Rod", "Castbound",
                  "MiguRod", "Remembrance", "Verdant Oath", "Bellona's Waraxe")


def fish_bar_geometry(cfg, ww, wh):
    """Where the minigame strip is read: (left, right, top, bottom) in client pixels.
    The Tryhard track is much wider than the normal bar in some window shapes (14-88 % of the width
    instead of 30-70 %), so with enhanced detection Tryhard reads a wider strip and finds the
    track's real ends itself."""
    left, right = ww / 3.3160, ww / 1.4317
    if cfg.SpecialRod == "Tryhard Rod" and getattr(cfg, "EnhancedDetection", False):
        left, right = ww * 0.06, ww * 0.94
    dy = wh * bar_offset_pct(cfg) / 100  # where the bar finder found the bar (0 = the usual spot)
    return left, right, wh / 1.1871 + dy, wh / 1.1512 + dy


def bar_offset_pct(cfg):
    """The saved vertical bar offset (% of the window height), only used with the bar finder on."""
    if not (getattr(cfg, "EnhancedDetection", False) and getattr(cfg, "AutoFindBar", False)):
        return 0.0
    try:
        return max(-15.0, min(10.0, float(getattr(cfg, "BarOffsetPct", 0) or 0)))
    except (TypeError, ValueError):
        return 0.0


def tryhard_detect(v, expect_w=None, near_bar=None):
    """Enhanced Tryhard detection for one frame -> (bar (left, width) or None, fish candidates).
    The solid-colour bar and the stripe above the track come first (scenery can't fake them),
    the older colour-based detection is the fallback."""
    bar = tryhard_bar_solid(v, expect_w, near_bar)
    if bar is None:
        bar = (v.TryBarL, v.TryBarW) if v.bar_present() else v.tryhard_denoised_bar()
    band = v.marker_band_candidates()
    cands, fx = tryhard_fish_candidates(v)
    if band:
        cands = band  # seen above the track: the most reliable reading
    elif not cands and fx >= 0:
        cands = [fx]
    return bar, cands


def tryhard_fish_candidates(v):
    """Enhanced Tryhard fish: dark stripes that poke out above the track, inside the track's ends.
    Returns (candidates, the original detector's guess)."""
    fx = v.get_fish_pos()
    lo = v.TryTrackL if v.TryTrackL >= 0 else -1e9
    hi = v.TryTrackR if v.TryTrackR >= 0 else 1e9
    cands = [c for c in v.stripe_candidates(sticks_out=True) if lo <= c <= hi]
    if fx >= 0 and not (lo <= fx <= hi and v.marker_red(int(round(fx - v.FishBarLeft)))):
        fx = -1
    if fx >= 0 and all(abs(fx - c) > 6 for c in cands):
        cands.append(fx)  # e.g. the marker right at the bar's edge, where the stripe test can't see it
    return cands, fx


class Stopped(Exception):
    pass


def _failsafe_secs(limit):
    """A once-a-second counter that fires when count >= limit."""
    return max(1, math.ceil(limit))


class Engine:
    def __init__(self, cfg, status):
        self.cfg = cfg
        self.status = status
        self.v = Vision(cfg)
        self.ui = UiEdge(self.v)
        self.pc = PerfectCast(self)
        self.notes = NoteTracker()
        self.running = False
        self.hwnd = 0
        self.WindowLeft = self.WindowTop = self.WindowWidth = self.WindowHeight = 0
        self.CastFailCount = 0
        self.ForceReEquip = False
        self.RodEquippedOnce = False
        self.MgCastCharged = False
        self.CastHolding = False
        self.PrecisionDown = False
        self.PrecisionDownAt = self.PrecisionUpAt = self.PrecisionResendAt = 0.0
        self.PressVel0 = self.PressFixAt = 0.0
        self.PressX0 = self.PressXNow = None
        self.DutyAcc, self.DutyT = 0.0, 0.0
        self.CastBlindN = 0
        self.dtP = 0.0
        self.catches = 0
        self.TwigLastCheck = 0.0
        self._next_tick = 0.0
        self._run_start = 0.0
        self.recorder = None
        self._last_cands = ([], [])
        self._gate_ok_at = 0.0
        self._geo_key = None
        self._find = {"next": 0.0, "last": None, "since": 0.0}

    # ------------------------------------------------------------------------- input --

    def lbutton(self, down):
        w.lbutton(down)

    def rbutton(self, down):
        w.rbutton(down)

    def key(self, name):
        w.key_tap(name)

    def move_client(self, x, y):
        ox, oy = self.client_origin()
        w.mouse_move_screen(ox + ahk_round(x), oy + ahk_round(y))

    def release_all(self):
        if not self.CastHolding:
            self.lbutton(False)
        self.rbutton(False)
        w.key_up("shift")

    # ------------------------------------------------------------------- flow control --

    def check(self):
        """Loop head: honour Stop, and run the once-a-second runtime/focus timer."""
        if not self.running:
            raise Stopped()
        if now() >= self._next_tick:
            self._next_tick = now() + 1.0
            self._runtime_tick()
            if not self.running:
                raise Stopped()

    def sleep(self, ms):
        """AHK Sleep, stopping early if the macro is stopped."""
        end = now() + max(0.0, ms) / 1000.0
        while True:
            self.check()
            left = end - now()
            if left <= 0:
                if ms <= 0:
                    time.sleep(0)
                return
            time.sleep(min(left, 0.05))

    def _runtime_tick(self):
        """The `runtime` timer: show the clock, and pause/re-focus if Roblox lost focus."""
        el = int(now() - self._run_start)
        self.status.set("runtime", "Runtime: %dh %dm %ds" % (el // 3600, el // 60 % 60, el % 60))
        self.geometry_check()
        if w.is_active(self.hwnd):
            return
        self.release_all()
        self.PrecisionDown = False
        while self.running and not w.is_active(self.hwnd):
            if not w.window_exists(self.hwnd):
                self.hwnd = w.find_roblox()
                if not self.hwnd:
                    self.status.set("runtime", "Waiting for the Roblox window to come back...")
                    time.sleep(1)
                    continue
            w.activate(self.hwnd, 1.0)
            self.status.set("runtime", "Reclaiming focus - Roblox was not in front")
            if not w.is_active(self.hwnd):
                time.sleep(0.1)

    # ------------------------------------------------------------------------ geometry --

    def client_origin(self):
        x, y, _, _ = w.client_rect(self.hwnd)
        return x, y

    def geometry_check(self):
        """Re-measure when the Roblox window changed size, or Roblox was restarted (new window).
        Moving the window needs nothing: every capture reads the window's position afresh."""
        if self.hwnd and not w.window_exists(self.hwnd):
            self.hwnd = w.find_roblox()
        if not self.hwnd:
            return False
        _, _, ww, wh = w.client_rect(self.hwnd)
        if ww < 100 or wh < 100:  # minimised: keep the last good sizes
            return False
        key = (self.hwnd, ww, wh)
        if key == self._geo_key:
            return False
        old = self._geo_key
        self.calculations()
        if old is not None:
            self.status.log("Roblox window changed (%dx%d -> %dx%d) - re-measured everything."
                            % (old[1], old[2], ww, wh))
            self._reset_trackers()
        return True

    def _reset_trackers(self):
        for name in ("fish_trk", "bar_trk"):
            t = getattr(self, name, None)
            if t is not None and hasattr(t, "reset"):
                t.reset()
        self.bar_w_ring = []
        self.ui.reset()

    def calculations(self):
        """Calculations: every region is a fraction of the Roblox client area."""
        if not self.hwnd:
            self.hwnd = w.find_roblox()
        cfg = self.cfg
        self.WindowLeft, self.WindowTop, ww, wh = w.client_rect(self.hwnd)
        self._geo_key = (self.hwnd, ww, wh)
        self.WindowWidth, self.WindowHeight = ww, wh
        self.CameraCheck = (ww / 2.8444, wh / 1.28, ww / 1.5421, wh)
        cl = ww * clamp_pct(cfg.ShakeAreaLeftPct, 0, 99) / 100
        cr = ww * clamp_pct(cfg.ShakeAreaRightPct, 1, 100) / 100
        ct = wh * clamp_pct(cfg.ShakeAreaTopPct, 0, 99) / 100
        cb = wh * clamp_pct(cfg.ShakeAreaBottomPct, 1, 100) / 100
        self.ClickShake = (cl, ct, max(cr, cl + 1), max(cb, ct + 1))
        self.FishBarLeft, self.FishBarRight, self.FishBarTop, self.FishBarBottom = fish_bar_geometry(cfg, ww, wh)
        self.TrackLeft, self.TrackRight = self.FishBarLeft, self.FishBarRight
        self.v.setup((self.WindowLeft, self.WindowTop), ww, wh,
                     self.FishBarLeft, self.FishBarRight, self.FishBarTop, self.FishBarBottom)
        self.ui.configure(wh, cfg.SpecialRod)
        self.ResolutionScaling = 2560 / ww if ww else 1
        self.LookDown = (ww / 2, wh / 4)

    def capture_fish_bar(self):
        """CaptureFishBar: grab the strip and clear the per-frame scan caches."""
        self.v.capture_strip(self.client_origin())
        self.v.new_frame()

    def green_corner(self):
        return self.v.green_corner_present(self.client_origin(), self.WindowWidth, self.WindowHeight)

    # -------------------------------------------------------------------------- start --

    def run(self):
        """Thread body for one Start press."""
        self.running = True
        self._run_start = now()
        self._next_tick = 0.0
        self.RodEquippedOnce = False
        try:
            self.start_macro_flow()
        except Stopped:
            pass
        except Exception:
            self.status.log("Stopped by an error:")
            import traceback
            traceback.print_exc()
        finally:
            self.running = False
            self.idle()

    def stop(self):
        self.running = False

    def idle(self):
        """Idle: let go of everything."""
        self.v.mg_in_play = False
        self.PrecisionDown = False
        self.CastHolding = False
        for _ in range(2):
            self.lbutton(False)
            self.rbutton(False)
        w.key_up("shift")
        self.status.set("task", "Idle - press %s to start" % self.cfg.StartStopKey.upper())
        self.status.set("action", "")

    def start_macro_flow(self):
        cfg = self.cfg
        self.lbutton(False)
        self.rbutton(False)
        w.key_up("shift")
        self.hwnd = w.find_roblox()
        if not self.hwnd:
            self.status.log("Could not find the Roblox game window. Make sure Roblox is running, then try again.")
            raise Stopped()
        w.activate(self.hwnd, 2.0)
        w.maximize(self.hwnd)
        time.sleep(0.3)
        self.calculations()

        if cfg.AutoLowerGraphics:
            self.status.set("task", "Current Task: AutoLowerGraphics")
            self.key("shift")
            self.sleep(cfg.AutoGraphicsDelay)
            w.key_down("shift")
            self.sleep(cfg.AutoGraphicsDelay)
            for i in range(20):
                self.status.set("action", "F10 Count: %d/20" % (i + 1))
                self.key("f10")
                self.sleep(cfg.AutoGraphicsDelay)
            w.key_up("shift")
            self.sleep(cfg.AutoGraphicsDelay)

        if cfg.AutoZoomInCamera and cfg.CastMode != "Perfect":
            self.status.set("task", "Current Task: AutoZoomInCamera")
            self.sleep(cfg.AutoZoomDelay)
            for i in range(20):
                self.status.set("action", "Scroll In: %d/20" % (i + 1))
                w.wheel(1)
                self.sleep(cfg.AutoZoomDelay)
            w.wheel(-1)
            self.sleep(cfg.AutoZoomDelay * 5)

        self.CamModeOn = cfg.AutoEnableCameraMode and not (cfg.TotemAuto or cfg.AquariumAuto or cfg.KeeperAuto)
        if self.CamModeOn:
            self.status.set("task", "Current Task: AutoEnableCameraMode")
            if self._white_in_camera_check():
                d = cfg.AutoCameraDelay
                for k in ("2", "1", cfg.NavigationKey):
                    self.sleep(d)
                    self.key(k)
                self.sleep(d)
                for i in range(10):
                    self.status.set("action", "Right Count: %d/10" % (i + 1))
                    self.key("right")
                    self.sleep(d)
                self.key("enter")
                self.sleep(d)

        while True:
            self.restart_macro()

    def _white_in_camera_check(self):
        """PixelSearch for pure white in the bottom-centre hotbar area."""
        from . import capture
        l, t, r, b = self.CameraCheck
        ox, oy = self.client_origin()
        img = capture.grab(ox + ahk_round(l), oy + ahk_round(t), ahk_round(r - l) + 1, ahk_round(b - t))
        return bool(((img[..., 0] == 255) & (img[..., 1] == 255) & (img[..., 2] == 255)).any())

    # ------------------------------------------------------------------------- cycle --

    def restart_macro(self):
        """RestartMacro: one full cast -> shake -> minigame cycle."""
        cfg = self.cfg
        self.check()
        self.geometry_check()
        self.lbutton(False)
        self.rbutton(False)

        if cfg.AutoLookDownCamera:
            self.status.set("task", "Current Task: AutoLookDownCamera")
            d = cfg.AutoLookDelay
            self.rbutton(False)
            self.sleep(d)
            self.move_client(*self.LookDown)
            self.sleep(d)
            self.rbutton(True)
            self.sleep(d)
            w.mouse_move_rel(0, 10000)
            self.sleep(d)
            self.rbutton(False)
            self.sleep(d)
            self.move_client(*self.LookDown)
            self.sleep(d)

        if cfg.AutoBlurCamera:
            self.status.set("task", "Current Task: AutoBlurCamera")
            self.sleep(cfg.AutoBlurDelay)
            self.key("m")
            self.sleep(cfg.AutoBlurDelay)

        if not self.CamModeOn and cfg.RodSlotKey != "" and not self.RodEquippedOnce:
            self.ForceReEquip = True
        if cfg.RodSlotKey != "" and (self.ForceReEquip or (cfg.UnstickAfter > 0 and self.CastFailCount >= cfg.UnstickAfter)):
            self.status.set("task", "Current Task: Re-equipping Rod (stuck bobber)")
            self.lbutton(False)
            self.rbutton(False)
            self.sleep(120)
            self.key(cfg.BagSlotKey if cfg.BagSlotKey != "" else cfg.RodSlotKey)
            self.sleep(400)
            self.key(cfg.RodSlotKey)
            self.sleep(600)
            self.CastFailCount = 0
            self.ForceReEquip = False
            self.RodEquippedOnce = True

        self.status.set("task", "Current Task: Casting Rod")
        # Never cast twice within 2 s, and make sure the game saw the mouse go up first: a press
        # right after a release (or during the catch animation) is ignored, and the "cast" then
        # becomes a quick useless click.
        gap = 2.0 - (now() - getattr(self, "LastCastAt", 0.0))
        if gap > 0:
            self.sleep(int(gap * 1000))
        self.lbutton(False)
        self.sleep(150)
        hold_ms = max(300, int(cfg.HoldRodCastDuration or 0))
        self.CastHolding = True
        try:
            self.LastCastAt = t0 = now()
            self.lbutton(True)
            if cfg.CastMode == "Perfect":
                if not self.pc.release():
                    left = hold_ms - (now() - t0) * 1000  # a perfect cast that gave up: still a full cast
                    if left > 0:
                        self.sleep(int(left))
                    self.lbutton(False)
            else:
                self.status.set("action", "Casting For %sms" % hold_ms)
                self.sleep(hold_ms)
                self.lbutton(False)
        finally:
            self.CastHolding = False
        self.check()
        self.status.set("action", "Waiting For Bobber (%sms)" % cfg.WaitForBobberDelay)
        self.sleep(cfg.WaitForBobberDelay)

        if cfg.ShakeMode == "Disabled":
            self.bar_minigame()
        else:
            self.navigation_shake()

    def navigation_shake(self):
        """NavigationShakeMode: spam the navigation Enter until the minigame shows up."""
        cfg, v = self.cfg, self.v
        self.status.set("task", "Current Task: Shaking")
        v.mg_in_play = False
        deadline = now() + _failsafe_secs(cfg.NavigationShakeFailsafe)
        attempts = seen = strong_n = 0
        last_hit = 0.0
        shake_start = now()
        while True:
            self.check()
            if now() >= deadline:
                self.CastFailCount += 1
                self.status.log("No minigame detected within %ss of shaking - recasting. (Open the Test tab's "
                                "Live view to see what the bot sees.)" % cfg.NavigationShakeFailsafe)
                return
            self.sleep(cfg.NavigationSpamDelay)
            if cfg.SpecialRod == "Splitbranch Twig":
                self.twig_maybe_pick()
            self.capture_fish_bar()
            hit = v.fish_line_visible()
            if hit:
                seen = 0
            else:
                visible = v.minigame_visible(6)
                enh_on = getattr(cfg, "EnhancedDetection", False)
                if not visible and enh_on and cfg.SpecialRod == "Tryhard Rod":
                    visible = v.tryhard_denoised_bar() is not None
                elif (not visible and enh_on and cfg.ControlMode != "Lines"
                        and cfg.SpecialRod != "Tryhard Rod"):
                    by_colour, by_shape = v.fish_candidates()
                    visible = v.bar_measure() is not None and bool(by_colour or by_shape)
                seen = seen + 1 if visible else 0
                if seen >= 2:
                    hit = True
            if hit:
                last_hit = now()
            elif self._bar_finder(shake_start):
                last_hit, seen, strong_n = 0.0, 0, 0
                continue
            strong = False
            if getattr(cfg, "EnhancedDetection", False):
                strong_n = strong_n + 1 if (hit and self._strong_evidence()) else 0
                strong = strong_n >= 3
            if hit and (strong or self.ui.start_gate()):
                self._gate_ok_at = now()
                return self.bar_minigame()
            # The original restarts the 0.5 s start wait on any missed frame; with enhanced
            # detection, a gap shorter than 150 ms (one noisy frame) doesn't count as "gone".
            if not hit and not (getattr(cfg, "EnhancedDetection", False) and now() - last_hit < 0.15):
                self.ui.phantom_t = 0.0
            attempts += 1
            self.status.set("action", "Attempt Count: %d" % attempts)
            time.sleep(0.001)
            self.key("enter")

    # --------------------------------------------------------------------- bar finder --

    FIND_TOP, FIND_BOTTOM = 0.66, 0.97  # the band of the window searched for the bar

    def _bar_finder(self, shake_start):
        """If the minigame hasn't shown up where it's expected for a while, look for it in a taller
        band of the screen (UI scale, window shape and Roblox updates can put it higher or lower).
        A new height is used once the bar and fish are found there on two scans in a row.
        Returns True when the bar position was changed."""
        cfg = self.cfg
        if not (getattr(cfg, "EnhancedDetection", False) and getattr(cfg, "AutoFindBar", False)):
            return False
        t = now()
        st = self._find
        # Normal shaking can take a few seconds, so only look elsewhere after 2.5 s without a minigame,
        # and at most once a second (a scan costs a few dozen ms).
        if t - shake_start < 2.5 or t < st["next"]:
            return False
        st["next"] = t + 1.0
        v, wh = self.v, self.WindowHeight
        top = ahk_round(wh * self.FIND_TOP)
        bottom = ahk_round(wh * self.FIND_BOTTOM)
        ox, oy = self.client_origin()
        need = v.CaptureH + 38
        band = capture.grab(ox + ahk_round(v.FishBarLeft), oy + top - 18, v.CaptureW, bottom - top + 38)
        saved_top = v.FishBarTop
        cur_top = ahk_round(saved_top)
        step = max(2, v.CaptureH // 2)
        hits = []
        try:
            for y in range(top, bottom - v.CaptureH + 1, step):
                i = y - top
                if i + need > band.shape[0]:
                    break
                v.set_frame(band[i:i + need])
                v.new_frame()
                if self._strong_evidence():
                    hits.append(y)
        finally:
            v.FishBarTop = saved_top
            self.capture_fish_bar()  # back to the normal strip, so nothing from the scan is left over
        if not hits:
            st["last"] = None
            return False
        # the bar shows at a few neighbouring heights; take the middle of the biggest group
        groups, g = [], [hits[0]]
        for y in hits[1:]:
            if y - g[-1] <= step:
                g.append(y)
            else:
                groups.append(g)
                g = [y]
        groups.append(g)
        best = max(groups, key=len)
        y = self._bar_finder_refine(band, top, best[len(best) // 2], step, need)
        if abs(y - cur_top) <= step:  # the usual spot already covers it: nothing to change
            st["last"] = None
            return False
        if st["last"] is None or abs(st["last"] - y) > step:
            st["last"] = y
            st["next"] = now() + 0.15  # confirm quickly, while this minigame is still on screen
            return False
        st["last"] = None
        base_top = wh / 1.1871
        pct = round((y - base_top) / wh * 100, 2)
        cfg.BarOffsetPct = max(-15.0, min(10.0, pct))
        self.calculations()
        self.status.log("Found the minigame bar %d px %s the usual spot - using that from now on "
                        "(saved as Detection > Bar Offset %%)."
                        % (abs(ahk_round(y - base_top)), "below" if y > base_top else "above"))
        try:
            from .config import IniFile
            IniFile(cfg.active_profile_file).write("Detection", "BarOffsetPct", str(cfg.BarOffsetPct))
        except Exception:
            pass
        return True

    def _bar_finder_refine(self, band, top, y0, step, need):
        """Line the strip up with the bar to the pixel: the height where the most strip rows show
        the bar (a strip shifted by d rows only shows it on H - d rows)."""
        v = self.v
        saved_top = v.FishBarTop
        scores = {}
        try:
            for y in range(max(top, y0 - step), y0 + step + 1):
                i = y - top
                if i < 0 or i + need > band.shape[0]:
                    continue
                v.set_frame(band[i:i + need])
                v.new_frame()
                if self.cfg.SpecialRod == "Tryhard Rod":
                    # rows where the dark-red track / red bar spans most of the strip
                    px = v.cap[:v.CaptureH, :v.CaptureW, :3].astype(np.int16)
                    b, g, r = px[..., 0], px[..., 1], px[..., 2]
                    red = (r - np.maximum(g, b) >= 10) & (g < 60) & (b < 60)
                    scores[y] = int((red.mean(axis=1) > 0.5).sum())
                    continue
                m = v.bar_measure()
                if m is None:
                    continue
                l = int(round(m[0] - v.FishBarLeft))
                r = l + int(m[1])
                lum = v.lum[:v.CaptureH, :v.CaptureW].astype(np.int32)
                if l < 1 or r > v.CaptureW - 1:
                    continue
                inside = lum[:, l:r].mean(axis=1)
                outside = np.concatenate((lum[:, :l], lum[:, r:]), axis=1).mean(axis=1)
                scores[y] = int((np.abs(inside - outside) > 25).sum())
        finally:
            v.FishBarTop = saved_top
        if not scores:
            return y0
        top_score = max(scores.values())
        best = [y for y, sc in sorted(scores.items()) if sc == top_score]
        return best[len(best) // 2]

    def twig_maybe_pick(self):
        """TwigMaybePick: answer the Splitbranch Twig fish-choice prompt."""
        if not self.running:
            return
        t = now()
        if self.TwigLastCheck and t - self.TwigLastCheck < 0.30:
            return
        self.TwigLastCheck = t
        geo = (self.client_origin(), self.WindowWidth, self.WindowHeight)
        p = twig_prompt(*geo)
        if not p:
            return
        self.status.set("action", "Splitbranch Twig - choosing a fish")
        save = w.cursor_pos()
        lx, rx, lab_y = p
        icon_y = ahk_round(self.WindowHeight * 0.493)
        for x, y in ((lx, icon_y), (rx, icon_y), (lx, lab_y), (rx, lab_y)):
            if not self.running:
                break
            self.move_client(x, y)
            time.sleep(0.04)
            self.lbutton(True)
            time.sleep(0.04)
            self.lbutton(False)
            time.sleep(0.26)
            if not twig_prompt(*geo):
                break
        w.mouse_move_screen(*save)
        self.TwigLastCheck = now()

    # ---------------------------------------------------------------------- minigame --

    def bar_minigame(self):
        """BarMinigame: measure the bar width, then play."""
        cfg, v = self.cfg, self.v
        v.mg_in_play = True
        self.DbX0, self.DbSeenQ, self.DbMoveQ, self.DbInv = -1, 0.0, 0.0, False
        self.ui.reset()
        v.BarColRing, v.BarColT = [], 0.0
        self.CastFailCount = 0
        self.status.set("task", "Current Task: Calculating Bar Size")
        deadline = now() + _failsafe_secs(cfg.BarCalculationFailsafe)
        while True:
            self.check()
            if cfg.SpecialRod == "Splitbranch Twig":
                self.twig_maybe_pick()
            if now() >= deadline:
                self.CastFailCount += 1
                self.ForceReEquip = True
                self.status.log("The bar was never measured - recasting.")
                return
            self.capture_fish_bar()
            enh = (getattr(cfg, "EnhancedDetection", False) and cfg.ControlMode != "Lines"
                   and cfg.SpecialRod != "Tryhard Rod")

            def bar_width():
                if cfg.SpecialRod == "Tryhard Rod" and getattr(cfg, "EnhancedDetection", False):
                    if v.bar_present():
                        return v.RunWidth
                    m = v.tryhard_denoised_bar()
                    return m[1] if m else None
                if enh:
                    m = v.bar_measure()
                    if m:
                        return m[1]
                return v.RunWidth if v.bar_present() else None

            first = bar_width()
            enh_on = getattr(cfg, "EnhancedDetection", False)
            just_gated = enh_on and now() - self._gate_ok_at < 1.0
            if first is not None and (just_gated or self.ui.start_gate()):
                if cfg.SpecialRod == "Dreambreaker" and not self.DbSeenQ:
                    self.DbSeenQ = now()
                samples = [first]
                # the original waits 9 frames with pauses; enhanced takes 3 back-to-back frames
                # (the fight keeps refining the width) so the bar isn't left to drift at the start
                for _ in range(2 if enh_on else 8):
                    if not enh_on:
                        self.sleep(12)
                    self.capture_fish_bar()
                    wd = bar_width()
                    if wd is not None:
                        samples.append(wd)
                if len(samples) >= 3:
                    return self.fight(median_of(samples))
            time.sleep(0.001)

    def _set_bar_size(self, size):
        self.WhiteBarSize = size
        self.HalfBarSize = size / 2
        inset = min(size * self.cfg.SideBarRatio, (self.TrackRight - self.TrackLeft) * 0.4)
        self.MaxLeftBar = self.TrackLeft + inset
        self.MaxRightBar = self.TrackRight - inset

    def _bar_w_push(self, width):
        """BarWPush(): rolling median of the last five widths."""
        self.BarWRing.append(width)
        if len(self.BarWRing) > 5:
            self.BarWRing.pop(0)
        s = sorted(self.BarWRing)
        self.BarWMed = s[len(s) // 2]

    def fight(self, white_bar_size):
        """BarMinigameSingle + the BarMinigame2 loop."""
        cfg, v, ui = self.cfg, self.v, self.ui
        rod = cfg.SpecialRod
        deadline = now() + _failsafe_secs(cfg.BarCalculationFailsafe)
        self.MgCastCharged = False
        ui.start()
        self.status.set("task", "Current Task: Playing Bar Minigame")
        self.status.set("action", "Bar Size: %s" % white_bar_size)
        self._set_bar_size(white_bar_size)
        self.BarWCal = white_bar_size
        self.SideDelay = self.AnkleBreakDelay = 0.0
        self.DirectionalToggle = "Disabled"
        self.AtLeastFindWhiteBar = False
        self.MaxLeftToggle = self.MaxRightToggle = False
        v.LastBarL = v.LastBarR = -1
        v.LastFishX = -1
        v.RelLock = 0
        v.LineBarW, v.LineBarAge = -1, 99
        v.DarkHoldN, v.DarkFlashing, v.DarkAcc = 0, False, 0.0
        v.BarLiveL = v.BarLiveR = v.BarWLive = -1
        v.BarLiveMiss = v.BarLiveOnlyAt = 0
        self.DutyAvg = 0.5
        self.NoteAcc = self.CtrAcc = self.CtrBias = self.BlindAcc = 0.0
        self.DutyAcc, self.DutyT = 0.0, 0.0
        self.CastBlindN = 0
        v.castbound_reset()
        self.BelLost = self.BelNoStrong = 0
        if hasattr(self, "bel"):
            self.bel.reset()
        self.PrevBarX = self.PrevFishX = -1
        self.PrevSampleT = 0.0
        self.BarVel = self.FishVel = 0.0
        self.PrecisionDown = False
        self.PrecisionResendAt = 0.0
        self.PressVel0 = self.PressFixAt = 0.0
        self.PressX0 = self.PressXNow = None
        self.BarLostAt = 0.0
        self.NoFishAt = 0
        self.FightBarSeen = False
        self.FightT0 = now()
        self._charge_chk_at = 0.0
        self.BarWRing, self.BarWMed = [], 0
        self.BarWOutN, self.BarWOutFirst = 0, 0
        self.enh = bool(getattr(cfg, "EnhancedDetection", False))
        if rod == "Tryhard Rod":  # its fish jumps 30-50 px a frame; tuned on a real 30 fps recording
            self.fish_trk = Track(alpha=0.9, beta=0.35, gate=70, coast=0.25)
        else:
            self.fish_trk = Track(alpha=0.65, beta=0.18, gate=45, coast=0.25)
        self.bar_trk = Track(alpha=0.7, beta=0.2, gate=60, coast=0.25)
        self.notes.reset()
        self.bar_w_ring = []
        v.shake_set_reference()  # the minigame's look now; later frames are matched against it
        if self.recorder:
            self.recorder.start_fight(dict(FishBarLeft=v.FishBarLeft, FishBarTop=v.FishBarTop,
                                           WindowWidth=self.WindowWidth, WindowHeight=self.WindowHeight))
        lost = 0
        self._hands_off_since = 0.0

        while True:
            self.check()
            if now() >= deadline:
                self.CastFailCount += 1
                self.ForceReEquip = True
                return self.over("forcereset")
            time.sleep(0)
            self.capture_fish_bar()
            if ui.tick(self.green_corner) == "gone":
                return self.over("uigone")
            if self.ui_hands_off(False):
                if not self._hands_off_since:
                    self._hands_off_since = now()
                elif now() - self._hands_off_since > 1.5:
                    # the frame never fully disappeared (or never came back): don't wait for the
                    # long failsafe, the minigame is over
                    self._hands_off_since = 0.0
                    return self.over("uigone")
                time.sleep(0.01)
                continue
            self._hands_off_since = 0.0

            if rod == "Bellona's Waraxe":
                done = self._bellona_step()
                if done:
                    return done
                continue

            if self.enh:
                t_meas = now()
                fresh = v.frame_changed()
                found_bar = self._enh_bar(t_meas, fresh)
                enh_fish = self._enh_fish(t_meas, fresh)
                line_seen = enh_fish >= 0
            else:
                found_bar = v.bar_present()
                if found_bar and rod in ("None", "Splitbranch Twig") and self.BarWCal > 0 and v.RunWidth < self.BarWCal * 0.2:
                    found_bar = False
                line_seen = v.fish_line_visible()
            if not found_bar and not line_seen and rod != "Tryhard Rod":
                line_seen = v.find_arrow_x() >= 0
            if not found_bar and not line_seen:
                lost += 1
                if lost == 1:
                    if ui.state != 2:
                        self.cast_charge_check()
                    self.lbutton(False)
                    self.PrecisionDown = False
                    self.BarLostAt = now()
                if self.BarLostAt and now() - self.BarLostAt > 0.75:
                    return self.over("barlost")
                continue
            lost = 0
            self.BarLostAt = 0.0

            if found_bar:
                self.FightBarSeen = True
            elif not self.FightBarSeen and rod != "Tryhard Rod":
                # Not a real minigame yet (a false start right after the cast): clicking now only
                # taps the cast button over and over, too fast to cast. Keep the mouse up, and give
                # up if no bar shows within 2.5 s or the cast power bar appears.
                if self.PrecisionDown or w.lbutton_is_down():
                    self.lbutton(False)
                    self.PrecisionDown = False
                    self.PrecisionUpAt = now()
                if now() - self._charge_chk_at > 0.25:
                    self._charge_chk_at = now()
                    self.cast_charge_check()
                    if self.MgCastCharged:
                        return self.over("false start: the cast bar showed")
                if now() - self.FightT0 > 2.5:
                    return self.over("false start: no bar")
                continue

            if found_bar and v.RunWidth > 0:
                self._track_bar_width(v.RunWidth, v.BarWidthTrusted)

            self.FishX = fish_x = enh_fish if self.enh else v.get_fish_pos()
            if self.recorder and (not self.enh or fresh):
                cc, sc = self._last_cands
                self.recorder.add(v.edge, dict(t=round(now() - self._run_start, 4), fish=fish_x,
                                               bar=[v.RunLeft, v.RunWidth] if found_bar else None,
                                               cands_colour=cc, cands_shape=sc, down=self.PrecisionDown))
            if fish_x >= 0:
                self.NoFishAt = 0
            elif not self.NoFishAt:
                self.NoFishAt = tick_ms()
            elif tick_ms() - self.NoFishAt > 8000:
                return self.over("nofishline")

            if v.DarkFlashing:
                self._set_button(self._duty_want(self.DutyAvg))
                continue
            if fish_x >= 0 and v.RunWidth > 0:
                if abs(fish_x - (v.RunLeft + v.RunWidth / 2)) < 30:
                    self.DutyAvg = self.DutyAvg * 0.9 + (0.1 if self.PrecisionDown else 0)

            if fish_x >= 0:
                if cfg.ControlMode in ("Precision", "Lines") or rod == "Requiem":
                    self.precision_control(found_bar, fish_x)
                else:
                    self.manual_control(found_bar)
                continue

            self._set_button(self._duty_want(self.DutyAvg))

    def _bellona_step(self):
        """Bellona's Waraxe: two minigames side by side, left mouse steers the left one and right
        mouse the right one (DeepFish's BellonaScan / BellonaDrive)."""
        v = self.v
        if not hasattr(self, "bel"):
            self.bel = xr.BellonaDriver(lambda sd, d: (self.lbutton if sd == 0 else self.rbutton)(d))
        state, sides = xr.bellona_scan(v)
        self.BelNoStrong = 0 if state == 2 else getattr(self, "BelNoStrong", 0) + 1
        if state == 0:
            self.BelLost = getattr(self, "BelLost", 0) + 1
            if self.BelLost == 1:
                self.bel.release()
            if self.BelLost >= 8:
                self.bel.release()
                return self.over("barlost")
            return None
        self.BelLost = 0
        if self.BelNoStrong >= 150:
            self.bel.release()
            return self.over("barlost")
        for sd in (0, 1):
            if sides[sd]:
                a, b, f = sides[sd]
                self.bel.drive(sd, a, b, f, self.WindowWidth)
        return None

    def _track_bar_width(self, run_w, trusted):
        """Follow slow bar-width changes (upgrades, mutations) without trusting one-off misreads."""
        if trusted and not (self.BarWCal > 0 and run_w > self.BarWCal * 1.3):
            if self.BarWMed <= 0 or abs(run_w - self.BarWMed) <= self.BarWMed * 0.25:
                self._bar_w_push(run_w)
                self.BarWOutN = self.BarWOutFirst = 0
            else:
                if self.BarWOutN > 0 and self.BarWOutFirst > 0 and abs(run_w - self.BarWOutFirst) <= self.BarWOutFirst * 0.15:
                    self.BarWOutN += 1
                else:
                    self.BarWOutFirst, self.BarWOutN = run_w, 1
                if self.BarWOutN >= 4:
                    self.BarWRing, self.BarWMed = [], 0
                    self.BarWOutN = self.BarWOutFirst = 0
                    self._bar_w_push(run_w)
        new_size = self.BarWMed if self.BarWMed > 0 else run_w
        if trusted and abs(new_size - self.WhiteBarSize) > self.WhiteBarSize * 0.2:
            self._set_bar_size(new_size)

    # ------------------------------------------------------------ enhanced detection --

    def _hali_circle(self):
        """HalibutCircleX: the "!" position, held for 0.15 s through a missed frame."""
        t = now()
        cx = self.v.halibut_circle()
        if cx >= 0:
            self._hali_last = (cx, t)
            return cx
        last = getattr(self, "_hali_last", None)
        if last and t - last[1] < 0.15:
            return last[0]
        self._hali_last = None
        return -1

    def _strong_evidence(self):
        """Bar and fish both clearly visible this frame (used to skip the start wait)."""
        v, cfg = self.v, self.cfg
        if cfg.SpecialRod == "Pinions Aria":
            return v.pinion_bar() is not None and bool(v.pinion_fish())
        if cfg.SpecialRod in ("MiguRod", "Remembrance", "Verdant Oath"):
            return v.bar_present() and v.fish_line_visible()
        if cfg.SpecialRod == "Castbound":
            cb = v.castbound_scan()
            return bool(cb and cb[2] >= 0)
        if cfg.SpecialRod == "Milk Rod":
            mk = v.milk_scan()
            return bool(mk and mk[2] >= 0)
        if cfg.SpecialRod == "Halibut Harpoon":
            hb = v.halibut_scan()
            return bool(hb and hb[2] >= 0)
        if cfg.SpecialRod == "Duskwire":
            return v.duskwire_bar() is not None and bool(v.duskwire_fish())
        if cfg.SpecialRod == "Tryhard Rod":
            if not (v.bar_present() or v.tryhard_denoised_bar()):
                return False
            cands, fx = tryhard_fish_candidates(v)
            return bool(cands)
        if cfg.ControlMode == "Lines":
            return bool(v.line_scan() and v.LineFishSeen)
        by_colour, by_shape = v.fish_candidates()
        if v.bar_measure() is None or not by_colour:
            return False
        if cfg.BarLeftColor and cfg.BarLeftColor.upper() not in ("0XF1F1F1", "F1F1F1"):
            # a rod preset with its own bar colours (e.g. Onirifalx): bright scenery isn't enough
            return bool(v.find_bar_by_color())
        return True

    def _enh_bar(self, t, fresh):
        """Bar from the denoised median row, smoothed by a tracker; sets v.RunLeft/RunWidth."""
        v, trk = self.v, self.bar_trk
        if fresh:
            if self.cfg.SpecialRod == "Duskwire":
                m = v.duskwire_bar()
            elif self.cfg.SpecialRod in ("MiguRod", "Remembrance", "Verdant Oath"):
                m = (v.RunLeft, v.RunWidth) if v.bar_present() else None
                self._hali_fish = v.get_fish_pos()
            elif self.cfg.SpecialRod == "Castbound":
                cb = v.castbound_scan()
                m = (cb[0], cb[1]) if cb else None
                self._hali_fish = cb[2] if cb else -1
            elif self.cfg.SpecialRod == "Milk Rod":
                mk = v.milk_scan()
                m = (mk[0], mk[1]) if mk else None
                self._hali_fish = mk[2] if mk else -1
            elif self.cfg.SpecialRod == "Halibut Harpoon":
                hb = v.halibut_scan()
                m = (hb[0], hb[1]) if hb else None
                self._hali_fish = hb[2] if hb else -1
            elif self.cfg.SpecialRod == "Pinions Aria":
                m = v.pinion_bar()
                if m:
                    self.bar_w_ring = []  # its width really changes: always use the latest
            elif self.cfg.SpecialRod == "Tryhard Rod":
                expect = median_of(self.bar_w_ring) if self.bar_w_ring else None
                near = self.bar_trk.pos(t) if self.bar_trk.valid else None
                m, self._try_cands = tryhard_detect(v, expect, near)
            elif self.cfg.ControlMode == "Lines":
                m = (v.LineBarL, v.LineBarW) if (v.line_scan() or (v.LineFishSeen and v.LineBarW >= 1)) else None
            else:
                m = v.bar_measure()
                if m is None and v.bar_present():
                    m = (v.RunLeft, v.RunWidth)
            if m and self.bar_w_ring and abs(m[1] - median_of(self.bar_w_ring)) > median_of(self.bar_w_ring) * 0.5:
                # a width that far off is usually a misread, not the bar - unless the remembered
                # width was the misread (e.g. scenery before the bar appeared): several readings in
                # a row that agree with each other win
                rej = self._bar_rejects = getattr(self, "_bar_rejects", []) + [m[1]]
                if len(rej) >= 4 and max(rej[-4:]) - min(rej[-4:]) <= 0.15 * median_of(rej[-4:]):
                    self.bar_w_ring = []
                    self._bar_rejects = []
                else:
                    m = None
            elif m:
                self._bar_rejects = []
            if m:
                trk.update(t, [m[0] + m[1] / 2])
                self.bar_w_ring.append(m[1])
                if len(self.bar_w_ring) > 7:
                    self.bar_w_ring.pop(0)
            else:
                trk.update(t, [])
        elif trk.valid and t - trk.seen_t > trk.coast:
            trk.valid = False
        if not trk.valid or not self.bar_w_ring:
            return False
        width = median_of(self.bar_w_ring)
        v.RunWidth = width
        v.RunLeft = trk.pos(t) - width / 2
        v.BarWidthTrusted = True
        return True

    def _enh_fish(self, t, fresh):
        """Fish from colour and shape candidates, picked and smoothed by a gated tracker."""
        v, trk = self.v, self.fish_trk
        if fresh:
            prefer = None
            if self.cfg.SpecialRod == "Duskwire":
                cands = v.duskwire_fish()
            elif self.cfg.SpecialRod in ("Halibut Harpoon", "Milk Rod", "Castbound", "MiguRod", "Remembrance",
                                         "Verdant Oath"):
                fx = getattr(self, "_hali_fish", -1)
                cands = [fx] if fx >= 0 else []
            elif self.cfg.SpecialRod == "Pinions Aria":
                cands = v.pinion_fish()
                if self.bar_trk.valid:
                    prefer = self.bar_trk.pos(t)
            elif self.cfg.SpecialRod == "Tryhard Rod":
                # the original's marker test can miss at some window sizes, and its fallbacks can
                # misfire on noisy frames, so the dark-stripe finder runs too and the tracker picks
                cands = getattr(self, "_try_cands", None)
                if cands is None:  # bar step skipped this frame: run the detection here
                    _, cands = tryhard_detect(v)
                self._try_cands = None
                if self.bar_trk.valid:
                    prefer = self.bar_trk.pos(t)
            elif self.cfg.ControlMode == "Lines":
                v.line_scan()
                cands = [v.LineFishX] if v.LineFishX >= 0 else []
            else:
                by_colour, by_shape = v.fish_candidates()
                self._last_cands = (by_colour, by_shape)
                # the fish's own colour beats shape guesses (Onirifalx's scythe icon is dark too and
                # wanders on its own inside the bar); shapes only when no colour match is seen
                cands = by_colour if by_colour else by_shape
                if not by_colour and self.bar_trk.valid:
                    prefer = self.bar_trk.pos(t)
            trk.update(t, cands, prefer)
        elif trk.valid and t - trk.seen_t > trk.coast:
            trk.valid = False
        return trk.pos(t) if trk.valid else -1

    def over(self, why):
        """BarMinigameOver."""
        v = self.v
        v.shake_clear()
        self.NoFishAt = 0
        v.BarLiveL = v.BarLiveR = v.BarWLive = -1
        v.BarLiveMiss = v.BarLiveOnlyAt = 0
        if not self.MgCastCharged and w.lbutton_is_down():
            self.cast_charge_check()
        self.lbutton(False)
        self.rbutton(False)
        self.PrecisionDown = False
        v.mg_in_play = False
        self.catches += 1
        if self.recorder:
            self.recorder.flush()
        self.status.log("Catch #%d finished (%s)" % (self.catches, why))
        if self.MgCastCharged:
            self.MgCastCharged = False
            if self.cfg.RodSlotKey != "":
                self.ForceReEquip = True
        self.status.set("action", "")
        self.sleep(self.cfg.RestartDelay)

    def cast_charge_check(self):
        if self.MgCastCharged or self.WindowHeight < 100:
            return
        if self.pc.charge_check():
            self.MgCastCharged = True

    def ui_hands_off(self, do_tick):
        """UiHandsOff(): once the frame starts disappearing, stop reeling immediately."""
        ui = self.ui
        if do_tick and ui.state == 2:
            if ui.call_n % 2 == 0:
                ui.call_n += 1
            ui.tick(self.green_corner)
        if not ui.gone_t:
            return False
        if self.cfg.SpecialRod == "Darkheart" and (self.v.DarkFlashing or self.v.frame_is_dark()):
            return False
        self.MaxLeftToggle = self.MaxRightToggle = False
        if self.PrecisionDown or w.lbutton_is_down():
            self.lbutton(False)
            self.PrecisionDown = False
            self.PrecisionUpAt = now()
        return True

    # ------------------------------------------------------------- precision control --

    def precision_hold(self):
        if not self.PrecisionDown:
            min_rel = self.cfg.ReelMinRelease if self.cfg.SpecialRod == "Requiem" else 0
            if min_rel > 0 and self.PrecisionUpAt and (now() - self.PrecisionUpAt) * 1000 < min_rel:
                return
            self.lbutton(True)
            self.PrecisionDown = True
            self.PrecisionDownAt = self.PrecisionResendAt = now()
            self.PressVel0, self.PressX0 = self.BarVel, self.PressXNow
            return
        t = now()
        if not w.lbutton_is_down() or (t - self.PrecisionResendAt) * 1000 >= 400:
            self.lbutton(True)
            self.PrecisionResendAt = t

    def precision_release(self):
        if self.PrecisionDown:
            min_hold = self.cfg.ReelMinHold if self.cfg.SpecialRod == "Requiem" else 0
            if min_hold > 0 and self.PrecisionDownAt and (now() - self.PrecisionDownAt) * 1000 < min_hold:
                return
            self.lbutton(False)
            self.PrecisionDown = False
            self.PrecisionUpAt = now()
            self.PressVel0, self.PressX0 = self.BarVel, self.PressXNow
            return
        if w.lbutton_is_down():
            self.lbutton(False)

    def precision_apply(self, want_down):
        if self.cfg.SpecialRod == "Dreambreaker" and not self.DbInv and self.DbSeenQ:
            t = now()
            if (self.DbMoveQ and t - self.DbMoveQ >= 1.4) or (t - self.DbSeenQ >= 3.1):
                self.DbInv = True
        if self.cfg.SpecialRod == "Dreambreaker" and self.DbInv:
            want_down = not want_down
        self._set_button(want_down)

    def _set_button(self, want_down):
        """Press or release, but keep each press/release for at least MinClickMs (one game frame).
        The game reads the mouse once per frame (60 fps); flipping it thousands of times a second
        (this loop runs ~2000x/s) makes what the game sees random: the bar then jitters and drifts
        off the fish while the macro 'clicks very fast'."""
        if want_down != self.PrecisionDown:
            last = self.PrecisionDownAt if self.PrecisionDown else self.PrecisionUpAt
            min_s = max(0.0, float(getattr(self.cfg, "MinClickMs", 17) or 0)) / 1000
            if last and now() - last < min_s:
                return
        if want_down:
            self.precision_hold()
        else:
            self.precision_release()

    def _duty_want(self, duty):
        """Hold for `duty` of the time (0..1), measured in time rather than loop passes, so a
        half-hold is ~17 ms on / ~17 ms off instead of on/off every pass."""
        t = now()
        dt = min(0.05, t - self.DutyT) if self.DutyT else 0.0
        self.DutyT = t
        self.DutyAcc = min(0.05, max(-0.05, self.DutyAcc + (duty - (1.0 if self.PrecisionDown else 0.0)) * dt))
        return self.DutyAcc > 0 if self.PrecisionDown else self.DutyAcc >= 0

    def precision_control(self, found_bar, fish_x):
        """BarPrecisionControl: PD steering with velocity tracking and stopping distance
        (method adapted by Yato from AsphaltCake's IRUS IDIOTPROOF / IRUS COMET)."""
        cfg, v = self.cfg, self.v
        rod = cfg.SpecialRod
        if not found_bar:
            if rod == "Castbound" and self.CastBlindN < 40:
                # the original: a brief loss keeps the usual hold rate for up to 40 passes
                self.CastBlindN += 1
                self._set_button(self._duty_want(self.DutyAvg))
                return
            arrow_x = v.find_arrow_x() if rod not in ("Tryhard Rod", "Castbound") else -1
            if arrow_x >= 0:
                self.precision_apply(not (arrow_x > fish_x))
                return
            if self.enh and getattr(self, "blind_hold", True):
                # the bar wasn't recognised this moment (e.g. a white bar over bright scenery) but
                # the fish is: letting go would slide the bar away to the left, so keep it where it
                # is with the usual hold rate until the bar is seen again
                self._set_button(self._duty_want(self.DutyAvg if self.DutyAvg > 0 else 0.46))
                return
            self.precision_release()
            return

        bar_x = v.RunLeft + v.RunWidth / 2
        run_left = v.RunLeft
        self.CastBlindN = 0
        if self.enh and self.bar_trk.valid and self.fish_trk.valid:
            t = now()
            lead = max(0.0, float(cfg.PredictLeadMs)) / 1000
            bar_x, fish_x = self.bar_trk.pos(t, lead), self.fish_trk.pos(t, lead)
            run_left = bar_x - v.RunWidth / 2
        if rod == "Halibut Harpoon" and getattr(cfg, "HalibutGoForMark", True):
            # the "!" circle: go for it, but never further than keeps the fish inside the bar
            # (the original: target clamped to fish +/- 42 % of the bar width)
            cx = self._hali_circle()
            if cx >= 0 and fish_x >= 0 and v.RunWidth > 0:
                fish_x = min(max(cx, fish_x - v.RunWidth * 0.42), fish_x + v.RunWidth * 0.42)
        if rod == "Pinions Aria" and getattr(cfg, "PinionNotes", "Off") != "Off":
            # aim between the fish and a falling note when both fit in the bar
            fish_x = aim_point(fish_x, self.notes.update(v, self.client_origin()), v.RunWidth, cfg.PinionNotes)
        if rod == "Dreambreaker" and not self.DbInv:
            t = now()
            if self.DbX0 < 0:
                self.DbX0 = bar_x
                if not self.DbSeenQ:
                    self.DbSeenQ = t
            elif not self.DbMoveQ and abs(bar_x - self.DbX0) > max(6, 12 * self.WindowHeight / 1440):
                self.DbMoveQ = t

        t = now()
        if self.enh and self.bar_trk.valid and self.fish_trk.valid:
            self.dtP = t - self.PrevSampleT if self.PrevSampleT else 0.0
            self.PrevSampleT = t
            self.BarVel, self.FishVel = self.bar_trk.v, self.fish_trk.v
        elif self.PrevSampleT > 0:
            self.dtP = t - self.PrevSampleT
            if self.dtP > 0.0005:
                raw_bar = (bar_x - self.PrevBarX) / self.dtP
                raw_fish = (fish_x - self.PrevFishX) / self.dtP
                if abs(fish_x - self.PrevFishX) > 100:
                    raw_fish = 0
                    self.FishVel = 0
                a = max(cfg.VelocitySmoothing, 0.6)
                self.BarVel = a * raw_bar + (1 - a) * self.BarVel
                self.FishVel = a * raw_fish + (1 - a) * self.FishVel
                self.PrevBarX, self.PrevFishX, self.PrevSampleT = bar_x, fish_x, t
        else:
            self.PrevBarX, self.PrevFishX, self.PrevSampleT = bar_x, fish_x, t

        pos_err = bar_x - fish_x
        rel_vel = self.BarVel - self.FishVel
        stop_dist = abs(rel_vel) * cfg.StoppingDistanceMultiplier
        half_w = v.RunWidth / 2
        track_l, track_r = self.TrackLeft, self.TrackRight
        if rod == "Tryhard Rod" and v.TryTrackL >= 0:
            track_l, track_r = v.TryTrackL, v.TryTrackR
        min_reach, max_reach = track_l + half_w, track_r - half_w
        rs = self.ResolutionScaling if self.ResolutionScaling > 0 else 1
        zone_e = min(36 / rs, v.RunWidth * 0.35)
        zone_v = 120 / rs
        ctr_hold = rod != "Requiem" and abs(pos_err) <= zone_e and abs(rel_vel) <= zone_v

        if (rod == "Castbound" and getattr(v, "CastStatic", False)
                and v.RunLeft > self.TrackLeft + 2 and v.RunLeft + v.RunWidth < self.TrackRight - 2
                and abs(pos_err) <= v.RunWidth * 0.5):
            # frozen start (nothing moved for 0.25 s): a plain half-hold
            want = self._duty_want(0.5)
        elif fish_x < min_reach:
            want = False
        elif fish_x > max_reach:
            want = True
        elif ctr_hold:
            kp, kd = 0.0122 * rs, 0.00488 * rs
            if 0 < self.dtP < 0.1:
                self.CtrBias = min(0.2, max(-0.2, self.CtrBias - 0.25 * kp * pos_err * self.dtP))
            duty = min(1.0, max(0.0, 0.463 + self.CtrBias - kp * pos_err - kd * rel_vel))
            want = self._duty_want(duty)
        elif rod == "Castbound":
            # the original's Castbound control: switch where a constant braking curve says to
            sdm = cfg.StoppingDistanceMultiplier if cfg.StoppingDistanceMultiplier > 0 else 3.0
            stop_a = 1000.0 * (3.0 / sdm)
            sigma = pos_err + (rel_vel * abs(rel_vel)) / (2 * stop_a)
            dead = max(2.0, v.RunWidth * 0.02)
            want = False if sigma > dead else True if sigma < -dead else self.PrecisionDown
        elif run_left <= fish_x <= run_left + v.RunWidth:
            if pos_err < -stop_dist:
                want = True
            elif pos_err > stop_dist:
                want = False
            else:
                self.NoteAcc = 0
                look = (cfg.Kd / cfg.Kp) if cfg.Kp > 0 else 0.12
                look = min(max(look, 0.02), 1.50)
                want = not (pos_err + rel_vel * look > 0)
        else:
            want = not (cfg.Kp * pos_err + cfg.Kd * rel_vel > 0)
        self._press_check(run_left, v.RunWidth, track_l, track_r, rs)
        self.precision_apply(want)

    def _press_check(self, run_left, width, track_l, track_r, rs):
        """Fisch only reacts to a press or release *change*, and changes made while the minigame
        is frozen (the ~2 s at the start of every fight, and when a rod/fish ability shakes and
        tilts it) are lost. If the macro then keeps holding, the game still thinks the button is
        up: the bar slides to the left wall and stays there while the macro 'holds'. So: if the
        bar hasn't moved the way a press (or release) moves it 0.3 s later, the game missed it -
        redo the change. Judged on distance moved, not speed, so the sideways jiggle of an
        ability shake doesn't fool it."""
        self.PressXNow = run_left + width / 2
        if not getattr(self.cfg, "MissedClickFix", False) or width <= 0:
            return
        t = now()
        if t - getattr(self, "PressFixAt", 0.0) < 0.3:
            return
        start = self.PrecisionDownAt if self.PrecisionDown else self.PrecisionUpAt
        dt = t - start
        if dt < 0.3 or self.PressX0 is None:
            return
        # how far the bar went beyond coasting at its starting speed; a real press adds
        # 0.5*a*dt^2 (about 60-120 px after 0.3 s), a missed one adds nothing
        gain = (self.PressXNow - self.PressX0) - self.PressVel0 * dt
        need = 33 / rs
        if self.PrecisionDown:
            if run_left + width >= track_r - 4 or gain >= need:
                return
            self.lbutton(False)
            time.sleep(0.02)
            self.lbutton(True)
            self.PrecisionDownAt = t
        else:
            if run_left <= track_l + 4 or -gain >= need:
                return
            self.lbutton(True)
            time.sleep(0.02)
            self.lbutton(False)
            self.PrecisionUpAt = t
        self.PressFixAt = t
        self.PressFixes = getattr(self, "PressFixes", 0) + 1
        self.PressVel0, self.PressX0 = self.BarVel, self.PressXNow

    # ---------------------------------------------------------------- manual control --

    def sleep_track(self, ms, direction="", use_arrow=False):
        """SleepTrack(): hold a direction for `ms`, but cut it short once the bar passes the fish."""
        v = self.v
        self.HeldFraction = 1.0
        if ms <= 15:
            time.sleep(max(ms, 0) / 1000)
            return
        start = now()
        while True:
            if not self.running:
                return
            elapsed = (now() - start) * 1000
            remain = ms - elapsed
            if remain <= 0:
                return
            if remain <= 20:
                time.sleep(ahk_round(remain) / 1000)
                return
            v.capture_strip(self.client_origin())
            if self.ui_hands_off(True):
                return
            if self.enh:
                tm = now()
                fresh = v.frame_changed()
                v.new_frame()
                has_bar = self._enh_bar(tm, fresh)
                nx = self._enh_fish(tm, fresh)
            else:
                nx = v.get_fish_pos()
            if nx >= 0:
                self.FishX = nx
            if direction:
                if use_arrow:
                    bx = v.find_arrow_x()
                elif self.enh:
                    bx = v.RunLeft + v.RunWidth / 2 if has_bar else -1
                else:
                    bx = v.RunLeft + v.RunWidth / 2 if (v.bar_present() and v.RunWidth > 0) else -1
                if bx >= 0 and ((direction == "Left" and bx <= self.FishX) or (direction == "Right" and bx >= self.FishX)):
                    self.HeldFraction = elapsed / ms
                    return

    def stabilize_burst(self):
        if self.cfg.SpecialRod == "Requiem":
            return
        self.capture_fish_bar()
        v = self.v
        if not v.bar_present() and not v.fish_line_visible() and v.find_arrow_x() < 0:
            return
        if self.ui_hands_off(True):
            return
        for _ in range(int(self.cfg.StabilizerLoop)):
            self.lbutton(True)
            self.lbutton(False)

    def _ms(self, ms):
        time.sleep(max(0.0, ms) / 1000)

    def _push(self, toward_left, difference, counter, ankle_mult):
        """One Manual-mode correction: press/release for `difference` ms, then counter-steer."""
        hold = not toward_left
        self.lbutton(hold)
        prev_dir = "Right" if toward_left else "Left"
        if self.DirectionalToggle == prev_dir:
            self._ms(self.AnkleBreakDelay)
            self.AnkleBreakDelay = 0
        else:
            self.AnkleBreakDelay += (difference - counter) * ankle_mult
            self.SideDelay = self.AnkleBreakDelay / ankle_mult * self.cfg.SideBarWaitMultiplier
        return hold

    def manual_control(self, found_bar):
        """The original Manual (classic) controller."""
        cfg, v = self.cfg, self.v
        fish_x = self.FishX
        if fish_x < self.MaxLeftBar:
            if not self.MaxLeftToggle:
                self.DirectionalToggle = "Right"
                self.MaxLeftToggle = True
                self.lbutton(False)
                time.sleep(0.001)
                self.lbutton(False)
                self._ms(self.SideDelay)
                self.AnkleBreakDelay = self.SideDelay = 0
            return
        if fish_x > self.MaxRightBar:
            if not self.MaxRightToggle:
                self.DirectionalToggle = "Left"
                self.MaxRightToggle = True
                self.lbutton(True)
                time.sleep(0.001)
                self.lbutton(True)
                self._ms(self.SideDelay)
                self.AnkleBreakDelay = self.SideDelay = 0
            return
        self.MaxLeftToggle = self.MaxRightToggle = False

        if found_bar:
            self.AtLeastFindWhiteBar = True
            bar_x = v.RunLeft + v.RunWidth / 2
            left = bar_x > fish_x
            if left:
                diff = (bar_x - fish_x) * self.ResolutionScaling * cfg.StableLeftMultiplier
                counter = diff / cfg.StableLeftDivision
                ankle = cfg.LeftAnkleBreakMultiplier
            else:
                diff = (fish_x - bar_x) * self.ResolutionScaling * cfg.StableRightMultiplier
                counter = diff / cfg.StableRightDivision
                ankle = cfg.RightAnkleBreakMultiplier
            use_arrow = False
        else:
            if not self.AtLeastFindWhiteBar:
                if v.fish_line_visible() or v.find_arrow_x() >= 0:
                    self.lbutton(True)
                    self.lbutton(False)
                return
            arrow_x = v.find_arrow_x()
            if arrow_x < 0:
                arrow_x = v.find_color_x(0x878584, cfg.ArrowColorTolerance)
            if arrow_x < 0:
                return
            left = arrow_x > fish_x
            if left:
                diff = self.HalfBarSize * cfg.UnstableLeftMultiplier
                counter = diff / cfg.UnstableLeftDivision
                ankle = cfg.LeftAnkleBreakMultiplier
            else:
                diff = self.HalfBarSize * cfg.UnstableRightMultiplier
                counter = diff / cfg.UnstableRightDivision
                ankle = cfg.RightAnkleBreakMultiplier
            use_arrow = True

        self._push(left, diff, counter, ankle)
        self.sleep_track(diff, "Left" if left else "Right", use_arrow)
        counter *= self.HeldFraction
        self.capture_fish_bar()
        if self.enh:
            tm = now()
            fresh = v.frame_changed()
            self._enh_bar(tm, fresh)
            self.FishX = self._enh_fish(tm, fresh)
        else:
            self.FishX = v.get_fish_pos()
        if self.ui_hands_off(True):
            return
        if left and self.FishX < self.MaxLeftBar:
            return
        if not left and self.FishX > self.MaxRightBar:
            return
        self.lbutton(left)  # counter-steer: press after drifting left, release after pushing right
        self._ms(counter)
        self.stabilize_burst()
        self.DirectionalToggle = "Left" if left else "Right"
