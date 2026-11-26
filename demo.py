"""PhoneOS Demo: the easy-to-present working model for Case Study 5.

    python3 demo.py          (Windows: py demo.py)

Opens your browser at a 5-step guided demo. All OS logic runs here in Python
(engine.py, sched.py, pipeline.py); the page only draws what Python sends back.
Standard library only, Python 3.9+, no Tkinter needed.
"""
import json
import sys
import os
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import engine as E
import sched
from pipeline import Recorder, single_threaded, SLOTS

HERE = os.path.dirname(os.path.abspath(__file__))

# ---- Step 1: OS structure. What each layer does when an interrupt arrives. ----
IRQ_PATH = {
    "call": ["Modem raises a hardware interrupt", "Kernel interrupt handler runs, wakes the radio driver",
             "Radio HAL turns the signal into an 'incoming call' event", "Runtime delivers it over Binder IPC",
             "Telephony + ActivityManager bring the Phone app to the front", "Phone app shows the call screen"],
    "touch": ["Touch controller raises an interrupt", "Kernel input driver reads the X,Y position",
              "Input HAL packs it as a touch event", "InputDispatcher picks the app under the finger",
              "WindowManager sends it to the focused window", "Camera app's UI thread handles the tap"],
    "sms": ["Modem raises an interrupt", "Kernel handler queues the data (bottom half)",
            "Radio HAL decodes the SMS", "Runtime passes it over Binder IPC",
            "SMS service posts a notification", "Messages app shows the new message"],
}

# ---- Step 4: one live 8-core engine, shared by the page ----
# shortcut: one shared state for every viewer (fine for one presenter); give each browser its own state if many people use the hosted site at once
state = {"eng": E.Engine("PROPOSED", scripted_events=False), "mem": E.Memory(), "rec": None}
lock = threading.Lock()


def new_engine(policy, heavy, hot):
    state["eng"] = E.Engine(policy, heavy=heavy, throttled=hot, scripted_events=False)


def cores_step(n):
    eng = state["eng"]
    rows = [eng.step() for _ in range(n)]
    lanes = [[(name, eng.threads[name].proc) if name else None for name in row] for row in rows]
    s = eng.summary()
    return {"rows": lanes, "now": eng.now, "policy": eng.policy, "heavy": eng.heavy, "hot": eng.throttled,
            "frames_late": s["UI/video frames late (%)"], "audio": s["audio glitches (%)"],
            "bg_wait": s["worst background wait (ms)"], "touch": s["touch latency max (ms)"],
            "call": s["call answer UI (ms)"]}


def mem_view():
    m = state["mem"]
    procs = [{"name": n, "mb": p["mb"], "adj": p["adj"], "state": p["state"], "zram": p["zram"]}
             for n, p in m.procs.items()]
    return {"total": m.TOTAL, "system": m.system, "zram": m.zram_mb, "free": m.free(),
            "procs": procs, "log": [msg for _, msg in m.log]}


MEM_ACTIONS = {  # button -> what happens (same sequence as benchmark.memory_demo)
    "4k": lambda m, t: m.grow("Camera", 500, t),
    "hdr": lambda m, t: m.grow("Camera", 900, t),
    "call": lambda m, t: m.open_app("Phone", 200, t),
    "back": lambda m, t: m.open_app("Camera", 0, t),
    "slowmo": lambda m, t: m.grow("Camera", 600, t),
}

# ---- Step 2: threads. Real Python threads record for 3 s in the background. ----
def record(mode, encode_ms):
    rec = {"mode": mode, "running": True, "result": None, "live": None, "t0": time.time()}
    state["rec"] = rec

    def work():
        if mode == "single":
            rec["result"] = single_threaded(3, encode_ms)
        else:
            r = Recorder(encode_ms).start()
            rec["obj"] = r
            time.sleep(3)
            r.stop()
            s = r.snapshot()
            s["frames_due"], s["fps"] = 90, s["encoded"] / 3
            rec["result"] = s
        rec["running"] = False
    threading.Thread(target=work, daemon=True).start()


def rec_view():
    rec = state["rec"]
    if not rec:
        return {"running": False}
    out = {"mode": rec["mode"], "running": rec["running"], "result": rec["result"],
           "elapsed": round(time.time() - rec["t0"], 2), "slots": SLOTS}
    if rec.get("obj") and rec["running"]:
        out["live"] = rec["obj"].snapshot()
    return out


def sched_view():
    out = {}
    for name, (gantt, rows) in sched.algos.items():
        n = len(rows)
        out[name] = {"gantt": gantt, "rows": rows,
                     "avg": [round(sum(r[k] for r in rows) / n, 2) for k in (5, 6, 7)]}
    return {"tasks": sched.T, "algos": out}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # keep the terminal quiet

    def send(self, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        with lock:
            if p in ("/", "/index.html"):
                with open(os.path.join(HERE, "demo.html"), "rb") as f:
                    return self.send(f.read(), "text/html; charset=utf-8")
            if p == "/api/layers":
                return self.send({"layers": E.LAYERS, "paths": IRQ_PATH})
            if p == "/api/sched":
                return self.send(sched_view())
            if p == "/api/cores/reset":
                new_engine(q.get("policy", "PROPOSED"), q.get("heavy") == "1", q.get("hot") == "1")
                return self.send(cores_step(0))
            if p == "/api/cores/step":
                return self.send(cores_step(max(0, min(20, int(q.get("n", "2"))))))
            if p == "/api/cores/irq":
                state["eng"].interrupt(q.get("name", "call") if q.get("name") in E.INTERRUPTS else "call")
                return self.send({"ok": True})
            if p == "/api/mem/reset":
                state["mem"] = E.Memory()
                return self.send(mem_view())
            if p == "/api/mem/do":
                act = MEM_ACTIONS.get(q.get("a"))
                if act:
                    m = state["mem"]
                    act(m, len(m.log) + 1)
                return self.send(mem_view())
            if p == "/api/mem":
                return self.send(mem_view())
            if p == "/api/rec/start":
                if not (state["rec"] and state["rec"]["running"]):
                    record("single" if q.get("mode") == "single" else "multi", max(5, min(60, int(q.get("encode", "20")))))
                return self.send(rec_view())
            if p == "/api/rec":
                return self.send(rec_view())
        self.send_error(404)


def main():
    if os.environ.get("PORT"):  # hosted (Render sets PORT): listen on every interface, no browser
        srv = ThreadingHTTPServer(("0.0.0.0", int(os.environ["PORT"])), Handler)
        print("PhoneOS demo listening on port %s" % os.environ["PORT"], flush=True)
        return srv.serve_forever()
    for port in range(8800, 8820):  # if a port is busy, try the next one
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port between 8800 and 8819")
    url = "http://127.0.0.1:%d/" % port
    print("PhoneOS demo running at %s  (press Ctrl+C to stop)" % url)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
