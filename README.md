# semmacro's by sem

A Python port of **DeepFish BETA v1.1.7** by **Yato** (Roblox Fisch fishing macro), with the
Precision/Lines control adapted from IRUS IDIOTPROOF / IRUS COMET by **AsphaltCake**.

**Personal use only.** DeepFish's licence doesn't allow sharing modified builds, so keep this
repository private and don't hand out the .exe. Get DeepFish itself from Yato.

## Use
Settings, profiles and recordings
are kept in `%APPDATA%\semmacros`, so a new version starts with them. F1 starts/stops.
Get `release/semmacros.exe` from this repo and run it. The app shows **Update** at the top when a newer one is pushed. Updates install by themselves (no key needed).

## AutoHotkey edition
`release/semmacros.ahk` is the same macro written for **AutoHotkey v2** (install it from
autohotkey.com, then double-click the file). No exe, so antivirus has nothing to flag. It shares
its settings with the exe version (`%APPDATA%\semmacros`) and updates itself from
`release/semmacros.ahk` / `release/latest_ahk.json`. So far it covers casting, shaking and the
minigame with Precision control, the rod picker (all rods and their colours) and every special
rod the exe has (Tryhard, Pinions Aria, Halibut, Darkheart, Requiem, Bellona, Castbound, Milk,
MiguRod, Remembrance, Verdant Oath, Duskwire, Dreambreaker). Auto Appraisal is still exe-only.

## Make a new version
1. Bump `__version__` in `deepfish/__init__.py` and the numbers in `build/version.txt`.
2. Build the exe on Windows (Python 3.12):
   ```
   pip install numpy mss pyinstaller
   copy build\launcher.py .
   pyinstaller --noconfirm --onefile --windowed --noupx --name semmacros ^
     --version-file build\version.txt --collect-submodules deepfish ^
     --hidden-import mss.windows --hidden-import mss.tools --paths . launcher.py
   ```
3. Copy `dist\semmacros.exe` into `release/`, set `"version"` (and `"size"`, `"notes"`) in
   `release/latest.json`, commit and push. Older copies then show the Update button.

`python build/make_single_file.py` makes `dist/semmacros.pyw`, a one-file script version.
Tests: `python -m pytest tests`.
