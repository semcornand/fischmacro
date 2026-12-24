"""semmacro's window: start/stop, profiles, every setting, colour picking, recording and review.

DeepFish BETA by Yato. Precision/Lines control adapted by Yato from IRUS IDIOTPROOF /
IRUS COMET by AsphaltCake (https://www.youtube.com/@AsphaltCake).
"""
import glob
import os
import tempfile
import queue
import re
import shutil
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__, winapi
from .config import PROFILE_FIELDS, SPECIAL_RODS, Config, IniFile, field_ok

APP = "semmacro's"
SHAKE_TIP_SHORT = ("IMPORTANT: turn OFF screen shake in Fisch:  Settings → Appearance → Accessibility.\n"
                   "Rod and fish abilities shake the catching bar, and the macro loses control when it shakes.")
SHAKE_TIP = ("Before you start, turn OFF screen shake in Fisch:\n\n"
             "    Settings  →  Appearance  →  Accessibility  →  turn off the shaking\n\n"
             "Rod and fish abilities shake and tilt the catching bar. While it shakes the game can miss "
             "clicks, and the bar slides to the left and stays there.\n\n"
             "This reminder stays at the top of the window.")

CREDITS = ("Based on DeepFish BETA by Yato  ·  Python port\n"
           "Precision/Lines control adapted from IRUS IDIOTPROOF / IRUS COMET by AsphaltCake")

# Profile fields the ported engine reads, grouped into tabs. Everything else in the profile is
# kept untouched (and shown under "Other rods") for the rods and utilities not ported yet.
TABS = [
    ("General", ["AutoLowerGraphics", "AutoGraphicsDelay", "AutoZoomInCamera", "AutoZoomDelay",
                 "AutoEnableCameraMode", "AutoCameraDelay", "AutoLookDownCamera", "AutoLookDelay",
                 "AutoBlurCamera", "AutoBlurDelay", "RestartDelay", "HoldRodCastDuration",
                 "WaitForBobberDelay", "NavigationKey", "RodSlotKey", "BagSlotKey", "UnstickAfter"]),
    ("Cast", ["CastMode", "PerfectGreenColor", "PerfectGreenTolerance", "PerfectWhiteColor",
              "PerfectWhiteTolerance", "PerfectFailTimeout", "PerfectReleaseTiming", "PerfectWaitCycles"]),
    ("Shake", ["ShakeMode", "NavigationShakeFailsafe", "NavigationSpamDelay"]),
    ("Minigame", ["RodName", "ControlMode", "SpecialRod", "PinionNotes", "HalibutGoForMark", "BarCalculationFailsafe", "FishColor", "FishBarColorTolerance",
                  "BarLeftColor", "BarRightColor", "BarColorTolerance", "ArrowColor", "ArrowColorTolerance",
                  "ReelMinHold", "ReelMinRelease"]),
    ("Tryhard Rod", ["TryhardBarColors", "TryhardBarTol", "TryhardFishColors", "TryhardFishTol",
                     "TryhardTrackColors", "TryhardTrackTol"]),
    ("Detection", ["EnhancedDetection", "ColorSlack", "PredictLeadMs", "AutoFindBar", "BarOffsetPct", "MissedClickFix", "ShakeFollow"]),
    ("Precision", ["Kp", "Kd", "VelocitySmoothing", "StoppingDistanceMultiplier"]),
    ("Manual", ["StabilizerLoop", "SideBarRatio", "SideBarWaitMultiplier", "StableRightMultiplier",
                "StableRightDivision", "StableLeftMultiplier", "StableLeftDivision", "UnstableRightMultiplier",
                "UnstableRightDivision", "UnstableLeftMultiplier", "UnstableLeftDivision",
                "RightAnkleBreakMultiplier", "LeftAnkleBreakMultiplier"]),
]
from .engine import SUPPORTED_RODS  # noqa: E402
CHOICES = {
    "castmode": ["Normal", "Perfect"], "shakemode": ["Navigation", "Disabled"],
    "controlmode": ["Precision", "Lines", "Manual"], "specialrod": list(SPECIAL_RODS),
    "remembrancemode": ["Living", "Departed"], "notemode": ["Keep fish", "Always", "Off"], "rodkey": ["Shift", "Ctrl", "Alt", "Space", "F"],
}
HINTS = {
    "AutoLowerGraphics": "Shift+F10 x20 at start", "AutoZoomInCamera": "scroll fully in at start",
    "AutoEnableCameraMode": "camera-mode keys at start", "AutoLookDownCamera": "point the camera down each cast",
    "HoldRodCastDuration": "ms to hold the cast (Normal cast)", "NavigationKey": "UI-navigation key in Roblox",
    "RodSlotKey": "hotbar key of the rod (empty = never re-equip)", "BagSlotKey": "key pressed before re-equipping",
    "UnstickAfter": "re-equip after this many failed casts", "CastMode": "Perfect = release on the green mark",
    "PerfectReleaseTiming": "+ later, - earlier", "PerfectWaitCycles": "full swings to watch before releasing",
    "NavigationShakeFailsafe": "seconds before recasting", "BarCalculationFailsafe": "max seconds per fight",
    "FishColor": "the fish line's colour", "BarLeftColor": "left end of the reeling bar",
    "BarRightColor": "right end of the reeling bar", "ArrowColor": "arrow inside the bar (fallback)",
    "ControlMode": "Precision is the smoothest",
    "SpecialRod": "set automatically from Your Rod",
    "PinionNotes": "Pinion's Aria: catch falling notes while keeping the fish in the bar",
    "HalibutGoForMark": "Halibut Harpoon: go for the ! mark while keeping the fish in the bar",
    "TryhardBarColors": "only if the bar isn't picked up",
    "TryhardFishColors": "only if the fish isn't found",
    "TryhardTrackColors": "only if the bar still isn't found", "ReelMinHold": "Requiem only",
    "ReelMinRelease": "Requiem only", "EnhancedDetection": "off = exact original detection",
    "ColorSlack": "extra colour tolerance on the denoised strip", "PredictLeadMs": "aim ahead to cover input lag",
    "Kp": "steering strength", "Kd": "damping", "StoppingDistanceMultiplier": "brake earlier when higher",
}
FIELD = {f[1]: f for f in PROFILE_FIELDS}
SHOWN = {k for _, keys in TABS for k in keys}
COLOR_KEYS = {k for k in FIELD if k.endswith("Color") or k.endswith("Colors")}


def nice(key):
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", key)


def first_rgb(text):
    for tok in re.split(r"[,;| \t]+", text or ""):
        t = tok.strip().lower().replace("#", "").replace("0x", "")
        if re.fullmatch(r"[0-9a-f]{6}", t):
            return "#" + t
    return None


class GuiStatus:
    """What the engine talks to; forwards everything to the Tk thread through a queue."""

    def __init__(self, q):
        self.q = q

    def set(self, slot, text):
        self.q.put(("set", slot, text))

    def log(self, text):
        self.q.put(("log", time.strftime("%H:%M:%S ") + text))


class _Writer:
    """Routes print()/tracebacks into the Log tab (pythonw has no console)."""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s and s.strip():
            self.q.put(("log", s.rstrip()))

    def flush(self):
        pass


