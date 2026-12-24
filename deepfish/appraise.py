"""Auto Appraisal: keep re-appraising the held fish at an Appraiser until it gets a mutation
you picked, then stop.

Each round picks the dialogue's first option ("Can you appraise it again?"), then reads the
"Appraised ..." notification on the right of the screen with Windows' built-in text recognition
(Windows.Media.Ocr, the same engine the Snipping Tool uses; no download needed) and stops when one
of your mutations shows up there.
"""
import difflib
import os
import re
import subprocess
import tempfile
import threading
import time

from . import capture, winapi

# Mutations the Appraiser can give, from the Fisch wiki's mutation table (rblxguide.com,
# December 2026). Shiny and Sparkling stay on a fish through appraisals, so they're left out.
STANDARD = [("Petrified", 8), ("Gusty", 7.5), ("Shrouded", 7), ("Prismatic", 6.5), ("Bioluminescent", 6),
            ("Mythical", 5.5), ("Abyssal", 5.5), ("Spirit", 5.2), ("Greedy", 5), ("Harmonized", 4.2),
            ("Crimson", 4), ("Entrenched", 4), ("Vined", 3.5), ("Fossilized", 3.3), ("Blighted", 3),
            ("Scorched", 3), ("Lunar", 2.5), ("Midas", 2.5), ("Webbed", 2.5), ("Electric", 2.1),
            ("Silver", 1.8), ("Glossy", 1.6), ("Hexed", 1.5), ("Mosaic", 1.5), ("Darkened", 1.5),
            ("Frozen", 1.5), ("Negative", 1.3), ("Translucent", 1.3), ("Amber", 1.2), ("Albino", 1.2),
            ("Corn", 1.02), ("Poisoned", 0.9), ("Decayed", None)]
EVENT = [("Super-Tanned", 10), ("Jack-o'", 9.5), ("Nightmare", 8.8), ("Paradise", 8), ("Liberty", 7.42),
         ("Necrotic", 7.4), ("Eldritch", 7), ("Tropical", 7), ("Wicked", 6.6), ("Spooky", 6), ("Frightful", 6),
         ("Eerie", 6), ("Beached", 6), ("Doomed", 6), ("Grim", 6), ("Vile", 6), ("Pumpkin", 4), ("Awesome", 3),
         ("Batty", 2.5), ("Tanned", 1.5)]

KEEP = {"shiny", "sparkling"}  # always on the fish, never "new"

_PS = r'''
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
try { $null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime] } catch { }
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
try { $null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] } catch { }
$null = [Windows.Foundation.IAsyncOperation`1, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
try { $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] } catch { }
$null = [Windows.Storage.Streams.RandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
try { $null = [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] } catch { }
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) {
    $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$eng = $null
try {
    $null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
    $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new("en-US"))
} catch { }
if (-not $eng) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $eng) { "<<NOOCR>>"; [Console]::Out.Flush(); exit }
"<<READY>>"; [Console]::Out.Flush()
while ($null -ne ($p = [Console]::In.ReadLine())) {
    try {
        $f = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
        $s = Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $d = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $b = Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $r = Await ($eng.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
        foreach ($l in $r.Lines) { $l.Text }
        $b.Dispose(); $s.Dispose()
    } catch { "<<ERR>> $_" }
    "<<END>>"; [Console]::Out.Flush()
}
'''


class OcrError(RuntimeError):
    pass


class WinOcr:
    """One PowerShell process kept running; send it an image path, get the text lines back."""

    def __init__(self):
        self.p = None
        self.dir = tempfile.mkdtemp(prefix="semmacros_ocr_")
        self.lock = threading.Lock()

    def _start(self):
        script = os.path.join(self.dir, "ocr.ps1")
        with open(script, "w", encoding="utf-8-sig") as f:
            f.write(_PS)
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        try:
            self.p = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=flags, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as e:
            raise OcrError("Couldn't start Windows PowerShell for text recognition (%s)." % e)
        first = self._read_line(20)
        if first != "<<READY>>":
            self.close()
            if first == "<<NOOCR>>":
                raise OcrError("Windows has no English text recognition installed. Add it in Windows Settings: "
                               "Time & language > Language & region > English > Language options > "
                               "Optical character recognition.")
            raise OcrError("Windows text recognition didn't start: %s" % (first or "no answer"))

    def _read_line(self, timeout):
        out = []

        def rd():
            out.append(self.p.stdout.readline())
        t = threading.Thread(target=rd, daemon=True)
        t.start()
        t.join(timeout)
        return out[0].strip() if out else None

    def read(self, png_path):
        with self.lock:
            if self.p is None or self.p.poll() is not None:
                self._start()
            self.p.stdin.write(png_path + "\n")
            self.p.stdin.flush()
            lines = []
            deadline = time.time() + 10
            while time.time() < deadline:
                ln = self._read_line(max(0.1, deadline - time.time()))
                if ln is None:
                    break
                if ln == "<<END>>":
                    return lines
                if ln.startswith("<<ERR>>"):
                    raise OcrError("Text recognition failed: " + ln[7:].strip())
                lines.append(ln)
            self.close()
            raise OcrError("Text recognition didn't answer in time.")

    def close(self):
        if self.p is not None:
            try:
                self.p.kill()
            except Exception:
                pass
            self.p = None


