"""Console status: replaces the in-game tooltips."""
import sys
import threading
import time


class Status:
    def __init__(self, refresh=0.25):
        self.slots = {"task": "", "action": "", "runtime": ""}
        self._lock = threading.Lock()
        self._last = ""
        t = threading.Thread(target=self._loop, args=(refresh,), daemon=True)
        t.start()

    def set(self, slot, text):
        with self._lock:
            if slot == "task" and text and text != self.slots.get("task"):
                self._print_line(text)
            self.slots[slot] = text

    def log(self, text):
        with self._lock:
            self._print_line(text)

    def _print_line(self, text):
        sys.stdout.write("\r" + " " * len(self._last) + "\r" + time.strftime("%H:%M:%S ") + text + "\n")
        self._last = ""
        sys.stdout.flush()

    def _loop(self, refresh):
        while True:
            time.sleep(refresh)
            with self._lock:
                line = "  ".join(v for k, v in self.slots.items() if k != "task" and v)[:150]
                if line != self._last:
                    pad = max(0, len(self._last) - len(line))
                    sys.stdout.write("\r" + line + " " * pad)
                    sys.stdout.flush()
                    self._last = line
