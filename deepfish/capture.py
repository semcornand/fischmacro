"""Screen capture (replaces the GDI BitBlt into DIB sections).

Default backend: mss (GDI). Optional: dxcam (DXGI Desktop Duplication, much faster), chosen
with `--capture dxcam` after `pip install dxcam`; regions off the primary monitor fall back to mss.
"""
import threading

import numpy as np

_local = threading.local()
BACKEND = "mss"
_dx = {"cam": None, "failed": False, "last": {}, "size": None}


def _sct():
    s = getattr(_local, "sct", None)
    if s is None:
        import mss
        s = _local.sct = mss.mss()
    return s


def _grab_mss(x, y, w, h):
    shot = _sct().grab({"left": int(x), "top": int(y), "width": w, "height": h})
    return np.frombuffer(shot.raw, dtype=np.uint8).reshape(shot.height, shot.width, 4)


def _grab_dx(x, y, w, h):
    if _dx["failed"]:
        return None
    if _dx["cam"] is None:
        try:
            import dxcam
            _dx["cam"] = dxcam.create(output_idx=0, output_color="BGRA")
            _dx["size"] = (_dx["cam"].width, _dx["cam"].height)
        except Exception:
            _dx["failed"] = True
            return None
    sw, sh = _dx["size"]
    if x < 0 or y < 0 or x + w > sw or y + h > sh:
        return None
    key = (x, y, w, h)
    img = _dx["cam"].grab(region=(x, y, x + w, y + h))
    if img is None:  # no new desktop frame: the previous capture is still current
        return _dx["last"].get(key)
    img = np.ascontiguousarray(img)
    _dx["last"][key] = img
    return img


def grab(x, y, w, h):
    """Screen rectangle -> (h, w, 4) uint8 BGRA array (same byte order as a 32-bit DIB)."""
    x, y, w, h = int(x), int(y), max(1, int(w)), max(1, int(h))
    if BACKEND == "dxcam":
        img = _grab_dx(x, y, w, h)
        if img is not None:
            return img
    return _grab_mss(x, y, w, h)