def save_png(bgra, path, scale=2):
    """Write a captured BGRA region as an RGB PNG, scaled up (small game text reads better)."""
    import numpy as np
    from mss import tools
    rgb = np.ascontiguousarray(bgra[..., 2::-1])
    if scale > 1:
        rgb = rgb.repeat(scale, axis=0).repeat(scale, axis=1)
    data = tools.to_png(rgb.tobytes(), (rgb.shape[1], rgb.shape[0]))
    for attempt in range(3):
        try:
            with open(path, "wb") as f:
                f.write(data)
            return
        except OSError:
            if attempt == 2:
                raise
            time.sleep(0.1)


def _words(s):
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", s)


_HEAD = re.compile(r"[a4]?pp?r[a@][il1j!|]s[e3]?d", re.I)


def _is_head(ln):
    """'Appraised <old name of the fish>' starts each notification ('Weight Appraised' doesn't)."""
    return bool(_HEAD.search(ln)) and not re.search(r"we[il1]ght", ln, re.I)


def latest_block(lines):
    """The newest appraisal notification: its 'Appraised ...' line and the lines under it
    ('Weight ...', 'Mutation ...'), up to the next notification."""
    for i, ln in enumerate(lines):
        if _is_head(ln):
            block = [ln]
            for nxt in lines[i + 1:i + 4]:
                if _is_head(nxt):
                    break
                block.append(nxt)
            return block
    return None


def mutation_line(block):
    """-> ('changed' | 'removed' | other verb | '', the words after it)."""
    for ln in (block or [])[1:]:
        m = re.search(r"mutat[il1]on\W*(\w+)(.*)", ln, re.I)
        if m:
            verb = m.group(1).lower()
            verb = "removed" if verb.startswith("remov") else "changed" if verb.startswith("chan") else verb
            return verb, " ".join(_words(m.group(2)))
    return "", ""


def new_mutation(block):
    """The mutation this appraisal gave. Measured from a recording: the 'Appraised' line shows the
    fish as it WAS; the new mutation is only in 'Mutation Changed ↑ Frozen'. 'Mutation Removed'
    (or no mutation line) means it has none now. -> word(s) after 'Changed', or ''."""
    for ln in (block or [])[1:]:
        m = re.search(r"mutat[il1]on\W*(\w+)(.*)", ln, re.I)
        if not m:
            continue
        if m.group(1).lower().startswith("remov"):
            continue
        words = [w for w in _words(m.group(2)) if len(w) > 1 or w.isupper()]
        if words:
            return " ".join(words)
    return ""


def find_target(block, targets):
    """-> the picked mutation the newest appraisal gave, or None."""
    got = new_mutation(block).lower()
    if not got:
        return None
    got_words = [w.lower() for w in _words(got)]
    for t in targets:
        tl = t.lower()
        if tl in KEEP:
            continue
        if tl in got or tl.replace("-", "") in got.replace("-", "").replace(" ", ""):
            return t
        for w in got_words:
            if len(w) >= 4 and difflib.SequenceMatcher(None, w, tl).ratio() >= 0.84:
                return t
    return None


