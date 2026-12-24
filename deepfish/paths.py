"""Where settings live: %APPDATA%\\semmacros on Windows (~/.semmacros elsewhere), not next to
the .exe, so a new version (or a moved/deleted .exe) keeps Settings.ini, Profiles and recordings."""
import os
import shutil

KEEP = ("Settings.ini", "Profiles", "Recordings")


def data_dir():
    root = os.environ.get("APPDATA") if os.name == "nt" else None
    d = os.path.join(root, "semmacros") if root else os.path.join(os.path.expanduser("~"), ".semmacros")
    os.makedirs(d, exist_ok=True)
    return d


def migrate(old_dir, new_dir):
    """First start of a version that keeps settings in new_dir: copy the old ones over once."""
    if not old_dir or os.path.abspath(old_dir) == os.path.abspath(new_dir):
        return False
    if os.path.exists(os.path.join(new_dir, "Settings.ini")):
        return False
    moved = False
    for name in KEEP:
        src = os.path.join(old_dir, name)
        dst = os.path.join(new_dir, name)
        try:
            if os.path.isdir(src) and not os.path.exists(dst):
                shutil.copytree(src, dst)
                moved = True
            elif os.path.isfile(src):
                shutil.copy2(src, dst)
                moved = True
        except OSError:
            pass
    return moved
