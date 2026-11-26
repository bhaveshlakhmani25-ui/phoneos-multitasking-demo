"""Camera recording pipeline on REAL threads (Python threading).

Capture thread (producer) -> bounded frame buffer (8 slots) -> encoder thread (consumer) -> muxer thread.
Synchronization: semaphore `empty` counts free slots, semaphore `full` counts ready frames,
a mutex protects the buffer. If the buffer is full the capture thread drops the frame instead of
blocking, so the preview never freezes.

The hardware encoder is modelled with time.sleep(), which releases the CPU like a real driver wait.

Run:  python3 pipeline.py        -> compares single-threaded vs multithreaded recording for 3 s
"""
import threading
import time
from collections import deque

FPS = 30
SLOTS = 8


class BoundedBuffer:
    def __init__(self, slots=SLOTS):
        self.q = deque()
        self.mutex = threading.Lock()
        self.empty = threading.Semaphore(slots)
        self.full = threading.Semaphore(0)

    def put(self, item):
        if not self.empty.acquire(blocking=False):
            return False          # buffer full: drop this frame, never block the camera
        with self.mutex:          # critical section
            self.q.append(item)
        self.full.release()
        return True

    def get(self, timeout=0.5):
        if not self.full.acquire(timeout=timeout):
            return None
        with self.mutex:
            item = self.q.popleft()
        self.empty.release()
        return item

    def level(self):
        with self.mutex:
            return len(self.q)


class Recorder:
    """Multithreaded recorder. stats are read by the GUI through snapshot()."""

    def __init__(self, encode_ms=20, fps=FPS):
        self.encode_ms, self.fps = encode_ms, fps
        self.buf = BoundedBuffer()
        self.mux_q = deque()
        self.lock = threading.Lock()
        self.stats = {"captured": 0, "dropped": 0, "encoded": 0, "written": 0}
        self.stop_ev = threading.Event()
        self.threads = [threading.Thread(target=self._capture, name="T3-capture", daemon=True),
                        threading.Thread(target=self._encode, name="T4-encoder", daemon=True),
                        threading.Thread(target=self._mux, name="T6-muxer", daemon=True)]

    def _bump(self, key):
        with self.lock:
            self.stats[key] += 1

    def _capture(self):
        period, n, nxt = 1.0 / self.fps, 0, time.perf_counter()
        while not self.stop_ev.is_set():
            nxt += period
            time.sleep(max(0.0, nxt - time.perf_counter()))  # wait for the camera "frame ready" interrupt
            n += 1
            self._bump("captured")
            if not self.buf.put(n):
                self._bump("dropped")

    def _encode(self):
        while not self.stop_ev.is_set() or self.buf.level():
            f = self.buf.get()
            if f is None:
                continue
            time.sleep(self.encode_ms / 1000.0)  # hardware encoder busy
            self._bump("encoded")
            with self.lock:
                self.mux_q.append(f)

    def _mux(self):
        while not self.stop_ev.is_set() or self.mux_q:
            with self.lock:
                f = self.mux_q.popleft() if self.mux_q else None
            if f is None:
                time.sleep(0.005)
                continue
            self._bump("written")

    def start(self):
        for t in self.threads:
            t.start()
        return self

    def stop(self):
        self.stop_ev.set()
        for t in self.threads:
            t.join(timeout=2)

    def snapshot(self):
        with self.lock:
            s = dict(self.stats)
        s["buffer"] = self.buf.level()
        return s


def single_threaded(seconds, encode_ms=20, fps=FPS):
    """Same work in ONE thread: the camera must wait while the frame is encoded, so frames are missed."""
    period, start = 1.0 / fps, time.perf_counter()
    frames_due = int(seconds * fps)
    nxt, encoded = start, 0
    while time.perf_counter() - start < seconds:
        nxt += period
        time.sleep(max(0.0, nxt - time.perf_counter()))
        time.sleep(encode_ms / 1000.0)  # encode inline: capture is blocked meanwhile
        encoded += 1
        nxt = max(nxt, time.perf_counter())  # frames that arrived during the encode are lost
    return {"frames_due": frames_due, "encoded": encoded, "fps": encoded / seconds}


def multi_threaded(seconds, encode_ms=20, fps=FPS):
    r = Recorder(encode_ms, fps).start()
    time.sleep(seconds)
    r.stop()
    s = r.snapshot()
    s["frames_due"] = int(seconds * fps)
    s["fps"] = s["encoded"] / seconds
    return s


if __name__ == "__main__":
    secs = 3
    print("Recording %d s at %d fps target, encoder needs 20 ms per frame (frame budget is 33 ms)" % (secs, FPS))
    a = single_threaded(secs)
    print("single-threaded : %3d of %d frames saved -> %.1f fps" % (a["encoded"], a["frames_due"], a["fps"]))
    b = multi_threaded(secs)
    print("multithreaded   : %3d of %d frames saved -> %.1f fps (dropped %d)" % (b["encoded"], b["frames_due"], b["fps"], b["dropped"]))
    print("\nOverload test: encoder slowed to 45 ms per frame (slower than the 33 ms frame budget)")
    c = multi_threaded(secs, encode_ms=45)
    print("multithreaded   : captured %d, encoded %d, dropped %d at the full buffer; preview never blocked" % (c["captured"], c["encoded"], c["dropped"]))
