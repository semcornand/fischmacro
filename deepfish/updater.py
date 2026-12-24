"""Update check and one-click update from the GitHub repository.

The newest build lives in the repo itself: release/latest.json ({"version": "1.5.1", "notes": ...})
and release/semmacros.exe. The repo is private, so reading it needs a GitHub key (a fine-grained
personal access token with read access to this one repository's contents), typed once in Settings.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from . import __version__

REPO = "semcornand/fischmacro"
CONTENTS = "https://api.github.com/repos/%s/contents/release/%%s?ref=main" % REPO
ASSET = "semmacros.exe"
RAW = "application/vnd.github.raw"


class UpdateError(RuntimeError):
    pass


def vtuple(s):
    return tuple(int(n) for n in re.findall(r"\d+", str(s).split("-py")[0])[:4]) or (0,)


def _req(url, token, accept):
    r = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "semmacros-updater",
                                             "X-GitHub-Api-Version": "2022-11-28"})
    if token:
        # not sent on to the download server GitHub redirects to (it refuses requests that carry it)
        r.add_unredirected_header("Authorization", "Bearer " + token.strip())
    return r


def key_from_file(*dirs):
    """A key in update_key.txt (next to the .exe or in the settings folder), for friends who
    shouldn't have to type one. Only the first line counts."""
    for d in dirs:
        if not d:
            continue
        p = os.path.join(d, "update_key.txt")
        try:
            with open(p, encoding="utf-8-sig") as f:
                k = f.readline().strip()
            if k:
                return k
        except OSError:
            pass
    return ""


def check(token):
    """-> (version, exe_url, size, notes) when a newer version is in the repo, else None."""
    try:
        with urllib.request.urlopen(_req(CONTENTS % "latest.json", token, RAW), timeout=10) as f:
            info = json.loads(f.read().decode("utf-8-sig"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise UpdateError("GitHub refused the key (check it in Settings > Updates).")
        if e.code == 404:
            raise UpdateError("Nothing found. The repo is private: put your GitHub key in Settings > Updates.")
        raise UpdateError("GitHub answered %s." % e.code)
    except (OSError, ValueError) as e:
        raise UpdateError("Couldn't reach GitHub (%s)." % getattr(e, "reason", e))
    ver = str(info.get("version", ""))
    if vtuple(ver) <= vtuple(__version__):
        return None
    return "v" + ver.lstrip("v"), CONTENTS % ASSET, int(info.get("size", 0)), str(info.get("notes", ""))


def download(asset_url, token, dest, progress=None):
    req = _req(asset_url, token, RAW)
    try:
        with urllib.request.urlopen(req, timeout=30) as f, open(dest, "wb") as out:
            total = int(f.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = f.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got * 100 // total)
    except OSError as e:
        raise UpdateError("Download failed (%s)." % getattr(e, "reason", e))
    with open(dest, "rb") as f:
        if f.read(2) != b"MZ":
            raise UpdateError("The download isn't a program file.")


def apply_and_restart(new_exe):
    """Swap the running .exe for new_exe once this process has closed, then start it.
    A running .exe can't be overwritten, so a small batch file waits for it to exit."""
    if not getattr(sys, "frozen", False):
        raise UpdateError("Updating only works from semmacros.exe (this is the .pyw).")
    cur = os.path.abspath(sys.executable)
    bat = os.path.join(tempfile.gettempdir(), "semmacros_update.bat")
    with open(bat, "w", encoding="mbcs" if os.name == "nt" else "utf-8") as f:
        f.write('@echo off\r\n'
                'set n=0\r\n'
                ':wait\r\n'
                'tasklist /FI "PID eq %d" 2>NUL | find "%d" >NUL\r\n'
                'if not errorlevel 1 (\r\n'
                '  set /a n+=1\r\n'
                '  if %%n%% GEQ 60 goto go\r\n'
                '  timeout /t 1 /nobreak >NUL\r\n'
                '  goto wait\r\n'
                ')\r\n'
                ':go\r\n'
                'move /y "%s" "%s" >NUL\r\n'
                'start "" "%s"\r\n'
                'del "%%~f0"\r\n' % (os.getpid(), os.getpid(), new_exe, cur, cur))
    flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True)
