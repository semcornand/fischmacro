"""Settings.ini and Profiles/*.ini, read and written the same way the AHK script did.

The INI files stay compatible with the original, so you can point this at your existing
DeepFish folder and keep your profiles.
"""
import os

from .util import is_number, to_number

PROFILE_FIELDS = [
    ('General', 'AutoLowerGraphics', 'true', 'bool'),
    ('General', 'AutoGraphicsDelay', '50', 'num'),
    ('General', 'AutoZoomInCamera', 'true', 'bool'),
    ('General', 'AutoZoomDelay', '50', 'num'),
    ('General', 'AutoEnableCameraMode', 'true', 'bool'),
    ('General', 'AutoCameraDelay', '5', 'num'),
    ('General', 'AutoLookDownCamera', 'true', 'bool'),
    ('General', 'AutoLookDelay', '200', 'num'),
    ('General', 'AutoBlurCamera', 'false', 'bool'),
    ('General', 'AutoBlurDelay', '50', 'num'),
    ('General', 'RestartDelay', '1000', 'num'),
    ('General', 'HoldRodCastDuration', '1000', 'num'),
    ('General', 'WaitForBobberDelay', '1000', 'num'),
    ('General', 'NavigationKey', '\\', 'str'),
    ('General', 'RodSlotKey', '1', 'str'),
    ('General', 'BagSlotKey', '2', 'str'),
    ('General', 'UnstickAfter', '2', 'num'),
    ('Cast', 'CastMode', 'Normal', 'castmode'),
    ('Cast', 'PerfectGreenColor', '0x60AA4A', 'str'),
    ('Cast', 'PerfectWhiteColor', '0xFFFEF3', 'str'),
    ('Cast', 'PerfectGreenTolerance', '0', 'num'),
    ('Cast', 'PerfectWhiteTolerance', '0', 'num'),
    ('Cast', 'PerfectFailTimeout', '20', 'num'),
    ('Cast', 'PerfectReleaseTiming', '0', 'num'),
    ('Cast', 'PerfectWaitCycles', '1', 'num'),
    ('Shake', 'ShakeMode', 'Navigation', 'shakemode'),
    ('Shake', 'FishBarColorTolerance', '3', 'num'),
    ('Shake', 'ShakeAreaLeftPct', '21', 'num'),
    ('Shake', 'ShakeAreaRightPct', '79', 'num'),
    ('Shake', 'ShakeAreaTopPct', '25', 'num'),
    ('Shake', 'ShakeAreaBottomPct', '88', 'num'),
    ('Shake', 'NavigationShakeFailsafe', '30', 'num'),
    ('Shake', 'NavigationSpamDelay', '10', 'num'),
    ('Minigame', 'ControlMode', 'Precision', 'controlmode'),
    ('Minigame', 'BarCalculationFailsafe', '60', 'num'),
    ('Minigame', 'FishColor', '0x434B5B', 'str'),
    ('Minigame', 'BarLeftColor', '0xF1F1F1', 'str'),
    ('Minigame', 'BarRightColor', '0xF1F1F1', 'str'),
    ('Minigame', 'BarColorTolerance', '3', 'num'),
    ('Minigame', 'ArrowColor', '0x848587', 'str'),
    ('Minigame', 'ArrowColorTolerance', '3', 'num'),
    ('Minigame', 'StabilizerLoop', '10', 'num'),
    ('Minigame', 'SideBarRatio', '0.8', 'num'),
    ('Minigame', 'SideBarWaitMultiplier', '4.5', 'num'),
    ('Minigame', 'SpecialRod', 'None', 'specialrod'),
    ('Minigame', 'PinionNotes', 'Keep fish', 'notemode'),
    ('Minigame', 'HalibutGoForMark', 'true', 'bool'),
    ('Minigame', 'RemembranceMode', 'Living', 'remembrancemode'),
    ('Minigame', 'NoteColor', '0xB2CFFF', 'str'),
    ('Minigame', 'NoteColorTolerance', '15', 'num'),
    ('Minigame', 'NoteBias', '100', 'num'),
    ('Minigame', 'NoteRegionHeight', '1000', 'num'),
    ('Minigame', 'NoteHandoff', '50', 'num'),
    ('Minigame', 'LullRadiusPct', '16', 'num'),
    ('Minigame', 'LullPivotUp', '26', 'num'),
    ('Minigame', 'LullLightLum', '90', 'num'),
    ('Minigame', 'LullArmDelta', '45', 'num'),
    ('Minigame', 'LullTrigPct', '10', 'num'),
    ('Minigame', 'LullClearMs', '100', 'num'),
    ('Minigame', 'LullMinDeg', '4', 'num'),
    ('Minigame', 'ReelMinHold', '200', 'num'),
    ('Minigame', 'ReelMinRelease', '200', 'num'),
    ('Minigame', 'ManiaLead', '45', 'num'),
    ('Rods', 'TryhardBarColors', '', 'str'),
    ('Rods', 'TryhardBarTol', '20', 'num'),
    ('Rods', 'TryhardFishColors', '', 'str'),
    ('Rods', 'TryhardFishTol', '14', 'num'),
    ('Rods', 'TryhardTrackColors', '', 'str'),
    ('Rods', 'TryhardTrackTol', '20', 'num'),
    ('Rods', 'CastboundBarColors', '', 'str'),
    ('Rods', 'CastboundBarTol', '20', 'num'),
    ('Rods', 'CastboundFishColors', '0x5522A3', 'str'),
    ('Rods', 'CastboundFishTol', '20', 'num'),
    ('Rods', 'CastboundTrackColors', '', 'str'),
    ('Rods', 'CastboundTrackTol', '20', 'num'),
    ('Rods', 'HalibutPlayMinigame', 'true', 'bool'),
    ('Rods', 'SwClickSigns', 'true', 'bool'),
    ('Rods', 'SwFastClicks', 'false', 'bool'),
    ('Rods', 'SwRetryClicks', 'false', 'bool'),
    ('Rods', 'StellarBarColors', '0x55446D', 'str'),
    ('Rods', 'StellarBarTol', '26', 'num'),
    ('Rods', 'StellarFishColors', '0xAFDAE8', 'str'),
    ('Rods', 'StellarFishTol', '22', 'num'),
    ('Rods', 'StellarHeadColors', '0xFFFFFF', 'str'),
    ('Rods', 'StellarHeadTol', '30', 'num'),
    ('Rods', 'FairyKeyMs', '0', 'num'),
    ('Rods', 'RecordKeyMs', '0', 'num'),
    ('Rods', 'FairyKey', 'Shift', 'rodkey'),
    ('Rods', 'RecordKey', 'Shift', 'rodkey'),
    ('Tuning', 'StableRightMultiplier', '2.1', 'num'),
    ('Tuning', 'StableRightDivision', '1.4', 'num'),
    ('Tuning', 'StableLeftMultiplier', '1.1', 'num'),
    ('Tuning', 'StableLeftDivision', '1.0', 'num'),
    ('Tuning', 'UnstableRightMultiplier', '2.4', 'num'),
    ('Tuning', 'UnstableRightDivision', '1.5', 'num'),
    ('Tuning', 'UnstableLeftMultiplier', '1.3', 'num'),
    ('Tuning', 'UnstableLeftDivision', '1.1', 'num'),
    ('Tuning', 'RightAnkleBreakMultiplier', '1', 'num'),
    ('Tuning', 'LeftAnkleBreakMultiplier', '0.9', 'num'),
    ('Tuning', 'Kp', '0.5', 'num'),
    ('Tuning', 'Kd', '0.3', 'num'),
    ('Tuning', 'VelocitySmoothing', '0.2', 'num'),
    ('Tuning', 'StoppingDistanceMultiplier', '3.0', 'num'),
    ('Keeper', 'KeeperAuto', 'false', 'bool'),
    ('Keeper', 'KeeperEveryCatches', '20', 'num'),
    ('Keeper', 'KeeperRecharges', '1', 'num'),
    ('Keeper', 'KeeperRelicKey', '', 'str'),
    ('Keeper', 'KeeperInvKey', 'g', 'str'),
    ('Keeper', 'KeeperEnchantX', '0', 'num'),
    ('Keeper', 'KeeperEnchantY', '0', 'num'),
    ('Keeper', 'KeeperConfirmX', '0', 'num'),
    ('Keeper', 'KeeperConfirmY', '0', 'num'),
    ('Keeper', 'KeeperBetweenDelay', '2000', 'num'),
    ('Keeper', 'KeeperStepDelay', '100', 'num'),
    ('Keeper', 'KeeperOpenDelay', '100', 'num'),
    ('Aquarium', 'AquariumAuto', 'false', 'bool'),
    ('Aquarium', 'AquariumEveryMin', '63', 'num'),
    ('Aquarium', 'AquariumFoodCount', '12', 'num'),
    ('Aquarium', 'AquariumMaxBuys', '8', 'num'),
    ('Aquarium', 'AquariumStepDelay', '320', 'num'),
    ('Aquarium', 'AquariumOpenDelay', '1500', 'num'),
    ('Aquarium', 'AquariumScrollSteps', '14', 'num'),
    ('Totem', 'TotemAuto', 'false', 'bool'),
    ('Totem', 'TotemPollSec', '20', 'num'),
    ('Totem', 'TotemActDelay', '2500', 'num'),
    ('Totem', 'TotemKeySundial', '', 'str'),
    ('Totem', 'TotemKeyClearcast', '', 'str'),
    ('Totem', 'TotemKeyTempest', '', 'str'),
    ('Totem', 'TotemKeyWindset', '', 'str'),
    ('Totem', 'TotemKeySmokescreen', '', 'str'),
    ('Totem', 'TotemKeyEclipse', '', 'str'),
    ('Totem', 'TotemKeyAurora', '', 'str'),
    ('Totem', 'TotemKeyStarfall', '', 'str'),
    ('Totem', 'TotemKeyShiny', '', 'str'),
    ('Totem', 'TotemKeySparkling', '', 'str'),
    ('Totem', 'TotemKeyMutation', '', 'str'),
    ('Totem', 'TotemSel1', 'Aurora', 'totemsel'),
    ('Totem', 'TotemSel2', 'None', 'totemsel'),
    ('Totem', 'TotemSel3', 'None', 'totemsel'),
    # Python port additions
    ('Minigame', 'RodName', 'Flimsy Rod', 'str'),
    ('Detection', 'EnhancedDetection', 'true', 'bool'),
    ('Detection', 'ColorSlack', '6', 'num'),
    ('Detection', 'PredictLeadMs', '0', 'num'),
    ('Detection', 'AutoFindBar', 'true', 'bool'),
    ('Detection', 'ShakeFollow', 'false', 'bool'),  # off: 1.2.11's ShakeCompensation=true is ignored
    ('Detection', 'MissedClickFix', 'false', 'bool'),  # experimental; off = like 1.2.10
    ('Minigame', 'MinClickMs', '17', 'num'),  # shortest press/release: the game reads the mouse once a frame
    ('Detection', 'BarOffsetPct', '0', 'num'),
]

