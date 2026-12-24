"""Review a --record folder:  python -m deepfish.replay DIR [--every 3] [--profile-dir DIR]

Writes DIR/review_fightNNN_partMM.png: one row per sampled frame, the strip magnified 2x, with
  green  = bar span the bot used          red    = fish position the bot used
  yellow = fish candidates found by colour cyan  = fish candidates found by shape
and prints how often bar and fish were found and how jumpy the fish track was.
With --profile-dir it also re-runs today's detectors on the recorded frames.
"""
import argparse
import glob
import json
import os
import struct
import zlib

import numpy as np


def png_bytes(rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))


def write_png(path, rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _mark(img, x, color, y0, y1):
    x = int(round(x))
    if 0 <= x < img.shape[1]:
        img[y0:y1, max(0, x - 1):x + 1] = color


def review(folder, every=3, profile_dir=None):
    """Write review PNGs for every recorded fight part; returns one summary line per part."""
    lines = []
    vision = None
    if profile_dir:
        from .config import Config
        from .vision import Vision
        vision = Vision(Config(profile_dir))

    for path in sorted(glob.glob(os.path.join(folder, "fight*_part*.npz"))):
        d = np.load(path)
        frames, meta = d["frames"], json.loads(str(d["meta"]))
        geo = json.load(open(path.split("_part")[0] + ".json"))
        left = geo["FishBarLeft"]
        if vision is not None:
            vision.setup((0, 0), geo["WindowWidth"], geo["WindowHeight"], left, left + frames.shape[2],
                         geo["FishBarTop"], geo["FishBarTop"] + frames.shape[1] - 39)
        rows, fish_seen, bar_seen, jumps, prev = [], 0, 0, 0, None
        for i, (f, m) in enumerate(zip(frames, meta)):
            if vision is not None:
                vision.set_frame(f)
                m = dict(m)
                m["cands_colour"], m["cands_shape"] = vision.fish_candidates()
                bm = vision.bar_measure()
                m["bar"] = list(bm) if bm else None
            fish_seen += m.get("fish", -1) >= 0
            bar_seen += m.get("bar") is not None
            if m.get("fish", -1) >= 0:
                if prev is not None and abs(m["fish"] - prev) > 40:
                    jumps += 1
                prev = m["fish"]
            if i % every:
                continue
            img = np.repeat(np.repeat(f[..., 2::-1], 2, axis=0), 2, axis=1).copy()
            h = img.shape[0]
            if m.get("bar"):
                bl, bw = m["bar"]
                x0, x1 = int((bl - left) * 2), int((bl - left + bw) * 2)
                img[h - 6:h - 2, max(0, x0):max(0, x1)] = (0, 220, 0)
            for c in m.get("cands_colour", []):
                _mark(img, (c - left) * 2, (255, 230, 0), 0, 8)
            for c in m.get("cands_shape", []):
                _mark(img, (c - left) * 2, (0, 220, 255), 8, 16)
            if m.get("fish", -1) >= 0:
                _mark(img, (m["fish"] - left) * 2, (255, 0, 0), 0, h)
            rows.append(img)
            rows.append(np.full((2, img.shape[1], 3), 255, np.uint8))
        n = len(frames)
        out = path.replace(".npz", ".png").replace("fight", "review_fight")
        if rows:
            write_png(out, np.concatenate(rows[:600]))
        lines.append("%s: %d frames  bar found %.0f%%  fish found %.0f%%  fish jumps >40px: %d  -> %s"
                     % (os.path.basename(path), n, 100 * bar_seen / n, 100 * fish_seen / n, jumps, os.path.basename(out)))
    return lines


def main():
    ap = argparse.ArgumentParser(prog="python -m deepfish.replay")
    ap.add_argument("folder")
    ap.add_argument("--every", type=int, default=3, help="use every Nth frame in the picture")
    ap.add_argument("--profile-dir", help="re-run current detectors with this DeepFish folder's profile")
    a = ap.parse_args()
    for line in review(a.folder, a.every, a.profile_dir):
        print(line)


if __name__ == "__main__":
    main()
