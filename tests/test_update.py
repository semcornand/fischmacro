"""Updates and the kept settings folder."""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from deepfish import paths, updater  # noqa: E402


def test_version_compare():
    assert updater.vtuple("v1.5.0") > updater.vtuple("1.4.2-py.1")
    assert updater.vtuple("v1.4.2") == updater.vtuple("1.4.2-py.1")
    assert updater.vtuple("v1.10.0") > updater.vtuple("1.9.9-py.1")


def test_check_finds_newer_release(monkeypatch):
    rel = {"version": "99.0.0", "notes": "new stuff", "size": 5}
    seen = {}

    def fake(req, timeout=0):
        seen["auth"] = req.unredirected_hdrs.get("Authorization")
        return io.BytesIO(json.dumps(rel).encode())
    monkeypatch.setattr(updater.urllib.request, "urlopen", fake)
    info = updater.check("tok123")
    assert info[0] == "v99.0.0" and "release/semmacros.exe" in info[1]
    assert seen["auth"] == "Bearer tok123"
    rel["version"] = "0.1"
    assert updater.check("tok123") is None


def test_settings_move_once():
    old, new = tempfile.mkdtemp(), tempfile.mkdtemp()
    open(os.path.join(old, "Settings.ini"), "w").write("[General]\nX=1\n")
    os.makedirs(os.path.join(old, "Profiles"))
    open(os.path.join(old, "Profiles", "Default.ini"), "w").write("a")
    assert paths.migrate(old, new)
    assert os.path.exists(os.path.join(new, "Profiles", "Default.ini"))
    open(os.path.join(old, "Settings.ini"), "w").write("changed")
    assert not paths.migrate(old, new)  # never overwrites the kept ones
    assert "X=1" in open(os.path.join(new, "Settings.ini")).read()


def test_key_file():
    d = tempfile.mkdtemp()
    assert updater.key_from_file(d) == ""
    open(os.path.join(d, "update_key.txt"), "w").write("abc123\nignored\n")
    assert updater.key_from_file(None, d) == "abc123"
