"""Self-checks for the prototype.  Run:  python3 -m unittest -v test_prototype"""
import unittest

import engine as E
import sched
from pipeline import BoundedBuffer


class Scheduling(unittest.TestCase):
    def test_every_algorithm_runs_every_burst(self):
        total = sum(p[3] for p in sched.T)
        for name, (gantt, rows) in sched.algos.items():
            self.assertEqual(sum(e - s for p, s, e in gantt if p != "idle"), total, name)

    def test_report_numbers(self):
        avg = lambda rows, k: round(sum(r[k] for r in rows) / len(rows), 2)
        self.assertEqual(avg(sched.algos["FCFS"][1], 6), 13.22)
        self.assertEqual(avg(sched.algos["Priority (preemptive)"][1], 7), 9.11)

    def test_proposed_beats_rr_on_frames_under_heavy_load(self):
        rr = E.Engine("RR", heavy=True).run(1500)
        pr = E.Engine("PROPOSED", heavy=True).run(1500)
        self.assertLess(pr["UI/video frames late (%)"], rr["UI/video frames late (%)"])
        self.assertLessEqual(pr["touch latency max (ms)"], rr["touch latency max (ms)"])

    def test_aging_bounds_starvation(self):
        pri = E.Engine("PRIORITY", heavy=True, throttled=True).run(3000)
        pro = E.Engine("PROPOSED", heavy=True, throttled=True).run(3000)
        self.assertLess(pro["worst background wait (ms)"], pri["worst background wait (ms)"])

    def test_background_only_on_little_cores(self):
        e = E.Engine("PROPOSED", heavy=True)
        e.run(500)
        for row in e.history:
            for ci, name in enumerate(row):
                if name and e.threads[name].cls == E.BG:
                    self.assertEqual(E.CORES[ci][1], "little")


class MemoryManagement(unittest.TestCase):
    def test_lmkd_kills_highest_oom_adj_and_never_foreground(self):
        m = E.Memory()
        m.grow("Camera", 500); m.grow("Camera", 900); m.grow("Camera", 600)
        killed = [n for n, p in m.procs.items() if p["state"] == "killed"]
        self.assertEqual(killed[0], "Chrome")  # oldest cached app, oom_adj 950
        self.assertEqual(m.procs["Camera"]["state"], "foreground")

    def test_killed_app_threads_stop(self):
        e = E.Engine("PROPOSED", heavy=True)
        e.mem.procs["Chrome"]["state"] = "killed"
        e.run(200)
        self.assertFalse(any("chrome" in (n or "") for row in e.history for n in row))


class Threads(unittest.TestCase):
    def test_bounded_buffer_drops_when_full(self):
        b = BoundedBuffer(2)
        self.assertTrue(b.put(1)); self.assertTrue(b.put(2)); self.assertFalse(b.put(3))
        self.assertEqual(b.get(), 1)
        self.assertTrue(b.put(3))


class Demo(unittest.TestCase):
    def test_demo_server_endpoints(self):
        import json, threading, urllib.request
        from http.server import ThreadingHTTPServer
        import demo
        srv = ThreadingHTTPServer(("127.0.0.1", 0), demo.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        get = lambda p: urllib.request.urlopen(base + p).read()
        try:
            self.assertIn(b"PhoneOS", get("/"))
            self.assertEqual(len(json.loads(get("/api/layers"))["layers"]), 6)
            self.assertEqual(len(json.loads(get("/api/sched"))["algos"]), 5)
            get("/api/cores/reset?policy=RR&heavy=1&hot=1")
            self.assertEqual(len(json.loads(get("/api/cores/step?n=5"))["rows"]), 5)
            get("/api/mem/reset")
            for a in ("4k", "hdr", "call", "back", "slowmo"):
                m = json.loads(get("/api/mem/do?a=" + a))
            self.assertTrue(any(p["state"] == "killed" for p in m["procs"]))
            self.assertTrue(any(p["name"] == "Camera" and p["state"] == "foreground" for p in m["procs"]))
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