class AutoAppraiser:
    """Runs in its own thread; log(text) and done(text) report back to the GUI."""

    def __init__(self, settings, log, done):
        self.s = settings  # dict: Targets(list), ClickX, ClickY, UseKey(bool), DelayMs, MaxTries
        self.log = log
        self.done = done
        self.running = False
        self.ocr = WinOcr()
        self.tries = 0

    # --- screen -----------------------------------------------------------------------
    def _region(self, hwnd):
        cx, cy, cw, ch = winapi.client_rect(hwnd)
        return cx + int(cw * 0.50), cy + int(ch * 0.45), int(cw * 0.50), int(ch * 0.45)

    def read_block(self, hwnd):
        """Read the notification area twice: as captured, and with only the bright text kept
        (black on white; reads far better over the game world). Dark mutation names (Darkened,
        Shrouded...) vanish in the second, so the first fills those in."""
        import numpy as np
        x, y, w, h = self._region(hwnd)
        img = capture.grab(x, y, w, h)
        # a fresh name every time: Windows (the text reader, or antivirus scanning new files) can
        # still have the last one open, and overwriting it fails with "Invalid argument"
        self._n = getattr(self, "_n", 0) + 1
        p1 = os.path.join(self.ocr.dir, "shot%d.png" % self._n)
        p2 = os.path.join(self.ocr.dir, "text%d.png" % self._n)
        self._cleanup(self._n - 3)
        save_png(img, p1)
        bright = img[..., :3].max(axis=2) > 175
        txt = np.where(bright, 0, 255).astype(np.uint8)
        save_png(np.dstack([txt, txt, txt, txt]), p2)
        thr = latest_block(self.ocr.read(p2))
        raw = latest_block(self.ocr.read(p1))
        if thr is None:
            return raw
        verb, _ = mutation_line(thr)
        if verb != "removed" and not new_mutation(thr) and raw and new_mutation(raw):
            thr = thr + [ln for ln in raw[1:] if re.search(r"mutat", ln, re.I)]
        return thr

    def _cleanup(self, upto):
        """Delete screenshots from earlier rounds; ones still in use are left for next time."""
        for name in os.listdir(self.ocr.dir):
            m = re.match(r"(?:shot|text)(\d+)\.png$", name)
            if m and int(m.group(1)) <= upto:
                try:
                    os.remove(os.path.join(self.ocr.dir, name))
                except OSError:
                    pass

    # --- input ------------------------------------------------------------------------
    def pick_option(self):
        if self.s.get("UseKey"):
            winapi.key_tap("1")
            return
        x, y = int(self.s["ClickX"]), int(self.s["ClickY"])
        winapi.mouse_move_screen(x, y)
        time.sleep(0.03)
        winapi.mouse_move_rel(1, 0)  # Roblox only notices hover after a real move
        time.sleep(0.03)
        winapi.mouse_move_rel(-1, 0)
        time.sleep(0.05)
        winapi.lbutton(True)
        time.sleep(0.05)
        winapi.lbutton(False)

    # --- loop -------------------------------------------------------------------------
    def start(self):
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.running = False

    def _run(self):
        try:
            self._loop()
        except Exception as e:
            self.running = False
            self.done("Auto Appraisal stopped: %s" % e)

    def _loop(self):
        targets = [t for t in self.s["Targets"] if t.strip()]
        if not targets:
            self.running = False
            return self.done("Pick at least one mutation first.")
        if not self.s.get("UseKey") and not (self.s.get("ClickX") or self.s.get("ClickY")):
            self.running = False
            return self.done('Set the click spot first: hover over "Can you appraise it again?" and press F6.')
        hwnd = winapi.find_roblox()
        if not hwnd:
            self.running = False
            return self.done("Roblox isn't open.")
        winapi.activate(hwnd)
        time.sleep(0.2)
        self.log("Auto Appraisal: looking for %s. Press F4 to stop." % ", ".join(targets))
        prev = self.read_block(hwnd)
        prev_txt = " ".join(prev) if prev else ""
        unseen = 0
        self.tries = 0
        try:
            max_tries = int(float(self.s.get("MaxTries") or 0))
        except ValueError:
            max_tries = 0
        try:
            delay = int(float(self.s.get("DelayMs") or 1200))
        except ValueError:
            delay = 1200
        delay = max(0.8, delay / 1000)  # the game needs ~1 s to answer; faster just misses results
        while self.running:
            if max_tries and self.tries >= max_tries:
                self.running = False
                return self.done("Auto Appraisal: stopped after %d tries without a match." % self.tries)
            if not winapi.is_active(hwnd):
                self.running = False
                return self.done("Auto Appraisal stopped: Roblox isn't the active window anymore.")
            self.pick_option()
            self.tries += 1
            time.sleep(delay * 0.6)
            block, deadline = None, time.time() + delay * 0.4 + 2.5
            while self.running and time.time() < deadline:
                b = self.read_block(hwnd)
                if b and " ".join(b) != prev_txt:
                    block = b
                    break
                time.sleep(0.15)
            if not self.running:
                break
            if block is None:
                unseen += 1
                self.log("Try %d: no new appraisal result seen." % self.tries)
                if unseen >= 3:
                    self.running = False
                    return self.done("Auto Appraisal stopped: no appraisal result after 3 tries. Is the "
                                     "Appraiser's dialogue open, and is the click spot right?")
                continue
            unseen = 0
            prev_txt = " ".join(block)
            self.log("Try %d: %s" % (self.tries, " | ".join(block)))
            hit = find_target(block, targets)
            if hit:
                self.running = False
                return self.done("Auto Appraisal: got %s after %d tries! Stopped." % (hit, self.tries))
        self.done("Auto Appraisal stopped after %d tries." % self.tries)
