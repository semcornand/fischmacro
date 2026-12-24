"""Gated alpha-beta tracker for the fish and the bar.

Turns per-frame candidate positions into a smooth position + velocity:
  * picks the candidate nearest the prediction, ignoring one-frame outliers (sparkles, decoys)
  * re-acquires when the same far-away candidate shows up on several frames (a real jump)
  * coasts on the prediction through short dropouts, then reports "lost" instead of a stale value
"""


class Track:
    def __init__(self, alpha=0.65, beta=0.18, gate=45.0, coast=0.25, confirm=3, vmax=6000.0):
        self.alpha, self.beta = alpha, beta
        self.gate, self.coast, self.confirm, self.vmax = gate, coast, confirm, vmax
        self.reset()

    def reset(self):
        self.x = self.v = 0.0
        self.t = self.seen_t = 0.0
        self.valid = False
        self.pend_x, self.pend_n, self.pend_v, self.pend_t = 0.0, 0, 0.0, 0.0

    def predict(self, t):
        return self.x + self.v * (t - self.t) if self.valid else None

    def _accept(self, z, t):
        dt = t - self.t
        if dt <= 1e-4:
            self.x = z
            return
        xp = self.x + self.v * dt
        r = z - xp
        self.x = xp + self.alpha * r
        self.v = max(-self.vmax, min(self.vmax, self.v + self.beta * r / dt))
        self.t = t

    def update(self, t, cands, prefer=None):
        """cands: candidate positions this frame (best-first order when nothing is tracked).
        Returns True if a measurement was used, False if coasting/lost."""
        if not self.valid:
            if not cands:
                return False
            z = cands[0] if prefer is None else min(cands, key=lambda c: abs(c - prefer))
            self.x, self.v, self.t, self.seen_t, self.valid = z, 0.0, t, t, True
            self.pend_n = 0
            return True
        xp = self.predict(t)
        gate = self.gate + abs(self.v) * min(0.1, t - self.seen_t)
        near = [c for c in cands if abs(c - xp) <= gate]
        if near:
            self._accept(min(near, key=lambda c: abs(c - xp)), t)
            self.seen_t = t
            self.pend_n = 0
            return True
        if cands:  # something far away: a real jump if it persists
            if self.pend_n:
                dtp = max(1e-3, t - self.pend_t)
                exp = self.pend_x + self.pend_v * dtp  # where the pending track should be by now
                z = min(cands, key=lambda c: abs(c - exp))
                # a fast fish moves a lot between frames: follow it if it moves consistently
                if abs(z - exp) <= max(12.0, 0.6 * self.gate):
                    self.pend_v = (z - self.pend_x) / dtp if self.pend_n >= 1 else 0.0
                    self.pend_n += 1
                else:
                    self.pend_n, self.pend_v = 1, 0.0
            else:
                z = cands[0] if len(cands) == 1 or prefer is None else min(cands, key=lambda c: abs(c - prefer))
                self.pend_n, self.pend_v = 1, 0.0
            self.pend_x, self.pend_t = z, t
            # the old position has nothing near it any more and one clear reading remains: switch sooner
            need = 2 if len(cands) == 1 else self.confirm
            if self.pend_n >= need:
                self.x, self.t, self.seen_t = z, t, t
                self.v = max(-self.vmax, min(self.vmax, self.pend_v))
                self.pend_n = 0
                return True
        if t - self.seen_t > self.coast:
            self.valid = False
        return False

    def pos(self, t, lead=0.0):
        """Position at time t + lead, or -1 if lost."""
        if not self.valid:
            return -1
        return self.x + self.v * (t - self.t + lead)

