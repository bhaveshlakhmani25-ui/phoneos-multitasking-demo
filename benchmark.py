"""Runs the same phone workload under 3 scheduling policies x 3 conditions and prints the comparison.
Usage: python3 benchmark.py [ticks]      (default 3000 ticks = 30 s of phone time)"""
import sys
from engine import Engine, POLICIES, POLICY_LABEL

CONDITIONS = [("Normal load", dict()), ("Heavy load (+4 background apps)", dict(heavy=True)),
              ("Thermal throttling (big cores slowed)", dict(throttled=True)),
              ("Heavy + throttled", dict(heavy=True, throttled=True))]


def main(ticks=3000):
    results = {}
    for cname, kw in CONDITIONS:
        print("\n=== %s, %d ticks (%.0f s) ===" % (cname, ticks, ticks / 100))
        rows = {p: Engine(p, ticks_hint=ticks, **kw).run(ticks) for p in POLICIES}
        results[cname] = rows
        keys = list(rows["RR"].keys())
        print("%-32s" % "metric" + "".join("%14s" % p for p in POLICIES))
        for k in keys:
            print("%-32s" % k + "".join("%14s" % rows[p][k] for p in POLICIES))
    print("\nPolicies: " + "; ".join("%s = %s" % (p, POLICY_LABEL[p]) for p in POLICIES))
    return results




def memory_demo():
    """Memory pressure while recording: shows zRAM first, then lmkd kills in oom_adj order."""
    from engine import Memory
    m = Memory()
    print("\n=== Memory pressure demo (8 GB phone) ===")
    print("start: free %d MB" % m.free())
    m.grow("Camera", 500, 1)   # switch to 4K: bigger frame buffers
    m.grow("Camera", 900, 2)   # turn on HDR: more buffers
    m.open_app("Phone", 200, 3)  # incoming call takes the foreground
    m.open_app("Camera", 0, 4)   # user returns to the camera
    m.grow("Camera", 600, 5)   # slow-motion mode: even more buffers
    for t, msg in m.log:
        print("  t=%d  %s" % (t, msg))
    print("end: free %d MB, zRAM %d MB" % (m.free(), m.zram_mb))
    print("killed:", [n for n, p in m.procs.items() if p["state"] == "killed"])
    return m


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3000)
    memory_demo()
