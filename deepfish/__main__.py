"""DeepFish (Python port) - run with:  python -m deepfish --dir "C:\\path\\to\\DeepFish"

Original macro: DeepFish BETA, Copyright (c) 2026 Yato. Precision/Lines control adapted by Yato
from IRUS IDIOTPROOF / IRUS COMET by AsphaltCake (https://www.youtube.com/@AsphaltCake).
"""
import argparse
import os
import subprocess
import sys
import threading

from . import winapi
from .config import Config
from .engine import SUPPORTED_RODS, Engine
from .status import Status

CREDITS = ("DeepFish BETA by Yato - Python port.  "
           "Precision/Lines control adapted from IRUS IDIOTPROOF / IRUS COMET by AsphaltCake.")
NOT_PORTED = ("TotemAuto", "AquariumAuto", "KeeperAuto")


def load_config(base, status):
    cfg = Config(base)
    if cfg.warnings:
        status.log("Invalid settings in %s.ini were reset to defaults: %s" % (cfg.ActiveProfile, ", ".join(cfg.warnings)))
    for k in NOT_PORTED:
        if getattr(cfg, k):
            status.log("Note: %s is on in the profile but is not ported yet - it will be skipped." % k)
    if cfg.WebhookOn:
        status.log("Note: the Discord webhook is not ported yet - it will be skipped.")
    return cfg


def main():
    ap = argparse.ArgumentParser(prog="python -m deepfish", description=CREDITS)
    ap.add_argument("--dir", default=".", help="folder holding Settings.ini and Profiles\\ (your DeepFish folder)")
    ap.add_argument("--record", metavar="DIR", help="save what the bot sees during fights (review with python -m deepfish.replay DIR)")
    ap.add_argument("--capture", choices=("mss", "dxcam"), default="mss", help="screen capture backend (dxcam is faster; pip install dxcam)")
    ap.add_argument("--no-suppress", action="store_true",
                    help="let the hotkeys also reach other programs (AHK blocked them)")
    args = ap.parse_args()

    if not winapi.IS_WIN:
        sys.exit("DeepFish only runs on Windows.")
    winapi.set_dpi_aware()
    from . import capture
    from .hotkeys import Hotkeys
    from .recorder import Recorder
    capture.BACKEND = args.capture
    recorder = Recorder(args.record) if args.record else None

    status = Status()
    status.log(CREDITS)
    cfg = load_config(args.dir, status)
    state = {"engine": Engine(cfg, status), "thread": None}

    def toggle():
        eng = state["engine"]
        if eng.running:
            eng.stop()
            return
        t = state["thread"]
        if t and t.is_alive():
            return
        new_cfg = load_config(args.dir, status)  # pick up profile edits made since the last run
        if new_cfg.SpecialRod not in SUPPORTED_RODS:
            status.log('Special rod "%s" is not ported yet. Supported now: %s.' % (new_cfg.SpecialRod, ", ".join(SUPPORTED_RODS)))
            return
        eng = state["engine"] = Engine(new_cfg, status)
        eng.recorder = recorder
        state["thread"] = threading.Thread(target=eng.run, daemon=True)
        state["thread"].start()

    def shutdown():
        eng = state["engine"]
        eng.stop()
        t = state["thread"]
        if t and t.is_alive():
            t.join(2.0)
        eng.idle()
        if recorder:
            recorder.flush()

    def reload():
        shutdown()
        subprocess.Popen([sys.executable, "-m", "deepfish"] + sys.argv[1:])
        os._exit(0)

    def quit_():
        shutdown()
        os._exit(0)

    hk = Hotkeys(suppress=not args.no_suppress)
    hk.add(cfg.StartStopKey, toggle)
    hk.add(cfg.ReloadKey, reload)
    hk.add(cfg.ExitKey, quit_)
    status.log('Profile "%s", rod "%s", control "%s", cast "%s".' % (cfg.ActiveProfile, cfg.SpecialRod, cfg.ControlMode, cfg.CastMode))
    status.log('Press "%s" to Start/Stop, "%s" to Reload, "%s" to Exit.' % (cfg.StartStopKey, cfg.ReloadKey, cfg.ExitKey))
    try:
        hk.run_forever()
    except KeyboardInterrupt:
        quit_()


if __name__ == "__main__":
    main()
