"""Record what the bot sees during fights (python -m deepfish --record DIR), for checking
detection on your own setup or sending in for tuning. Replay with: python -m deepfish.replay DIR"""
import json
import os
import time

import numpy as np


class Recorder:
    def __init__(self, folder, max_frames_per_fight=1500, chunk=300):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.max = max_frames_per_fight
        self.chunk = chunk
        self.fight_no = 0
        self.frames, self.meta = [], []
        self.count = 0
        self.part = 0

    def start_fight(self, geometry):
        self.flush()
        self.fight_no += 1
        self.count = self.part = 0
        with open(os.path.join(self.folder, "fight%03d.json" % self.fight_no), "w") as fh:
            json.dump(dict(geometry, started=time.strftime("%Y-%m-%d %H:%M:%S")), fh)

    def add(self, edge, info):
        if self.fight_no == 0 or self.count >= self.max:
            return
        self.frames.append(np.array(edge, copy=True))
        self.meta.append(info)
        self.count += 1
        if len(self.frames) >= self.chunk:
            self.flush()

    def flush(self):
        if not self.frames:
            return
        shapes = {f.shape for f in self.frames}
        if len(shapes) == 1:
            path = os.path.join(self.folder, "fight%03d_part%02d.npz" % (self.fight_no, self.part))
            np.savez_compressed(path, frames=np.stack(self.frames), meta=json.dumps(self.meta))
            self.part += 1
        self.frames, self.meta = [], []
