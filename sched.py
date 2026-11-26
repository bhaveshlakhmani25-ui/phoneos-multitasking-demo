"""Single-core scheduling comparison (FCFS, SJF, Priority, RR, Priority + aging) for 9 phone tasks.
Run: python3 sched.py   -> Gantt order + process table + averages for each algorithm.
Time unit = 1 tick (assume 10 ms). Priority: 1 = highest."""

T = [  # pid, task, arrival, burst, priority
    ("P1", "Music playback (audio decode)", 0, 3, 3),
    ("P2", "File download", 0, 8, 7),
    ("P3", "Background email sync", 1, 5, 8),
    ("P4", "GPS location update", 2, 2, 5),
    ("P5", "Video recording (encode)", 3, 6, 4),
    ("P6", "Incoming SMS notification", 5, 2, 6),
    ("P7", "Touch input / UI render", 6, 1, 1),
    ("P8", "Incoming call (ring + UI)", 9, 3, 2),
    ("P9", "Photo cloud backup", 10, 4, 9),
]


def run(pick, preempt, quantum=None, aging=None):
    t, rem = 0, {p[0]: p[3] for p in T}
    info = {p[0]: p for p in T}
    first, done, gantt = {}, {}, []
    ready, cur, slice_left = [], None, 0
    waited = {p[0]: 0 for p in T}
    arrived = set()
    while len(done) < len(T):
        for p in T:
            if p[2] == t and p[0] not in arrived:
                arrived.add(p[0]); ready.append(p[0])
        if cur and quantum and slice_left == 0:
            ready.append(cur); cur = None
        if cur and preempt and not quantum:
            ready.append(cur); cur = None
        if cur is None and ready:
            cur = pick(ready, info, waited, aging); ready.remove(cur); slice_left = quantum or 0
        if cur is None:
            gantt.append("idle"); t += 1; continue
        first.setdefault(cur, t)
        gantt.append(cur)
        for r in ready:
            waited[r] += 1
        waited[cur] = 0
        rem[cur] -= 1; t += 1
        if quantum: slice_left -= 1
        if rem[cur] == 0:
            done[cur] = t; cur = None
    rows = []
    for pid, name, a, b, pr in T:
        tat = done[pid] - a
        rows.append((pid, a, b, pr, done[pid], tat, tat - b, first[pid] - a))
    return compress(gantt), rows


def compress(g):
    out = []
    for i, x in enumerate(g):
        if out and out[-1][0] == x: out[-1][2] = i + 1
        else: out.append([x, i, i + 1])
    return out


fcfs = lambda r, i, w, a: min(r, key=lambda p: (i[p][2], i[p][0]))
fifo = lambda r, i, w, a: r[0]
sjf = lambda r, i, w, a: min(r, key=lambda p: (i[p][3], i[p][2], i[p][0]))
prio = lambda r, i, w, a: min(r, key=lambda p: (i[p][4], i[p][2], i[p][0]))
# aging: effective priority improves by 1 for every `a` ticks spent waiting
aged = lambda r, i, w, a: min(r, key=lambda p: (max(1, i[p][4] - w[p] // a), i[p][2], i[p][0]))

algos = {
    "FCFS": run(fcfs, False),
    "SJF (non-preemptive)": run(sjf, False),
    "Priority (preemptive)": run(prio, True),
    "Round Robin (q=2)": run(fifo, False, quantum=2),
    "Priority + aging (preemptive, +1 per 4 ticks waited)": run(aged, True, aging=4),
}

# self-check: every algorithm completes all bursts and total busy time = sum of bursts
for name, (g, rows) in algos.items():
    assert sum(e - s for p, s, e in g if p != "idle") == sum(p[3] for p in T), name


if __name__ == "__main__":
    for name, (g, rows) in algos.items():
        print("\n==", name)
        print("Gantt:", " | ".join(f"{p} {s}-{e}" for p, s, e in g))
        print("PID Arr Bur Pri  CT TAT  WT  RT")
        for r in rows: print("%-3s %3d %3d %3d %3d %3d %3d %3d" % r)
        n = len(rows)
        print("AVG TAT %.2f  WT %.2f  RT %.2f" % tuple(sum(r[k] for r in rows) / n for k in (5, 6, 7)))
        print("P7 touch RT=%d  P9 backup WT=%d" % (rows[6][7], rows[8][6]))