class App:
    def __init__(self, base_dir):
        self.base = os.path.abspath(base_dir)
        self.q = queue.Queue()
        sys.stdout = sys.stderr = _Writer(self.q)
        self.status = GuiStatus(self.q)
        self.engine = None
        self._last_offset = None
        self.thread = None
        self.hotkeys = None
        self.pick_target = None
        self._capturing = False
        self.vars = {}
        self.swatches = {}

        self.cfg = Config(self.base)
        self.root = tk.Tk()
        self.root.title("%s by sem  (v%s)" % (APP, __version__))
        self.root.geometry("960x680")
        self.root.minsize(700, 560)
        self._style()
        self._build()
        self._load_profile_into_form()
        self._show_rod_desc()
        self._load_app_settings()
        self._start_hotkeys()
        self.root.after(200, self._unlock_once)  # then the screen-shake notice
        if self.upd_auto.get() and getattr(sys, "frozen", False):
            self.root.after(2500, self._update_tick)
        if self.cfg.warnings:
            self.status.log("Invalid settings were reset to defaults: " + ", ".join(self.cfg.warnings))
        self.status.log(CREDITS.replace("\n", "  ·  "))
        if not winapi.IS_WIN:
            self.status.log("Not running on Windows: you can edit settings, but Start needs Windows.")
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(100, self._pump)

    # ---------------------------------------------------------------------------- look --

    def _style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        bg, fg, acc = "#1e2228", "#e6e6e6", "#3fa7ff"
        self.root.configure(bg=bg)
        st.configure(".", background=bg, foreground=fg, fieldbackground="#2b3038", bordercolor="#3a404a")
        st.configure("TNotebook", background=bg)
        st.configure("TNotebook.Tab", background="#2b3038", foreground=fg, padding=(10, 4))
        st.map("TNotebook.Tab", background=[("selected", acc)], foreground=[("selected", "#0b0d10")])
        st.configure("TEntry", foreground=fg, insertcolor=fg)
        st.configure("TCombobox", foreground=fg)
        st.map("TCombobox", fieldbackground=[("readonly", "#2b3038")], foreground=[("readonly", fg)])
        st.configure("TCheckbutton", background=bg, foreground=fg)
        st.configure("TButton", background="#2b3038", foreground=fg, padding=(6, 2))
        st.map("TButton", background=[("active", "#3a404a")])
        st.configure("Start.TButton", background="#2e9e5b", foreground="white", font=("Segoe UI", 12, "bold"), padding=(18, 8))
        st.map("Start.TButton", background=[("active", "#37b56a")])
        st.configure("Stop.TButton", background="#c0392b", foreground="white", font=("Segoe UI", 12, "bold"), padding=(18, 8))
        st.map("Stop.TButton", background=[("active", "#d84a3b")])
        st.configure("Hint.TLabel", foreground="#8a93a0")
        st.configure("Head.TLabel", font=("Segoe UI", 12, "bold"))
        st.configure("Upd.TLabel", foreground="#ffd34d", font=("Segoe UI", 10, "bold"))
        st.configure("TRadiobutton", background=bg, foreground=fg)
        st.configure("Warn.TLabel", foreground="#ff6b5b", font=("Segoe UI", 10, "bold"))
        st.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        st.configure("Task.TLabel", font=("Segoe UI", 10, "bold"), foreground=acc)
        self.root.option_add("*TCombobox*Listbox.background", "#2b3038")
        self.root.option_add("*TCombobox*Listbox.foreground", fg)

    def _unlock_once(self):
        """Start-up code ("sem"). Asked once; remembered in the settings folder after that.
        (Only a lock for show: the code is in the program.)"""
        ini = IniFile(self.cfg.settings_file)
        if ini.read("General", "Unlocked", "0") == "1":
            return self._shake_tip_once()
        from tkinter import simpledialog
        for _ in range(5):
            code = simpledialog.askstring(APP, "Enter the code to use %s:" % APP, parent=self.root, show="•")
            if code is None:
                break
            if code.strip().lower() == "sem":
                ini.write("General", "Unlocked", "1")
                return self._shake_tip_once()
            messagebox.showerror(APP, "Wrong code.", parent=self.root)
        self.root.destroy()
        os._exit(0)

    def _shake_tip_once(self):
        """Show the 'turn off screen shake' notice the first time this version starts."""
        try:
            ini = IniFile(self.cfg.settings_file)
            if ini.read("General", "ShakeTipShown", "") == "1":
                return
            messagebox.showwarning("%s - important" % APP, SHAKE_TIP, parent=self.root)
            ini.write("General", "ShakeTipShown", "1")
        except Exception:
            pass

    # --------------------------------------------------------------------------- build --

    def _build(self):
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="%s  by sem" % APP, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(top, text=CREDITS, style="Hint.TLabel", justify="left").grid(row=1, column=0, sticky="w")
        ttk.Label(top, text=SHAKE_TIP_SHORT, style="Warn.TLabel", justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.upd_bar = ttk.Frame(top)
        self.upd_lbl = ttk.Label(self.upd_bar, text="", style="Upd.TLabel")
        self.upd_lbl.pack(side="left")
        self.upd_btn = ttk.Button(self.upd_bar, text="Update", command=self.do_update)
        self.upd_btn.pack(side="left", padx=8)
        self.upd_info = None
        self.start_btn = ttk.Button(top, text="▶  Start", style="Start.TButton", command=self.toggle)
        self.start_btn.grid(row=0, column=1, rowspan=2, sticky="e")
        top.columnconfigure(0, weight=1)

        prof = ttk.Frame(self.root, padding=(12, 2))
        prof.pack(fill="x")
        ttk.Label(prof, text="Profile").pack(side="left")
        self.profile_var = tk.StringVar()
        self.profile_box = ttk.Combobox(prof, textvariable=self.profile_var, state="readonly", width=18)
        self.profile_box.pack(side="left", padx=6)
        self.profile_box.bind("<<ComboboxSelected>>", lambda e: self.switch_profile(self.profile_var.get()))
        for text, cmd in (("Save", self.save_profile), ("New", self.new_profile),
                          ("Duplicate", self.dup_profile), ("Delete", self.delete_profile),
                          ("Restore defaults", self.restore_defaults)):
            ttk.Button(prof, text=text, command=cmd, width=len(text) + 2).pack(side="left", padx=2)

        stat = ttk.Frame(self.root, padding=(12, 4))
        stat.pack(fill="x")
        self.task_lbl = ttk.Label(stat, text="Idle", style="Task.TLabel")
        self.task_lbl.pack(side="left")
        self.runtime_lbl = ttk.Label(stat, text="", style="Hint.TLabel")
        self.runtime_lbl.pack(side="right")
        self.action_lbl = ttk.Label(self.root, text="", style="Hint.TLabel", padding=(12, 0))
        self.action_lbl.pack(fill="x")

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=10, pady=8)
        for name, keys in TABS:
            self._field_tab(name, keys)
        self._field_tab("Other rods", [f[1] for f in PROFILE_FIELDS
                                       if f[1] not in SHOWN and f[0] in ("Minigame", "Rods")],
                        note="Settings for rods and features that aren't ported yet. They're kept in your profile.")
        self._appraise_tab()
        self._app_tab()
        self._test_tab()
        self._log_tab()

    def _scroll_frame(self, parent):
        canvas = tk.Canvas(parent, bg="#1e2228", highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, padding=10)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        def wheel(e):
            canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.num == 4 else 1), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        return inner

    def _field_tab(self, name, keys, note=None):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text=name)
        f = self._scroll_frame(tab)
        r = 0
        if note:
            ttk.Label(f, text=note, style="Hint.TLabel", wraplength=640).grid(row=r, column=0, columnspan=4, sticky="w", pady=(0, 8))
            r += 1
        for key in keys:
            _, _, _, ftype = FIELD[key]
            ttk.Label(f, text=nice(key)).grid(row=r, column=0, sticky="w", padx=(0, 10), pady=3)
            if key == "RodName":
                var = tk.StringVar()
                w = self._rod_picker(f, var, r)
                self.vars[key] = var
                r += 2
                continue
            if ftype == "bool":
                var = tk.BooleanVar()
                w = ttk.Checkbutton(f, variable=var)
            elif ftype in CHOICES or ftype == "totemsel":
                var = tk.StringVar()
                opts = CHOICES.get(ftype, ["None"])
                w = ttk.Combobox(f, textvariable=var, values=opts, state="readonly", width=24)
            else:
                var = tk.StringVar()
                w = ttk.Entry(f, textvariable=var, width=32 if key in COLOR_KEYS else 14)
            w.grid(row=r, column=1, sticky="w", pady=3)
            self.vars[key] = var
            if key in COLOR_KEYS:
                sw = tk.Label(f, width=3, relief="solid", bd=1, bg="#000000")
                sw.grid(row=r, column=2, padx=4)
                self.swatches[key] = sw
                var.trace_add("write", lambda *a, k=key: self._update_swatch(k))
                bf = ttk.Frame(f)
                bf.grid(row=r, column=3, sticky="w")
                ttk.Button(bf, text="Pick", width=5, command=lambda k=key: self.arm_pick(k, False)).pack(side="left")
                ttk.Button(bf, text="+Add", width=5, command=lambda k=key: self.arm_pick(k, True)).pack(side="left", padx=2)
            if key in HINTS:
                ttk.Label(f, text=HINTS[key], style="Hint.TLabel").grid(row=r, column=4, sticky="w", padx=6)
            r += 1

    def _rod_picker(self, f, var, r):
        """Searchable list of every Fisch rod; picking one sets the solver, mode and colours."""
        from .rods import ALL_RODS
        ttk.Label(f, text="Your Rod", style="Task.TLabel").grid(row=r, column=0, sticky="w", pady=(0, 2))
        box = ttk.Combobox(f, textvariable=var, values=ALL_RODS, width=32)
        box.grid(row=r, column=1, columnspan=3, sticky="w", pady=(0, 2))
        self.rod_desc = ttk.Label(f, text="", style="Hint.TLabel", wraplength=560, justify="left")
        self.rod_desc.grid(row=r + 1, column=1, columnspan=4, sticky="w", pady=(0, 10))

        def filt(_e=None):
            t = var.get().lower()
            box["values"] = [n for n in ALL_RODS if t in n.lower()] or ALL_RODS
        box.bind("<KeyRelease>", filt)
        box.bind("<<ComboboxSelected>>", lambda e: self.pick_rod(var.get()))
        box.bind("<Return>", lambda e: self.pick_rod(var.get()))
        var.trace_add("write", lambda *a: self._show_rod_desc())
        return box

    def _show_rod_desc(self):
        from .rods import ALL_RODS, describe
        name = self.vars["RodName"].get() if "RodName" in self.vars else ""
        if not hasattr(self, "rod_desc"):
            return
        if name in ALL_RODS:
            self.rod_desc.configure(text=describe(name, SUPPORTED_RODS))
        elif name:
            self.rod_desc.configure(text="Not a rod name from the wiki list - pick one from the list.")
        else:
            self.rod_desc.configure(text="Pick your rod: the right minigame mode and colours are set for you.")

    def pick_rod(self, name):
        from .rods import ALL_RODS, apply_rod, describe
        match = [n for n in ALL_RODS if n.lower() == name.strip().lower()]
        if not match:
            self._show_rod_desc()
            return
        name = match[0]
        self.vars["RodName"].set(name)
        current = {k: v.get() for k, v in self.vars.items()}
        for k, val in apply_rod(name, current).items():
            if k in self.vars:
                self.vars[k].set(str(val))
        self.status.log('Rod set to "%s": %s (press Save to keep it)' % (name, describe(name, SUPPORTED_RODS)))

    # -------------------------------------------------------------------------- updates --

    def save_update_settings(self):
        ini = IniFile(self.cfg.settings_file)
        ini.write("Update", "Token", self.upd_token.get().strip())
        ini.write("Update", "AutoCheck", "1" if self.upd_auto.get() else "0")
        ini.write("Update", "AutoInstall", "1" if self.upd_inst.get() else "0")
        self.status.log("Update settings saved.")

    def _update_key(self):
        from . import updater
        k = self.upd_token.get().strip()
        if k:
            return k
        exe_dir = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else None
        return updater.key_from_file(exe_dir, self.base)

    def check_update(self, manual=False):
        from . import updater

        def work():
            try:
                info = updater.check(self._update_key())
            except updater.UpdateError as e:
                if manual:
                    self.status.log("Update check: %s" % e)
                return
            if not info:
                if manual:
                    self.status.log("You have the newest version (%s)." % __version__)
                return
            self.q.put(("call", lambda: self._show_update(info)))
        threading.Thread(target=work, daemon=True).start()

    def _update_tick(self):
        if not self.upd_info:
            self.check_update()
        self.root.after(30 * 60 * 1000, self._update_tick)

    def _show_update(self, info):
        self.upd_info = info
        self.upd_lbl.configure(text="Update available: %s (you have %s)" % (info[0], __version__.split("-py")[0]))
        self.upd_bar.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.status.log("Update %s is available.%s"
                        % (info[0], (" What's new: " + info[3]) if info[3] else ""))
        if self.upd_inst.get() and getattr(sys, "frozen", False):
            self._auto_install_wait()

    def _auto_install_wait(self):
        """Install by itself, but never in the middle of fishing or an auto appraisal."""
        busy = (self.engine and self.engine.running) or (getattr(self, "appraiser", None) and self.appraiser.running)
        if busy:
            self.upd_lbl.configure(text="Update %s will install when you stop the macro" % self.upd_info[0])
            self.root.after(5000, self._auto_install_wait)
            return
        self.upd_lbl.configure(text="Installing update %s..." % self.upd_info[0])
        self.do_update()

    def do_update(self):
        from . import updater
        if not self.upd_info:
            return
        if self.engine and self.engine.running:
            self.engine.stop()
        tag, url, size, _notes = self.upd_info
        self.upd_btn.configure(state="disabled")
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        dest = os.path.join(exe_dir, "semmacros_new.exe")
        try:
            open(dest, "ab").close()
        except OSError:
            dest = os.path.join(tempfile.gettempdir(), "semmacros_new.exe")

        def prog(p):
            self.q.put(("call", lambda: self.upd_lbl.configure(text="Downloading %s... %d%%" % (tag, p))))

        def work():
            try:
                updater.download(url, self._update_key(), dest, prog)
                updater.apply_and_restart(dest)
            except updater.UpdateError as e:
                self.status.log("Update failed: %s" % e)
                self.q.put(("call", lambda: (self.upd_btn.configure(state="normal"),
                                             self.upd_lbl.configure(text="Update failed - see Log"))))
                return
            self.q.put(("call", self._quit_for_update))
        threading.Thread(target=work, daemon=True).start()

    def _quit_for_update(self):
        self.status.log("Restarting into the new version...")
        try:
            self.root.destroy()
        finally:
            os._exit(0)

    # ------------------------------------------------------------------- auto appraisal --

    def _appraise_ini(self):
        return IniFile(self.cfg.settings_file)

    def _appraise_tab(self):
        from . import appraise as ap
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Auto Appraisal")
        f = self._scroll_frame(tab)
        _ini = self._appraise_ini()

        class _R:  # IniFile.read gives "ERROR" for a missing key with an empty default
            @staticmethod
            def read(sec, key, default):
                val = _ini.read(sec, key, default)
                return "" if val == "ERROR" else val
        ini = _R()
        ttk.Label(f, text="Auto Appraisal", style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, style="Hint.TLabel", justify="left", text=(
            "Hold the fish, talk to an Appraiser so the options show, then press F4. It picks\n"
            '"Can you appraise it again?" over and over, reads the result on the right of the screen,\n'
            "and stops as soon as the fish gets one of the mutations you picked. F4 stops it any time.\n"
            "Every try costs C$. Shiny and Sparkling stay on the fish anyway, so they aren't in the list.")
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))
        ttk.Label(f, text="Stop on (Ctrl/Shift-click for several):").grid(row=2, column=0, sticky="w")
        box = tk.Listbox(f, selectmode="extended", height=16, width=34, exportselection=False,
                         bg="#2a2f37", fg="#e6e6e6", selectbackground="#3d7be0", highlightthickness=0)
        self._ap_names = []
        for name, mult in ap.STANDARD:
            box.insert("end", "%s  %s" % (name, ("x%g" % mult) if mult else ""))
            self._ap_names.append(name)
        for name, mult in ap.EVENT:
            box.insert("end", "%s  x%g  (event)" % (name, mult))
            self._ap_names.append(name)
        box.grid(row=3, column=0, rowspan=8, sticky="nw", pady=(2, 0))
        saved = [t.strip() for t in ini.read("Appraise", "Targets", "").split(",") if t.strip()]
        for i, n in enumerate(self._ap_names):
            if n in saved:
                box.selection_set(i)
        self._ap_box = box
        self._ap_extra = tk.StringVar(value=", ".join(t for t in saved if t not in self._ap_names))
        self._ap_usekey = tk.BooleanVar(value=ini.read("Appraise", "UseKey", "0") == "1")
        self._ap_delay = tk.StringVar(value=ini.read("Appraise", "DelayMs", "1200"))
        self._ap_max = tk.StringVar(value=ini.read("Appraise", "MaxTries", "300"))
        self._ap_spot = [ini.read("Appraise", "ClickX", ""), ini.read("Appraise", "ClickY", "")]
        r = ttk.Frame(f)
        r.grid(row=3, column=1, rowspan=8, sticky="nw", padx=(16, 0))
        ttk.Label(r, text="Other mutations (comma separated):").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Entry(r, textvariable=self._ap_extra, width=34).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(r, text='How to pick "Can you appraise it again?":').grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Radiobutton(r, text="Click the saved spot", variable=self._ap_usekey, value=False).grid(
            row=3, column=0, columnspan=2, sticky="w")
        ttk.Radiobutton(r, text="Press the 1 key", variable=self._ap_usekey, value=True).grid(
            row=4, column=0, columnspan=2, sticky="w")
        self._ap_spot_lbl = ttk.Label(r, style="Hint.TLabel")
        self._ap_spot_lbl.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._ap_show_spot()
        ttk.Label(r, style="Hint.TLabel", justify="left", text=(
            'To set the spot: hover the mouse over "Can you appraise it again?"\nin Roblox and press F6.')
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 10))
        ttk.Label(r, text="Wait per try (ms):").grid(row=7, column=0, sticky="w")
        ttk.Entry(r, textvariable=self._ap_delay, width=8).grid(row=7, column=1, sticky="w")
        ttk.Label(r, text="Stop after this many tries (0 = never):").grid(row=8, column=0, sticky="w")
        ttk.Entry(r, textvariable=self._ap_max, width=8).grid(row=8, column=1, sticky="w")
        b = ttk.Frame(r)
        b.grid(row=9, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self._ap_btn = ttk.Button(b, text="Start (F4)", command=self.appraise_toggle)
        self._ap_btn.pack(side="left")
        ttk.Button(b, text="Test reading", command=self.appraise_test).pack(side="left", padx=6)
        ttk.Button(b, text="Save", command=self.appraise_save).pack(side="left")
        self._ap_state = ttk.Label(r, text="Not running.", style="Hint.TLabel")
        self._ap_state.grid(row=10, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.appraiser = None

    def _ap_show_spot(self):
        x, y = self._ap_spot
        self._ap_spot_lbl.configure(text=("Click spot: %s, %s" % (x, y)) if x and y else "Click spot: not set yet")

    def _ap_settings(self):
        targets = [self._ap_names[i] for i in self._ap_box.curselection()]
        targets += [t.strip() for t in self._ap_extra.get().split(",") if t.strip()]
        return {"Targets": targets, "ClickX": self._ap_spot[0] or 0, "ClickY": self._ap_spot[1] or 0,
                "UseKey": bool(self._ap_usekey.get()), "DelayMs": self._ap_delay.get() or "1200",
                "MaxTries": self._ap_max.get() or "0"}

    def appraise_save(self):
        st = self._ap_settings()
        ini = self._appraise_ini()
        ini.write("Appraise", "Targets", ",".join(st["Targets"]))
        ini.write("Appraise", "UseKey", "1" if st["UseKey"] else "0")
        ini.write("Appraise", "DelayMs", str(st["DelayMs"]))
        ini.write("Appraise", "MaxTries", str(st["MaxTries"]))
        ini.write("Appraise", "ClickX", str(self._ap_spot[0]))
        ini.write("Appraise", "ClickY", str(self._ap_spot[1]))
        self.status.log("Auto Appraisal settings saved.")

    def appraise_set_spot(self):
        if not winapi.IS_WIN:
            return
        x, y = winapi.cursor_pos()
        self._ap_spot = [str(x), str(y)]
        self._ap_show_spot()
        self.appraise_save()
        self.status.log("Auto Appraisal click spot set to %d, %d." % (x, y))

    def appraise_toggle(self):
        from . import appraise as ap
        if self.appraiser and self.appraiser.running:
            self.appraiser.stop()
            self._ap_state.configure(text="Stopping...")
            return
        if self.engine and self.engine.running:
            self.status.log("Stop the fishing macro first (Auto Appraisal uses the mouse too).")
            return
        self.appraise_save()

        def log(t):
            self.status.log(t)
            self.q.put(("call", lambda: self._ap_state.configure(
                text="Running: %d tries" % (self.appraiser.tries if self.appraiser else 0))))

        def done(t):
            self.status.log(t)
            self.q.put(("call", lambda: (self._ap_state.configure(text=t), self._ap_btn.configure(text="Start (F4)"))))
            if "got " in t:
                try:
                    import winsound
                    winsound.MessageBeep()
                except Exception:
                    pass
        self.appraiser = ap.AutoAppraiser(self._ap_settings(), log, done)
        self._ap_btn.configure(text="Stop (F4)")
        self._ap_state.configure(text="Running...")
        self.appraiser.start()

    def appraise_test(self):
        from . import appraise as ap

        def work():
            try:
                hwnd = winapi.find_roblox()
                if not hwnd:
                    return self.status.log("Test reading: Roblox isn't open.")
                a = self.appraiser or ap.AutoAppraiser(self._ap_settings(), self.status.log, self.status.log)
                b = a.read_block(hwnd)
                if not b:
                    return self.status.log('Test reading: no "Appraised ..." notification on screen right now.')
                got = ap.new_mutation(b)
                self.status.log("Test reading: %s  ->  new mutation: %s" % (" | ".join(b), got or "none"))
            except Exception as e:
                self.status.log("Test reading failed: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def _app_tab(self):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Settings")
        f = ttk.Frame(tab, padding=12)
        f.pack(fill="both", expand=True)
        self.app = {k: tk.StringVar() for k in ("StartStop", "Reload", "Exit", "Capture", "RecordDir")}
        self.app_b = {k: tk.BooleanVar() for k in ("Record", "Suppress", "OnTop", "Minimize")}
        rows = [
            ("Start / Stop hotkey", self._key_setter(f, "StartStop"), "toggles the macro on and off"),
            ("Reload hotkey", self._key_setter(f, "Reload"), "stops and re-reads the profile"),
            ("Exit hotkey", self._key_setter(f, "Exit"), "stops and closes %s" % APP),
            ("Swallow hotkeys", ttk.Checkbutton(f, variable=self.app_b["Suppress"]), "the keys don't reach Roblox (like the AHK)"),
            ("Screen capture", ttk.Combobox(f, textvariable=self.app["Capture"], values=["mss", "dxcam"],
                                            state="readonly", width=10), "dxcam is faster: pip install dxcam"),
            ("Always on top", ttk.Checkbutton(f, variable=self.app_b["OnTop"], command=self._apply_ontop), ""),
            ("Minimize while running", ttk.Checkbutton(f, variable=self.app_b["Minimize"]), ""),
            ("Record fights", ttk.Checkbutton(f, variable=self.app_b["Record"]), "saves what the bot sees, for review"),
            ("Recording folder", ttk.Entry(f, textvariable=self.app["RecordDir"], width=40), ""),
        ]
        for r, (label, w, hint) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            w.grid(row=r, column=1, sticky="w")
            ttk.Label(f, text=hint, style="Hint.TLabel").grid(row=r, column=2, sticky="w", padx=8)
        bf = ttk.Frame(f)
        bf.grid(row=len(rows), column=0, columnspan=3, sticky="w", pady=12)
        ttk.Button(bf, text="Apply", command=self.save_app_settings).pack(side="left")
        ttk.Button(bf, text="Review recordings", command=self.review).pack(side="left", padx=6)
        ttk.Button(bf, text="Open %s folder" % APP, command=lambda: self._open(self.base)).pack(side="left")
        ttk.Label(f, text="Hotkeys: press Change, then the new key (Esc cancels). F9 is kept for colour picking: "
                          "press Pick or +Add next to a colour, hover it in Roblox, then press F9.", style="Hint.TLabel", wraplength=640).grid(row=len(rows) + 1, column=0, columnspan=3, sticky="w")
        n = len(rows) + 2
        ttk.Label(f, text="Updates", style="Head.TLabel").grid(row=n, column=0, sticky="w", pady=(16, 2))
        _ini = IniFile(self.cfg.settings_file)
        tok = _ini.read("Update", "Token", "x")
        self.upd_token = tk.StringVar(value="" if tok in ("x", "ERROR") else tok)
        auto = _ini.read("Update", "AutoCheck", "1")
        self.upd_auto = tk.BooleanVar(value=auto != "0")
        inst = _ini.read("Update", "AutoInstall", "1")
        self.upd_inst = tk.BooleanVar(value=inst != "0")
        ttk.Label(f, text="GitHub key").grid(row=n + 1, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.upd_token, width=40, show="•").grid(row=n + 1, column=1, sticky="w")
        ttk.Label(f, text="or put it in update_key.txt next to the exe", style="Hint.TLabel").grid(
            row=n + 1, column=2, sticky="w", padx=8)
        ttk.Label(f, text="Check at start").grid(row=n + 2, column=0, sticky="w", pady=4)
        ac = ttk.Frame(f)
        ac.grid(row=n + 2, column=1, columnspan=2, sticky="w")
        ttk.Checkbutton(ac, variable=self.upd_auto).pack(side="left")
        ttk.Checkbutton(ac, text="Install updates by itself (restarts when not fishing)",
                        variable=self.upd_inst).pack(side="left", padx=(16, 0))
        ub = ttk.Frame(f)
        ub.grid(row=n + 3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(ub, text="Save key", command=self.save_update_settings).pack(side="left")
        ttk.Button(ub, text="Check for update now", command=lambda: self.check_update(manual=True)).pack(
            side="left", padx=6)
        ttk.Label(f, style="Hint.TLabel", justify="left", wraplength=640, text=(
            "Your settings are kept in %s, so a new version starts with them. Make the key on GitHub: "
            "Settings > Developer settings > Fine-grained tokens > Generate, Repository access: only "
            "fischmacro, Permissions: Contents = Read-only." % self.base)
        ).grid(row=n + 4, column=0, columnspan=3, sticky="w", pady=(8, 0))

    # Tk key names -> the names the hotkey hook understands
    _TK_KEYS = {"Return": "enter", "Escape": "esc", "space": "space", "Tab": "tab", "BackSpace": "backspace",
                "Delete": "delete", "Insert": "insert", "Home": "home", "End": "end", "Prior": "pgup",
                "Next": "pgdn", "Left": "left", "Right": "right", "Up": "up", "Down": "down",
                "backslash": "\\", "minus": "-", "equal": "=", "comma": ",", "period": ".", "slash": "/",
                "semicolon": ";", "apostrophe": "'", "bracketleft": "[", "bracketright": "]", "grave": "`"}

    def _key_setter(self, parent, slot):
        """The key name plus a Change button: press it, then press the new key (Esc cancels)."""
        fr = ttk.Frame(parent)
        ttk.Label(fr, textvariable=self.app[slot], width=10, relief="solid", anchor="center",
                  padding=(4, 2)).pack(side="left")
        btn = ttk.Button(fr, text="Change", width=14, command=lambda: self._listen_key(slot, btn))
        btn.pack(side="left", padx=6)
        return fr

    def _listen_key(self, slot, btn):
        btn.configure(text="Press a key...")
        self._capturing = True
        self.root.focus_force()

        def got(e):
            self.root.unbind("<KeyPress>")
            self._capturing = False
            btn.configure(text="Change")
            name = self.key_name(e.keysym)
            if e.keysym == "Escape":
                return
            if not name:
                self.status.log('"%s" can\'t be used as a hotkey.' % e.keysym)
                return
            taken = [k for k in ("StartStop", "Reload", "Exit") if k != slot and self.app[k].get().lower() == name.lower()]
            if taken or name.lower() == "f9":
                messagebox.showerror(APP, '"%s" is already used by another hotkey.' % name)
                return
            self.app[slot].set(name)
            self.save_app_settings()
        self.root.bind("<KeyPress>", got)

    @classmethod
    def key_name(cls, keysym):
        if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", keysym):
            return keysym
        if len(keysym) == 1 and keysym.isalnum():
            return keysym.lower()
        return cls._TK_KEYS.get(keysym)

    # ------------------------------------------------------------------------ test tab --

    def _test_tab(self):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Test")
        f = ttk.Frame(tab, padding=12)
        f.pack(fill="both", expand=True)
        bf = ttk.Frame(f)
        bf.pack(fill="x")
        ttk.Button(bf, text="1. Find Roblox", command=self.test_find).pack(side="left")
        ttk.Button(bf, text="2. Test click", command=self.test_click).pack(side="left", padx=6)
        self.live_btn = ttk.Button(bf, text="3. Live view: off", command=self.toggle_live, width=18)
        self.live_btn.pack(side="left")
        ttk.Button(bf, text="Save snapshot", command=self.save_snapshot).pack(side="left", padx=6)
        self.test_info = ttk.Label(f, text="", wraplength=900, justify="left", padding=(0, 10))
        self.test_info.pack(fill="x")
        self.live_label = tk.Label(f, bg="#14171b")
        self.live_label.pack(fill="x", pady=4)
        self.live_text = ttk.Label(f, text="", style="Task.TLabel", wraplength=900, justify="left")
        self.live_text.pack(fill="x")
        ttk.Label(f, style="Hint.TLabel", wraplength=900, justify="left", text=(
            "Live view shows the strip the bot reads, with what it detects: green bar = bar, red line = fish it "
            "steers to, yellow ticks = fish-colour matches, cyan ticks = dark-stripe matches. Open it while a "
            "minigame is on screen. If the bar or fish aren't marked, press Save snapshot and send the picture "
            "(it's saved in the semmacro's folder).")).pack(fill="x", pady=(8, 0))
        self.live_on = False
        self.live_img = None

    def _roblox(self):
        if not winapi.IS_WIN:
            self.test_info.configure(text="Testing needs Windows with Roblox open.")
            return None
        hwnd = winapi.find_roblox()
        if not hwnd:
            self.test_info.configure(text="Roblox window NOT found. Open Roblox (the desktop app) and try again.")
        return hwnd

    def test_find(self):
        hwnd = self._roblox()
        if not hwnd:
            return
        x, y, w, h = winapi.client_rect(hwnd)
        exe = winapi._exe_of(hwnd) or "?"
        dpi = winapi.window_dpi(hwnd)
        lines = ['Found Roblox: "%s" (%s). Game area %dx%d at screen %d,%d. Display scale %d%%.'
                 % (winapi._title(hwnd), exe, w, h, x, y, round(dpi / 96 * 100))]
        rob_admin, me_admin = winapi.window_elevated(hwnd), winapi.self_elevated()
        if rob_admin and not me_admin:
            lines.append("PROBLEM: Roblox runs as administrator but semmacro's doesn't, so Windows blocks its "
                         "clicks and keys. Close it, right-click semmacros.pyw > Run as administrator (or run "
                         "Roblox normally).")
        if w < 900 or h < 550:
            lines.append("Note: the Roblox window is small. Start maximizes it; if it stays small, maximize it yourself.")
        if exe == "applicationframehost.exe":
            lines.append("Note: this looks like the Microsoft Store version of Roblox. The normal desktop version "
                         "from roblox.com works best.")
        self.test_info.configure(text="\n".join(lines))
        self.status.log(" ".join(lines))

    def test_click(self):
        hwnd = self._roblox()
        if not hwnd:
            return
        self.test_info.configure(text="Switching to Roblox and holding the left mouse button for 0.5 s...")

        def work():
            winapi.activate(hwnd, 2.0)
            time.sleep(0.4)
            active = winapi.is_active(hwnd)
            winapi.lbutton(True)
            time.sleep(0.5)
            winapi.lbutton(False)
            msg = ("Sent a 0.5 s left-click hold to Roblox. Did your rod start charging / casting? If yes, clicks "
                   "work and the problem is detection: use Live view. If not, check step 1 for an administrator "
                   "problem.") if active else ("Couldn't bring Roblox to the front (Windows refused), so the click "
                   "went elsewhere. Click on Roblox once yourself, then try again.")
            self.q.put(("call", lambda: self.test_info.configure(text=msg)))
            self.status.log(msg)
        threading.Thread(target=work, daemon=True).start()

    def toggle_live(self):
        if self.live_on:
            self.live_on = False
            self.live_btn.configure(text="3. Live view: off")
            return
        hwnd = self._roblox()
        if not hwnd:
            return
        self.save_profile(quiet=True)
        self.live_on = True
        self.live_btn.configure(text="3. Live view: ON")
        threading.Thread(target=self._live_loop, args=(hwnd,), daemon=True).start()

    def _detect_once(self, v, cfg):
        """Run the same detection the fight uses; returns (bar (l, w) or None, fish x, colour cands, stripe cands)."""
        enh = bool(getattr(cfg, "EnhancedDetection", False))
        bar = (v.RunLeft, v.RunWidth) if v.bar_present() else None
        fish = v.get_fish_pos()
        col, stripes = [], []
        if cfg.SpecialRod == "Castbound":
            cb = v.castbound_scan()
            fish = cb[2] if cb else -1
        elif cfg.SpecialRod == "Milk Rod":
            mk = v.milk_scan()
            fish = mk[2] if mk else -1
        elif cfg.SpecialRod == "Halibut Harpoon":
            hb = v.halibut_scan()
            fish = hb[2] if hb else -1
        elif cfg.SpecialRod == "Pinions Aria":
            stripes = v.pinion_fish()
            if stripes:
                ref = bar[0] + bar[1] / 2 if bar else stripes[0]
                fish = min(stripes, key=lambda c: abs(c - ref))
        elif cfg.SpecialRod == "Tryhard Rod":
            if enh:
                from .engine import tryhard_detect
                bar, stripes = tryhard_detect(v)
                if stripes:
                    ref = bar[0] + bar[1] / 2 if bar else stripes[0]
                    fish = min(stripes, key=lambda c: abs(c - ref))
                else:
                    fish = -1
        elif enh and cfg.ControlMode != "Lines":
            col, stripes = v.fish_candidates()
            if bar is None:
                bar = v.bar_measure()
            if col or stripes:
                ref = bar[0] + bar[1] / 2 if bar else 0
                fish = min(col or stripes, key=lambda c: abs(c - ref))
        return bar, fish, col, stripes

    def _live_loop(self, hwnd):
        import base64
        from .replay import png_bytes
        from .vision import Vision
        cfg = Config(self.base)
        v = Vision(cfg)
        geo = None
        frames, t0 = 0, time.time()
        while self.live_on:
            try:
                x, y, w, h = winapi.client_rect(hwnd)
                if (w, h) != geo:
                    geo = (w, h)
                    from .engine import fish_bar_geometry
                    v.setup((x, y), w, h, *fish_bar_geometry(cfg, w, h))
                v.capture_strip((x, y))
                v.new_frame()
                bar, fish, col, stripes = self._detect_once(v, cfg)
                img = self._annotate(v, bar, fish, col, stripes)
                frames += 1
                fps = frames / max(0.001, time.time() - t0)
                txt = "Bar: %s     Fish: %s     Rod: %s     Game area %dx%d     %.0f fps" % (
                    ("found, x %d-%d (%d px)" % (bar[0], bar[0] + bar[1], bar[1])) if bar else "NOT found",
                    ("x %d" % fish) if fish >= 0 else "NOT found", cfg.SpecialRod, w, h, fps)
                self.q.put(("live", base64.b64encode(png_bytes(img)).decode(), txt))
            except Exception as e:
                self.q.put(("live", None, "Live view error: %s" % e))
            time.sleep(0.1)

    def _annotate(self, v, bar, fish, col, stripes):
        import numpy as np
        rgb = v.edge[..., 2::-1]
        W = rgb.shape[1]
        sx = max(1, min(3, 900 // max(1, W)))
        sy = 3
        img = np.repeat(np.repeat(rgb, sy, axis=0), sx, axis=1).copy()
        if img.shape[1] > 900:
            img = img[:, np.linspace(0, img.shape[1] - 1, 900).astype(int)]
        scale = img.shape[1] / W
        hgt = img.shape[0]
        top = 18 * sy

        def col_x(cx):
            return int(round((cx - v.FishBarLeft) * scale))

        def vline(cx, color, y0, y1, wd=2):
            xi = col_x(cx)
            if 0 <= xi < img.shape[1]:
                img[y0:y1, max(0, xi - wd // 2):xi + (wd + 1) // 2] = color
        img[top - 1:top, :] = (90, 90, 90)
        img[top + v.CaptureH * sy:top + v.CaptureH * sy + 1, :] = (90, 90, 90)
        if bar:
            a, b = col_x(bar[0]), col_x(bar[0] + bar[1])
            img[hgt - 8:hgt - 2, max(0, a):max(0, b)] = (0, 230, 0)
        for c in col:
            vline(c, (255, 230, 0), 0, 10)
        for c in stripes:
            vline(c, (0, 220, 255), 10, 20)
        if fish >= 0:
            vline(fish, (255, 30, 30), top, top + v.CaptureH * sy, 3)
        return img

    def save_snapshot(self):
        hwnd = self._roblox()
        if not hwnd:
            return
        from . import capture
        from .replay import write_png
        x, y, w, h = winapi.client_rect(hwnd)
        img = capture.grab(x, y, w, h)
        path = os.path.join(self.base, time.strftime("snapshot_%Y%m%d_%H%M%S.png"))
        write_png(path, img[..., 2::-1].copy())
        self.status.log("Saved " + path)
        self.test_info.configure(text="Saved %s - send this picture if the bar or fish isn't detected." % path)
        self._open(self.base)

    def _log_tab(self):
        tab = ttk.Frame(self.nb)
        self.nb.add(tab, text="Log")
        self.log_box = ScrolledText(tab, bg="#14171b", fg="#d6d6d6", insertbackground="#d6d6d6",
                                    font=("Consolas", 9), relief="flat", height=10)
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

    # ----------------------------------------------------------------- profile <-> form --

    def _profiles(self):
        return sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(self.cfg.profiles_dir, "*.ini")))

    def _load_profile_into_form(self):
        self.profile_box["values"] = self._profiles()
        self.profile_var.set(self.cfg.ActiveProfile)
        prof = IniFile(self.cfg.active_profile_file)
        for key, var in self.vars.items():
            sec, _, default, ftype = FIELD[key]
            raw = prof.read(sec, key, default)
            if raw == "ERROR":
                raw = default
            if key == "RodName" and not str(raw).strip() and prof.read("Minigame", "SpecialRod", "None") in ("None", "ERROR"):
                raw = "Flimsy Rod"  # older profiles: show the default rod
            if ftype == "bool":
                var.set(str(raw).lower() == "true")
            else:
                var.set(raw)

    def _form_values(self):
        out, bad = {}, []
        for key, var in self.vars.items():
            sec, _, default, ftype = FIELD[key]
            if ftype == "bool":
                val = "true" if var.get() else "false"
            else:
                val = str(var.get()).strip()
                if val == "" and default != "" and ftype != "str":
                    val = default
            ok, val = field_ok(ftype, val)
            if not ok:
                bad.append(nice(key))
            out[key] = (sec, val)
        return out, bad

    def save_profile(self, quiet=False):
        vals, bad = self._form_values()
        if bad:
            messagebox.showerror(APP, "These settings aren't valid:\n\n" + "\n".join(bad))
            return False
        prof = IniFile(self.cfg.active_profile_file)
        for key, (sec, val) in vals.items():
            sect = prof._section(sec)
            ent = sect[1].get(key.lower())
            if ent:
                ent[1] = val
            else:
                sect[1][key.lower()] = [key, val]
        prof.save()
        if not quiet:
            self.status.log('Saved profile "%s".' % self.cfg.ActiveProfile)
        return True

    def switch_profile(self, name):
        self.cfg.settings.write("Profiles", "ActiveProfile", name)
        self.cfg = Config(self.base)
        self._load_profile_into_form()
        self.status.log('Switched to profile "%s".' % name)

    def new_profile(self, copy_current=False):
        name = simpledialog.askstring(APP, "Name of the new profile:", parent=self.root)
        if not name:
            return
        name = re.sub(r'[\\/:*?"<>|]', "", name).strip()
        path = os.path.join(self.cfg.profiles_dir, name + ".ini")
        if not name or os.path.exists(path):
            messagebox.showerror(APP, "That profile name is empty or already used.")
            return
        if copy_current:
            if not self.save_profile(quiet=True):
                return
            shutil.copyfile(self.cfg.active_profile_file, path)
        else:
            shutil.copyfile(self.cfg.default_profile_file, path)
            ini = IniFile(path)
            for sec, key, default, _ in PROFILE_FIELDS:
                if sec not in ("Aquarium", "Keeper"):
                    ini._section(sec)[1][key.lower()] = [key, default]
            ini.save()
        self.switch_profile(name)

    def dup_profile(self):
        self.new_profile(copy_current=True)

    def delete_profile(self):
        name = self.cfg.ActiveProfile
        if name.lower() == "default":
            messagebox.showinfo(APP, "The Default profile can't be deleted.")
            return
        if not messagebox.askyesno(APP, 'Delete profile "%s"? This can\'t be undone.' % name):
            return
        os.remove(self.cfg.active_profile_file)
        self.switch_profile("Default")

    def restore_defaults(self):
        if not messagebox.askyesno(APP, "Reset every field shown here to its default value? (Not saved until you press Save.)"):
            return
        for key, var in self.vars.items():
            _, _, default, ftype = FIELD[key]
            var.set(default == "true" if ftype == "bool" else default)

    def _update_swatch(self, key):
        c = first_rgb(self.vars[key].get())
        self.swatches[key].configure(bg=c or "#000000")

    # ---------------------------------------------------------------------- app prefs --

    def _load_app_settings(self):
        s = self.cfg.settings

        def rd(sec, key, default):
            v = s.read(sec, key, default)
            return default if v == "ERROR" else v
        self.app["StartStop"].set(rd("Hotkeys", "StartStop", "F1"))
        self.app["Reload"].set(rd("Hotkeys", "Reload", "o"))
        self.app["Exit"].set(rd("Hotkeys", "Exit", "m"))
        self.app["Capture"].set(rd("PythonGUI", "Capture", "mss"))
        self.app["RecordDir"].set(rd("PythonGUI", "RecordDir", os.path.join(self.base, "Recordings")))
        for k, d in (("Record", "0"), ("Suppress", "1"), ("OnTop", "0"), ("Minimize", "0")):
            self.app_b[k].set(rd("PythonGUI", k, d) == "1")
        self._apply_ontop()

    def save_app_settings(self):
        s = self.cfg.settings
        for key in ("StartStop", "Reload", "Exit"):
            v = self.app[key].get().strip()
            try:
                winapi.vk_of(v) if winapi.IS_WIN else None
            except ValueError:
                messagebox.showerror(APP, 'Unknown key name "%s".' % v)
                return
            s.write("Hotkeys", key, v)
        s.write("PythonGUI", "Capture", self.app["Capture"].get())
        s.write("PythonGUI", "RecordDir", self.app["RecordDir"].get())
        for k, var in self.app_b.items():
            s.write("PythonGUI", k, "1" if var.get() else "0")
        self.cfg = Config(self.base)
        self._start_hotkeys()
        self.status.log("App settings applied.")

    def _apply_ontop(self):
        self.root.attributes("-topmost", bool(self.app_b["OnTop"].get()))

    # ------------------------------------------------------------------------ hotkeys --

    def _start_hotkeys(self):
        if not winapi.IS_WIN:
            return
        from .hotkeys import Hotkeys
        actions = {self.app["StartStop"].get(): lambda: self.q.put(("call", self._hotkey_toggle)),
                   self.app["Reload"].get(): lambda: self.q.put(("call", self.reload)),
                   self.app["Exit"].get(): lambda: self.q.put(("call", self.quit)),
                   "F9": lambda: self.q.put(("call", self.pick_now)),
                   "F4": lambda: self.q.put(("call", self.appraise_toggle)),
                   "F6": lambda: self.q.put(("call", self.appraise_set_spot))}
        if self.hotkeys is None:
            self.hotkeys = Hotkeys(suppress=self.app_b["Suppress"].get())
            threading.Thread(target=self._hook_thread, daemon=True).start()
        self.hotkeys.suppress = self.app_b["Suppress"].get()
        new_map = {}
        for name, cb in actions.items():
            try:
                new_map[winapi.vk_of(name)] = cb
            except ValueError:
                self.status.log('Unknown hotkey "%s" ignored.' % name)
        self.hotkeys.map = new_map
        self.status.log('Hotkeys: %s start/stop, %s reload, %s exit, F9 pick colour, F4 Auto Appraisal, '
                        'F6 set appraisal click spot.'
                        % (self.app["StartStop"].get(), self.app["Reload"].get(), self.app["Exit"].get()))

    def _hook_thread(self):
        try:
            self.hotkeys.run_forever()
        except Exception as e:
            self.status.log("Hotkeys unavailable: %s" % e)

    # ------------------------------------------------------------------- run control --

    def _hotkey_toggle(self):
        if not self._capturing:  # don't start while you're choosing a new key
            self.toggle()

    def toggle(self):
        if self.engine and self.engine.running:
            self.engine.stop()
            self.status.log("Stopping...")
            return
        if self.thread and self.thread.is_alive():
            return
        if not winapi.IS_WIN:
            messagebox.showinfo(APP, "Starting needs Windows with Roblox open.")
            return
        if not self.save_profile(quiet=True):
            return
        from . import capture
        from .engine import Engine
        from .recorder import Recorder
        cfg = Config(self.base)
        if cfg.SpecialRod not in SUPPORTED_RODS:
            messagebox.showwarning(APP, 'The special rod "%s" isn\'t ported yet.\n\nSupported now: %s.'
                                   % (cfg.SpecialRod, ", ".join(SUPPORTED_RODS)))
            return
        for k in ("TotemAuto", "AquariumAuto", "KeeperAuto"):
            if getattr(cfg, k):
                self.status.log("%s is on but isn't ported yet; skipping it." % k)
        capture.BACKEND = self.app["Capture"].get() or "mss"
        self.engine = Engine(cfg, self.status)
        if self.app_b["Record"].get():
            self.engine.recorder = Recorder(self.app["RecordDir"].get())
            self.status.log("Recording fights to " + self.app["RecordDir"].get())
        self.thread = threading.Thread(target=self._run_engine, daemon=True)
        self.thread.start()
        self.start_btn.configure(text="■  Stop", style="Stop.TButton")
        if self.app_b["Minimize"].get():
            self.root.iconify()

    def _run_engine(self):
        self.engine.run()
        if self.engine.recorder:
            self.engine.recorder.flush()
        self.q.put(("stopped",))

    def _stop_and_wait(self):
        if self.engine:
            self.engine.stop()
        if self.thread and self.thread.is_alive():
            self.thread.join(2.0)

    def reload(self):
        self._stop_and_wait()
        self.cfg = Config(self.base)
        self._load_profile_into_form()
        self.status.log("Reloaded the profile.")

    def quit(self):
        self.live_on = False
        self._stop_and_wait()
        if self.engine:
            self.engine.idle()
        self.root.destroy()
        os._exit(0)

    # ------------------------------------------------------------------ colour picking --

    def arm_pick(self, key, add):
        self.pick_target = (key, add)
        self.status.log('Hover the colour for "%s" in Roblox and press F9.' % nice(key))
        self.action_lbl.configure(text='Picking "%s": hover it and press F9' % nice(key))

    def pick_now(self):
        if not self.pick_target:
            return
        from . import capture
        key, add = self.pick_target
        self.pick_target = None
        x, y = winapi.cursor_pos()
        px = capture.grab(x, y, 1, 1)[0, 0]
        hexv = "0x%02X%02X%02X" % (px[2], px[1], px[0])
        cur = self.vars[key].get().strip()
        if add and cur:
            if hexv.lower() not in cur.lower():
                self.vars[key].set(cur + "," + hexv)
        else:
            self.vars[key].set(hexv)
        self.status.log("%s: picked %s (press Save to keep it)." % (nice(key), hexv))
        self.action_lbl.configure(text="")

    # ------------------------------------------------------------------------- review --

    def review(self):
        folder = self.app["RecordDir"].get()
        if not glob.glob(os.path.join(folder, "fight*_part*.npz")):
            messagebox.showinfo(APP, "No recordings in %s yet.\nTurn on \"Record fights\", play a few fights, then try again." % folder)
            return
        self.status.log("Building review images...")

        def work():
            from .replay import review
            try:
                for line in review(folder, 3, self.base):
                    self.status.log(line)
                self.q.put(("call", lambda: self._open(folder)))
            except Exception as e:
                self.status.log("Review failed: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def _open(self, path):
        if hasattr(os, "startfile"):
            os.startfile(path)
        else:
            self.status.log(path)

    # -------------------------------------------------------------------------- pump --

    def _pump(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "set":
                    slot, text = msg[1], msg[2]
                    if slot == "task":
                        shown = text.replace("Current Task: ", "") or "Idle"
                        if shown != self.task_lbl.cget("text"):
                            self.q.put(("log", time.strftime("%H:%M:%S ") + "> " + shown))
                        self.task_lbl.configure(text=shown)
                    elif slot == "action":
                        self.action_lbl.configure(text=text)
                    elif slot == "runtime":
                        catches = self.engine.catches if self.engine else 0
                        self.runtime_lbl.configure(text="%s   ·   catches: %d" % (text, catches))
                elif kind == "log":
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", msg[1] + "\n")
                    if int(self.log_box.index("end-1c").split(".")[0]) > 2000:
                        self.log_box.delete("1.0", "500.0")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                elif kind == "call":
                    msg[1]()
                elif kind == "live":
                    if msg[1]:
                        self.live_img = tk.PhotoImage(data=msg[1])
                        self.live_label.configure(image=self.live_img)
                    self.live_text.configure(text=msg[2])
                elif kind == "stopped":
                    self.start_btn.configure(text="▶  Start", style="Start.TButton")
                    self.task_lbl.configure(text="Idle")
                    if self.root.state() == "iconic" and self.app_b["Minimize"].get():
                        self.root.deiconify()
        except queue.Empty:
            pass
        # the bar finder saves a new bar height to the profile; show it so a later Save keeps it
        eng = self.engine
        if eng is not None and "BarOffsetPct" in self.vars:
            val = str(getattr(eng.cfg, "BarOffsetPct", 0))
            if self._last_offset != val:
                self._last_offset = val
                if self.vars["BarOffsetPct"].get() != val:
                    self.vars["BarOffsetPct"].set(val)
        self.root.after(80, self._pump)

    def run(self):
        self.root.mainloop()


def main(base_dir=None):
    winapi.set_dpi_aware()
    App(base_dir or os.getcwd()).run()


if __name__ == "__main__":
    main()
