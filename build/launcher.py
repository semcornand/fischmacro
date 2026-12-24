"""semmacro's by sem - .exe entry point."""
import os
import sys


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
            pass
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
