"""PhoneOS engine: a deterministic model of how a smartphone OS multitasks.

Covers the Case Study 5 concepts:
  * processes and threads  -> Proc / Thread / Job
  * scheduling             -> three policies: RR, PRIORITY, PROPOSED (priority + aging + EAS + cpusets)
  * multi-core             -> 8 heterogeneous cores (4 little, 3 big, 1 prime), thermal throttling
  * interrupts             -> periodic hardware interrupts + user events (touch, call, SMS)
  * memory management      -> RAM accounting, zRAM compression, low-memory killer by oom_adj
  * OS structure           -> every interrupt is traced through the layers in LAYERS

One tick = 10 ms. Pure Python 3.9+, standard library only, no randomness.
"""
from collections import OrderedDict

TICK_MS = 10
LAYERS = ["Hardware", "Linux kernel", "HAL", "Android runtime + libraries", "App framework", "App"]

# name, type, speed (work units per tick), power (energy units per busy tick)
CORES = [("C0", "little", 1.0, 1.0), ("C1", "little", 1.0, 1.0), ("C2", "little", 1.0, 1.0),
         ("C3", "little", 1.0, 1.0), ("C4", "big", 2.0, 3.0), ("C5", "big", 2.0, 3.0),
         ("C6", "big", 2.0, 3.0), ("C7", "prime", 3.0, 5.0)]
THROTTLED_SPEED = {"little": 1.0, "big": 1.0, "prime": 1.5}
THROTTLED_POWER = {"little": 1.0, "big": 1.2, "prime": 1.8}  # DVFS: lower clock, lower voltage

# scheduling classes, lower = more urgent
RT, TOP, FG, SVC, BG = 0, 1, 2, 3, 4
CLASS_NAME = {RT: "real-time", TOP: "top-app", FG: "foreground", SVC: "service", BG: "background"}

POLICIES = ["RR", "PRIORITY", "PROPOSED"]
POLICY_LABEL = {"RR": "Round Robin (no priorities)",
                "PRIORITY": "Priority only (no aging, any core)",
                "PROPOSED": "Proposed: priority + aging + EAS + cpusets"}
AGE_TICKS = 10  # PROPOSED: a waiting job gains one class level per 100 ms waited


class Thread:
    def __init__(self, name, proc, cls, kind, work, period=0, offset=0, deadline=None, frame=False):
        self.name, self.proc, self.cls, self.kind = name, proc, cls, kind
        self.work, self.period, self.offset = work, period, offset
        self.deadline = deadline if deadline is not None else period  # ticks after release
        self.frame = frame  # a missed deadline here is a visible/audible glitch


class Job:
    def __init__(self, thread, now, work=None, deadline=None):
        self.t = thread
        self.release = now
        self.left = thread.work if work is None else work
        d = thread.deadline if deadline is None else deadline
        self.deadline = now + d if d else None
        self.start = None
        self.waited = 0      # consecutive ticks ready but not running (reset when it runs)
        self.last_run = -1


def scenario(heavy=False):
    """The case-study scene: recording video (foreground) with music, Maps, a download and background apps."""
    th = [
        # real-time audio: must run every 10 ms
        Thread("audio-out", "Music", RT, "periodic", 0.5, period=1, frame=True),
        Thread("audio-rec", "Camera", RT, "periodic", 0.5, period=1, frame=True),
        # foreground Camera app, split into threads (the thread model of section 9.2)
        Thread("ui", "Camera", TOP, "periodic", 1.0, period=2, frame=True),
        Thread("preview", "Camera", TOP, "periodic", 2.0, period=2, frame=True),
        Thread("capture", "Camera", TOP, "periodic", 1.5, period=3, offset=1, frame=True),
        Thread("encoder", "Camera", TOP, "periodic", 3.0, period=3, offset=1, frame=True),
        Thread("muxer", "Camera", FG, "periodic", 2.0, period=10, offset=3),
        Thread("surfaceflinger", "System", TOP, "periodic", 1.5, period=2, frame=True),
        # perceptible apps
        Thread("music-decode", "Music", FG, "periodic", 1.0, period=5, offset=2),
        Thread("maps-route", "Maps", FG, "periodic", 3.0, period=10, offset=5),
        Thread("gps", "Maps", FG, "periodic", 1.0, period=100, offset=7),
        # bulk work: always has more to do
        Thread("download", "Downloads", SVC, "bulk", 4.0),
        Thread("email-sync", "Email", BG, "bulk", 3.0),
        Thread("photo-backup", "Photos", BG, "bulk", 4.0),
        # event-driven threads, woken only by interrupts
        Thread("touch", "Camera", TOP, "event", 2.0, deadline=2, frame=True),
        Thread("call-ui", "Phone", TOP, "event", 4.0, deadline=5, frame=True),
        Thread("sms", "Messages", FG, "event", 1.0, deadline=20),
    ]
    if heavy:
        th += [Thread("chrome-tab-1", "Chrome", BG, "bulk", 3.0), Thread("chrome-tab-2", "Chrome", BG, "bulk", 3.0),
               Thread("app-update", "Play Store", BG, "bulk", 4.0), Thread("game-bg", "Game", BG, "bulk", 3.0)]
    return th


