# semmacro's by sem

A Python port of **DeepFish BETA v1.1.7** by **Yato** (Roblox Fisch fishing macro), with the
Precision/Lines control adapted from IRUS IDIOTPROOF / IRUS COMET by **AsphaltCake**.

**Personal use only.** DeepFish's licence doesn't allow sharing modified builds, so keep this
repository private and don't hand out the .exe. Get DeepFish itself from Yato.

## Use
Settings, profiles and recordings
are kept in `%APPDATA%\semmacros`, so a new version starts with them. F1 starts/stops.
Get `release/semmacros.exe` from this repo and run it. The app shows **Update** at the top when a newer one is pushed. Because this repo is private,
that needs a GitHub key (fine-grained token, only this repo, Contents: Read-only), entered once
in Settings > Updates.

## For friends (Yato said OK, friends only)
Either add them as collaborators (they make their own read-only key), or send them privately
`semmacros.exe` plus a file `update_key.txt` with a read-only key on its first line, to put next to
the exe. Never commit `update_key.txt` (it's in .gitignore). Updates then install by themselves.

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