SPECIAL_RODS = (
    "None", "Pinions Aria", "Requiem", "Darkheart", "Bellona's Waraxe", "Dreambreaker", "Tranquility",
    "Noiseform", "Verdant Oath", "Lullaby", "Castbound", "Remembrance", "MiguRod", "Halibut Harpoon",
    "Splitbranch Twig", "Astraenus Serenade", "Tryhard Rod", "Chasm Stalker", "Stellarwave Melody",
    "Black Fairy", "Recordbreaker", "Duskwire", "Milk Rod",
)
TOTEM_SELS = ("None", "Day", "Night", "Clearcast", "Aurora", "Starfall", "Eclipse", "Tempest", "Windset",
              "Smokescreen", "Shiny", "Sparkling", "Mutation")


class IniFile:
    """Minimal Windows-profile-API-like INI: case-insensitive, order preserving."""

    def __init__(self, path):
        self.path = path
        self.encoding = "utf-8"
        self.sections = {}  # lower name -> [display name, {lower key: [display key, value]}]
        self.order = []
        if os.path.exists(path):
            self._load()

    def _load(self):
        with open(self.path, "rb") as fh:
            raw = fh.read()
        if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            self.encoding = "utf-16"
            text = raw.decode("utf-16")
        else:
            try:
                text = raw.decode("utf-8-sig")
                self.encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
            except UnicodeDecodeError:
                self.encoding = "cp1252"
                text = raw.decode("cp1252", errors="replace")
        cur = None
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith(";"):
                continue
            if s.startswith("[") and "]" in s:
                cur = self._section(s[1:s.index("]")].strip())
                continue
            if cur is None or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            cur[1][k.lower()] = [k, v]

    def _section(self, name):
        low = name.lower()
        if low not in self.sections:
            self.sections[low] = [name, {}]
            self.order.append(low)
        return self.sections[low]

    def read(self, section, key, default=None):
        """IniRead: returns `default` (AHK: "ERROR" when no default) if missing."""
        sec = self.sections.get(section.lower())
        if sec is None or key.lower() not in sec[1]:
            return "ERROR" if default in (None, "") else default
        return sec[1][key.lower()][1]

    def write(self, section, key, value):
        sec = self._section(section)
        ent = sec[1].get(key.lower())
        if ent:
            ent[1] = str(value)
        else:
            sec[1][key.lower()] = [key, str(value)]
        self.save()

    def save(self):
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        out = []
        for low in self.order:
            name, keys = self.sections[low]
            out.append("[%s]" % name)
            out.extend("%s=%s" % (k, v) for k, v in keys.values())
        with open(self.path, "w", encoding=self.encoding, newline="\r\n") as fh:
            fh.write("\n".join(out) + "\n")


