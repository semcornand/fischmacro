"""Bundle the deepfish package + GUI into one double-clickable file:  python build/make_single_file.py"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = ["__init__", "util", "colors", "paths", "updater", "extra_rods", "config", "winapi", "capture", "vision", "uiedge", "perfect_cast",
           "twig", "tracking", "tryhard", "rods", "notes", "engine", "hotkeys", "recorder", "replay", "appraise", "gui"]

HEADER = r'''"""
semmacro's by sem - single-file edition, based on DeepFish BETA.  Double-click to run (Windows, Python 3.9+).

    DeepFish BETA, Copyright (c) 2026 Yato. Personal use only: don't redistribute or publish
    modified builds (the original licence). Precision/Lines control adapted by Yato from
    IRUS IDIOTPROOF / IRUS COMET by AsphaltCake - https://www.youtube.com/@AsphaltCake

Settings.ini and the Profiles folder live next to this file, exactly like the AHK version, so you can drop
it into your existing DeepFish folder to keep your profiles. First run offers to install numpy
and mss (one time). Generated from the deepfish package by build/make_single_file.py.
"""
import importlib.abc
import importlib.util
import os
import subprocess
import sys
import threading


def _ensure_dependencies():
    missing = [m for m in ("numpy", "mss") if importlib.util.find_spec(m) is None]
    if not missing:
        return
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    if not messagebox.askyesno("semmacro's", "semmacro's needs these Python packages: %s.\n\nInstall them now? "
                               "(one time, about 30 MB)" % ", ".join(missing)):
        sys.exit(0)
    win = tk.Toplevel(root)
    win.title("semmacro's")
    tk.Label(win, text="Installing %s...\nThis can take a minute." % ", ".join(missing), padx=30, pady=20).pack()
    result = {}
    exe = sys.executable
    alt = os.path.join(os.path.dirname(exe), "python.exe")
    if exe.lower().endswith("pythonw.exe") and os.path.exists(alt):
        exe = alt

    def work():
        try:
            p = subprocess.run([exe, "-m", "pip", "install", "--user"] + missing, capture_output=True, text=True,
                               creationflags=0x08000000 if os.name == "nt" else 0)
            result["rc"], result["out"] = p.returncode, (p.stdout + p.stderr)[-1500:]
        except Exception as e:
            result["rc"], result["out"] = 1, str(e)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        root.update()
        t.join(0.05)
    win.destroy()
    if result.get("rc") != 0:
        messagebox.showerror("semmacro's", "Installing failed. Open a command prompt and run:\n\n"
                             "    py -m pip install numpy mss\n\nDetails:\n" + result.get("out", ""))
        sys.exit(1)
    root.destroy()
    import site
    importlib.invalidate_caches()
    if site.getusersitepackages() not in sys.path:
        sys.path.append(site.getusersitepackages())


_SOURCES = {}
'''

FOOTER = r'''

class _EmbeddedFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Serves the embedded deepfish package, so this one file is all you need."""

    def find_spec(self, name, path=None, target=None):
        if name == "deepfish" or (name.startswith("deepfish.") and name[9:] in _SOURCES):
            return importlib.util.spec_from_loader(name, self, is_package=(name == "deepfish"))
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        key = "__init__" if module.__name__ == "deepfish" else module.__name__[9:]
        if key == "__init__":
            module.__path__ = []
        exec(compile(_SOURCES[key], "deepfish/%s.py" % key, "exec"), module.__dict__)


sys.meta_path.insert(0, _EmbeddedFinder())

def _app_dir():
    if getattr(sys, "frozen", False):  # the .exe: keep Settings.ini/Profiles next to the .exe
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(sys.argv[0]))


def _crash_box(text):
    """pythonw / the .exe have no console, so show start-up errors instead of closing silently."""
    try:
        d = os.path.join(os.environ.get("APPDATA") or _app_dir(), "semmacros")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "semmacros_error.txt"), "w", encoding="utf-8") as fh:
            fh.write(text)
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("semmacro's", "semmacro's could not start:\n\n" + text[-1800:] +
                             "\n\n(Also saved to semmacros_error.txt)")
        r.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        if not getattr(sys, "frozen", False):
            _ensure_dependencies()
        from deepfish import paths
        from deepfish.gui import main
        data = paths.data_dir()  # settings live in %APPDATA%\\semmacros so new versions keep them
        paths.migrate(_app_dir(), data)
        main(data)
    except SystemExit:
        raise
    except BaseException:
        import traceback
        _crash_box(traceback.format_exc())
        sys.exit(1)
'''


def build(out_path):
    parts = [HEADER]
    for m in MODULES:
        with open(os.path.join(ROOT, "deepfish", m + ".py"), encoding="utf-8") as fh:
            parts.append("_SOURCES[%r] = %r\n" % (m, fh.read()))
    parts.append(FOOTER)
    with open(out_path, "w", encoding="utf-8", newline="\r\n") as fh:
        fh.write("".join(parts))
    return out_path


if __name__ == "__main__":
    out = os.path.join(ROOT, "dist", "semmacros.pyw")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    print(build(out))