# user / hardware events that are not periodic: tick -> interrupt name
def event_script(ticks):
    ev = {}
    for t in range(25, ticks, 50):
        ev.setdefault(t, []).append("touch")
    for t in range(140, ticks, 300):
        ev.setdefault(t, []).append("sms")
    for t in range(300, ticks, 600):
        ev.setdefault(t, []).append("call")
    return ev


INTERRUPTS = {  # interrupt -> (type, source, thread it wakes)
    "touch": ("hardware", "touch controller", "touch"),
    "call": ("hardware", "modem", "call-ui"),
    "sms": ("hardware", "modem", "sms"),
    "frame": ("hardware", "camera ISP", "capture"),
    "gps": ("hardware", "GPS chip", "gps"),
    "dma": ("hardware", "network DMA", "download"),
    "timer": ("hardware", "system timer", None),
}


class Memory:
    """RAM accounting with zRAM and an lmkd-style killer that kills the highest oom_adj first."""
    TOTAL = 8192
    LOW = 700       # MB free: start compressing cached apps into zRAM
    CRITICAL = 350  # MB free: kill
    ZRAM_MAX = 512  # MB of RAM set aside for compressed pages

    def __init__(self):
        self.system = 2400  # kernel + system_server + SystemUI
        self.procs = OrderedDict()  # name -> dict(mb, adj, state, zram)
        # cached apps: the least recently used has the highest oom_adj and is killed first
        for name, mb, adj, state in [("Camera", 1200, 0, "foreground"), ("Music", 300, 200, "perceptible"),
                                     ("Maps", 600, 200, "perceptible"), ("Downloads", 200, 500, "service"),
                                     ("Messages", 300, 910, "cached"), ("Email", 250, 920, "cached"),
                                     ("Photos", 350, 930, "cached"), ("Instagram", 600, 940, "cached"),
                                     ("Chrome", 900, 950, "cached")]:
            self.procs[name] = {"mb": mb, "adj": adj, "state": state, "zram": False}
        self.zram_mb = 0
        self.log = []

    def used(self):
        return self.system + sum(p["mb"] for p in self.procs.values() if p["state"] != "killed") + self.zram_mb

    def free(self):
        return self.TOTAL - self.used()

    def alive(self, name):
        p = self.procs.get(name)
        return p is not None and p["state"] != "killed"

    def open_app(self, name, mb, now=0):
        """User opens an app: it becomes foreground; the old foreground app becomes cached (or perceptible)."""
        for n, p in self.procs.items():
            if p["state"] == "foreground" and n != name:
                if n in ("Music", "Maps", "Camera"):  # foreground service keeps them perceptible
                    p["state"], p["adj"] = "perceptible", 200
                else:  # newest cached app gets 900; older cached apps age towards 999
                    for q in self.procs.values():
                        if q["state"] == "cached":
                            q["adj"] = min(999, q["adj"] + 10)
                    p["state"], p["adj"] = "cached", 900
                self.log.append((now, "%s moved to background (oom_adj %d)" % (n, p["adj"])))
        p = self.procs.get(name)
        if p is None or p["state"] == "killed":
            self.procs[name] = {"mb": mb, "adj": 0, "state": "foreground", "zram": False}
            self.log.append((now, "%s cold start, %d MB" % (name, mb)))
        else:
            was = p["state"]
            p.update(adj=0, state="foreground")
            self.log.append((now, "%s back to foreground (%s)" % (name, "warm start from cache" if was == "cached" else "was " + was)))
        self.reclaim(now)

    def grow(self, name, mb, now=0):
        self.procs[name]["mb"] += mb
        self.log.append((now, "%s allocates %d MB" % (name, mb)))
        self.reclaim(now)

    def reclaim(self, now=0):
        # step 1: kswapd compresses cached apps into zRAM (about 3:1)
        if self.free() < self.LOW:
            for n, p in sorted(self.procs.items(), key=lambda kv: -kv[1]["adj"]):
                if self.free() >= self.LOW:
                    break
                if p["state"] == "cached" and not p["zram"] and self.zram_mb + p["mb"] * 2 // 9 <= self.ZRAM_MAX:
                    saved = p["mb"] * 2 // 3
                    p["mb"] -= saved; p["zram"] = True; self.zram_mb += saved // 3
                    self.log.append((now, "kswapd: %s compressed into zRAM, %d MB saved" % (n, saved - saved // 3)))
        # step 2: lmkd kills highest oom_adj first, never the foreground app
        while self.free() < self.CRITICAL:
            victims = [(p["adj"], p["mb"], n) for n, p in self.procs.items() if p["state"] not in ("killed", "foreground")]
            if not victims:
                break
            adj, mb, n = max(victims)
            p = self.procs[n]
            freed = p["mb"] + (p["mb"] // 2 if p["zram"] else 0)
            if p["zram"]:
                self.zram_mb = max(0, self.zram_mb - p["mb"] // 2)
            p["state"] = "killed"
            self.log.append((now, "lmkd: killed %s (oom_adj %d), %d MB freed" % (n, adj, freed)))


class Engine:
    def __init__(self, policy="PROPOSED", heavy=False, throttled=False, scripted_events=True, ticks_hint=3000):
        assert policy in POLICIES
        self.policy, self.heavy, self.throttled = policy, heavy, throttled
        self.threads = {t.name: t for t in scenario(heavy)}
        self.now = 0
        self.ready = []
        self.bulk_live = {}
        self.events = event_script(ticks_hint) if scripted_events else {}
        self.pending = []  # interrupts raised by the user (GUI)
        self.mem = Memory()
        self.irq_log = []  # (tick, name, type, source, layers)
        self.history = []  # per tick: list of thread names (or None) per core
        self.stats = {"frame_jobs": 0, "frame_miss": 0, "audio_jobs": 0, "audio_miss": 0,
                      "touch_lat": [], "call_lat": [], "bg_max_wait": 0, "bulk_done": 0.0,
                      "energy": 0.0, "busy": [0] * len(CORES), "switches": 0, "migrations": 0}
        self.prev_core_of = {}
        self.thread_last_run = {}  # RR fairness is per thread, not per job
        self.last_on_core = [None] * len(CORES)

    # ---------- interrupts ----------
    def interrupt(self, name):
        """Raise an interrupt from outside (GUI button). Handled at the start of the next tick."""
        self.pending.append(name)

    def _handle(self, name, work=None):
        typ, src, wakes = INTERRUPTS[name]
        self.irq_log.append((self.now, name, typ, src, LAYERS if wakes else LAYERS[:2]))
        if wakes and wakes in self.threads and self._proc_alive(self.threads[wakes].proc):
            self.ready.append(Job(self.threads[wakes], self.now, work))
        if name == "call":
            self.mem.open_app("Phone", 200, self.now)

    def _proc_alive(self, proc):
        return proc in ("System", "Phone") or self.mem.alive(proc) or proc not in self.mem.procs

    # ---------- one tick ----------
    def step(self):
        now = self.now
        for name in self.events.get(now, []) + self.pending:
            self._handle(name)
        self.pending = []
        for t in self.threads.values():
            if not self._proc_alive(t.proc):
                continue
            if t.kind == "periodic" and now >= t.offset and (now - t.offset) % t.period == 0:
                if t.name == "capture":
                    self.irq_log.append((now, "frame", "hardware", "camera ISP", LAYERS))
                if t.name == "gps":
                    self.irq_log.append((now, "gps", "hardware", "GPS chip", LAYERS))
                self.ready.append(Job(t, now))
            elif t.kind == "bulk" and not self.bulk_live.get(t.name):
                self.bulk_live[t.name] = True
                self.ready.append(Job(t, now))
        self.ready = [j for j in self.ready if self._proc_alive(j.t.proc)]

        placement = self._schedule()
        row = [None] * len(CORES)
        running = set()
        for ci, job in placement.items():
            name, ctype, speed, power = CORES[ci]
            if self.throttled:
                speed, power = THROTTLED_SPEED[ctype], THROTTLED_POWER[ctype]
            if job.start is None:
                job.start = now
            if self.last_on_core[ci] is not job:
                self.stats["switches"] += 1
            prev = self.prev_core_of.get(id(job))
            if prev is not None and prev != ci:
                self.stats["migrations"] += 1
            self.prev_core_of[id(job)] = ci
            self.last_on_core[ci] = job
            done = min(speed, job.left)
            job.left -= done
            job.waited, job.last_run = 0, now
            self.thread_last_run[job.t.name] = now
            self.stats["energy"] += power * (done / speed)
            self.stats["busy"][ci] += 1
            if job.t.kind == "bulk":
                self.stats["bulk_done"] += done
            row[ci] = job.t.name
            running.add(id(job))
        for j in self.ready:
            if id(j) not in running:
                j.waited += 1
                if j.t.cls == BG and j.waited * TICK_MS > self.stats["bg_max_wait"]:
                    self.stats["bg_max_wait"] = j.waited * TICK_MS
        self.now += 1
        finished = [j for j in self.ready if j.left <= 1e-9]
        for j in finished:
            self._finish(j)
        self.ready = [j for j in self.ready if j.left > 1e-9]
        self.history.append(row)
        return row

    def _finish(self, j):
        s = self.stats
        late = j.deadline is not None and self.now > j.deadline
        if j.t.cls == RT:
            s["audio_jobs"] += 1; s["audio_miss"] += late
        elif j.t.frame:
            s["frame_jobs"] += 1; s["frame_miss"] += late
        if j.t.name == "touch":
            s["touch_lat"].append((self.now - j.release) * TICK_MS)
        if j.t.name == "call-ui":
            s["call_lat"].append((self.now - j.release) * TICK_MS)
        if j.t.kind == "bulk":
            self.bulk_live[j.t.name] = False
        self.prev_core_of.pop(id(j), None)

    # ---------- the three policies ----------
    def _schedule(self):
        n = len(CORES)
        if self.policy == "RR":
            # fair time sharing: least recently run first; cores taken in index order (no core awareness)
            order = sorted(self.ready, key=lambda j: (self.thread_last_run.get(j.t.name, -1), j.release, j.t.name))
            return {i: j for i, j in enumerate(order[:n])}
        if self.policy == "PRIORITY":
            order = sorted(self.ready, key=lambda j: (j.t.cls, j.release, j.t.name))
            fastest = sorted(range(n), key=lambda i: -CORES[i][2])
            return {fastest[k]: j for k, j in enumerate(order[:n])}
        # PROPOSED: aging + energy-aware placement + cpusets
        def eff(j):
            if j.t.cls == RT:
                return 0
            return max(1, j.t.cls - j.waited // AGE_TICKS)
        order = sorted(self.ready, key=lambda j: (eff(j), j.deadline if j.deadline is not None else 10 ** 9, j.release, j.t.name))
        free = set(range(n))
        little = [0, 1, 2, 3]; big = [4, 5, 6]; prime = [7]
        prefs = {RT: little + big + prime,            # small strict jobs: cheap cores are fast enough
                 TOP: prime + big + little,           # user-visible: fastest first
                 FG: big + little + prime,
                 SVC: little + big,                   # services: little first, big only if free
                 BG: little}                          # cpuset: background stays on little cores
        out = {}
        for j in order:
            pref = prefs[j.t.cls]
            prev = self.prev_core_of.get(id(j))
            if prev is not None and prev in free and prev in pref:
                core = prev  # cache affinity: stay on the same core if allowed
            else:
                core = next((c for c in pref if c in free), None)
            if core is None:
                continue
            out[core] = j
            free.discard(core)
            if not free:
                break
        return out

    def run(self, ticks):
        for _ in range(ticks):
            self.step()
        return self.summary()

    def summary(self):
        s = self.stats
        avg = lambda xs: sum(xs) / len(xs) if xs else 0.0
        return OrderedDict([
            ("touch latency avg (ms)", round(avg(s["touch_lat"]), 1)),
            ("touch latency max (ms)", max(s["touch_lat"]) if s["touch_lat"] else 0),
            ("call answer UI (ms)", round(avg(s["call_lat"]), 1)),
            ("UI/video frames late (%)", round(100.0 * s["frame_miss"] / max(1, s["frame_jobs"]), 1)),
            ("audio glitches (%)", round(100.0 * s["audio_miss"] / max(1, s["audio_jobs"]), 1)),
            ("worst background wait (ms)", s["bg_max_wait"]),
            ("background work done (units)", round(s["bulk_done"])),
            ("energy (units)", round(s["energy"])),
            ("context switches", s["switches"]),
        ])