def field_ok(ftype, val):
    """ProfFieldOk(): returns (ok, possibly-migrated value)."""
    if ftype == "bool":
        return val in ("true", "false"), val
    if ftype == "shakemode":
        if val.lower() == "click":
            val = "Navigation"
        return val.lower() in ("navigation", "disabled"), val
    if ftype == "specialrod":
        if val.lower() == "pinion aria":
            val = "Pinions Aria"
        return val.lower() in [r.lower() for r in SPECIAL_RODS], val
    if ftype == "notemode":
        return val.lower() in ("keep fish", "always", "off"), val
    if ftype == "remembrancemode":
        return val.lower() in ("living", "departed"), val
    if ftype == "rodkey":
        return val.lower() in ("shift", "ctrl", "alt", "space", "f"), val
    if ftype == "controlmode":
        if val.lower() == "classic":
            val = "Manual"
        return val.lower() in ("manual", "precision", "lines"), val
    if ftype == "castmode":
        return val.lower() in ("normal", "perfect"), val
    if ftype == "totemsel":
        return val.lower() in [t.lower() for t in TOTEM_SELS], val
    if ftype == "num":
        return is_number(val), val
    return True, val


def _canon(ftype, val):
    """AHK compares strings case-insensitively; store the canonical spelling."""
    pools = {"specialrod": SPECIAL_RODS, "totemsel": TOTEM_SELS,
             "shakemode": ("Navigation", "Disabled"), "controlmode": ("Manual", "Precision", "Lines"),
             "castmode": ("Normal", "Perfect"), "remembrancemode": ("Living", "Departed"),
             "rodkey": ("Shift", "Ctrl", "Alt", "Space", "F")}
    for opt in pools.get(ftype, ()):
        if opt.lower() == val.lower():
            return opt
    return val


class Config:
    """All settings as attributes, named exactly as in the AHK script (cfg.FishColor ...)."""

    def __init__(self, base_dir):
        self.base_dir = os.path.abspath(base_dir)
        self.profiles_dir = os.path.join(self.base_dir, "Profiles")
        self.settings_file = os.path.join(self.base_dir, "Settings.ini")
        self.default_profile_file = os.path.join(self.profiles_dir, "Default.ini")
        self.warnings = []
        self.ensure_files()
        self.load_settings()
        self.load_profile()

    def ensure_files(self):
        """EnsureConfigFiles / BuildDefaultProfile."""
        os.makedirs(self.profiles_dir, exist_ok=True)
        if not os.path.exists(self.default_profile_file):
            ini = IniFile(self.default_profile_file)
            for sec, key, default, _t in PROFILE_FIELDS:
                ini._section(sec)[1][key.lower()] = [key, default]
                if sec.lower() not in ini.order:
                    ini.order.append(sec.lower())
            ini.save()
        if not os.path.exists(self.settings_file):
            s = IniFile(self.settings_file)
            for sec, key, v in (("Profiles", "ActiveProfile", "Default"), ("Hotkeys", "StartStop", "F1"),
                                ("Hotkeys", "Reload", "o"), ("Hotkeys", "Exit", "m")):
                s._section(sec)[1][key.lower()] = [key, v]
            s.save()

    def load_settings(self):
        """LoadSettingsFile (the parts the engine uses)."""
        s = self.settings = IniFile(self.settings_file)
        self.ActiveProfile = s.read("Profiles", "ActiveProfile", "Default")
        self.TotemGlobal = s.read("Totem", "Global", "0") == "1"
        # F1 is the start/stop key now; move an untouched old default ("p") over once
        if s.read("PythonGUI", "F1Default", "0") != "1":
            if s.read("Hotkeys", "StartStop", "p").lower() in ("p", "error"):
                s.write("Hotkeys", "StartStop", "F1")
            s.write("PythonGUI", "F1Default", "1")
        self.StartStopKey = s.read("Hotkeys", "StartStop", "F1")
        self.ReloadKey = s.read("Hotkeys", "Reload", "o")
        self.ExitKey = s.read("Hotkeys", "Exit", "m")
        url = s.read("Webhook", "URL", "")
        self.WebhookURL = "" if url == "ERROR" else url
        self.WebhookOn = s.read("Webhook", "Enabled", "0") == "1"
        self.WebhookOnCatch = s.read("Webhook", "OnCatch", "0") == "1"
        self.active_profile_file = os.path.join(self.profiles_dir, self.ActiveProfile + ".ini")
        if not os.path.exists(self.active_profile_file):
            self.ActiveProfile = "Default"
            self.active_profile_file = self.default_profile_file
            s.write("Profiles", "ActiveProfile", "Default")

    def load_profile(self):
        """LoadActiveProfile + AstraMigrateColours + RefreshControlModes."""
        prof = IniFile(self.active_profile_file)
        self.warnings = []
        for sec, key, default, ftype in PROFILE_FIELDS:
            use_settings = sec in ("Aquarium", "Keeper") or (self.TotemGlobal and sec == "Totem")
            src = self.settings if use_settings else prof
            val = src.read(sec, key, default)
            if val == "ERROR" and default == "":
                val = ""
            if val == "" and default != "":
                val = default
            ok, val = field_ok(ftype, val)
            if not ok:
                self.warnings.append(key)
                val = default
                src.write(sec, key, val)
            val = _canon(ftype, val)
            if ftype == "bool":
                val = val == "true"
            elif ftype == "num":
                val = to_number(val)
            setattr(self, key, val)
        self._astra_migrate()
        self._refresh_control_modes()
        if not str(getattr(self, "RodName", "") or "").strip() and self.SpecialRod == "None":
            self.RodName = "Flimsy Rod"  # older profiles: show the default rod

    def _astra_migrate(self):
        if self.SpecialRod == "Astraenus Serenade":
            self.SpecialRod = "None"
            self.ControlMode = "Precision"
            if ((self.FishColor == "0x434B5B" and self.BarLeftColor == "0xF1F1F1" and self.BarRightColor == "0xF1F1F1")
                    or (self.FishColor == "0x8C7A7E" and self.BarLeftColor == "0xCCC19A" and self.BarRightColor == "0x845AC0")):
                self.FishColor = "0x98816E"
                self.FishBarColorTolerance = 20
                self.BarLeftColor = "0xD8C55B"
                self.BarRightColor = "0x9E59FF"
                self.BarColorTolerance = 10
        if self.SpecialRod == "Chasm Stalker":
            self.SpecialRod = "None"

    def _refresh_control_modes(self):
        rod = self.SpecialRod
        if rod == "Noiseform":
            allowed = ["Precision"]
        elif rod in ("Darkheart", "Lullaby", "Black Fairy"):
            allowed = ["Lines"]
        elif rod in ("Pinions Aria", "Duskwire", "Milk Rod", "Castbound"):  # the Python port's own detectors, Precision
            allowed = ["Precision", "Manual"]
        elif rod in ("Remembrance", "Verdant Oath"):
            allowed = ["Precision"]
        elif rod in ("MiguRod", "Halibut Harpoon", "Tryhard Rod", "Stellarwave Melody", "Recordbreaker"):
            allowed = ["Precision"]
        elif rod in ("Requiem", "Bellona's Waraxe", "Dreambreaker"):
            allowed = ["Lines", "Precision"]
        else:
            allowed = ["Manual", "Precision", "Lines"]
        if self.ControlMode not in allowed:
            self.ControlMode = allowed[0]
