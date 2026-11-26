"""Draws every figure used in the report and the slides, from the prototype's own data.
Standard library only: writes SVG files into ../figures/. On macOS it also converts them to PNG
with the built-in QuickLook renderer (qlmanage) and crops them with sips.

Run:  python3 figures.py
"""
import os
import subprocess
import sys

import engine as E
import sched

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "figures")
INK, MUTED, LINE, ACCENT = "#1b2430", "#5b6776", "#8592a3", "#1f6feb"
PCOL = {"P1": "#8e6bd8", "P2": "#e0a92b", "P3": "#e07b4f", "P4": "#2bb58c", "P5": "#3b82f6",
        "P6": "#58b6e8", "P7": "#e5484d", "P8": "#c2185b", "P9": "#9aa5b1"}
FONT = "Helvetica, Arial, sans-serif"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(w, h, body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s">'
            '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M0 0L10 5L0 10z" fill="%s"/></marker></defs><rect width="%d" height="%d" fill="white"/>%s</svg>'
            % (w, h, w, h, FONT, LINE, w, h, "".join(body)))


def text(x, y, s, size=15, fill=INK, anchor="start", weight="normal"):
    return '<text x="%s" y="%s" font-size="%s" fill="%s" text-anchor="%s" font-weight="%s">%s</text>' % (
        x, y, size, fill, anchor, weight, esc(s))


def box(x, y, w, h, lines, fill="#f3f6fa", stroke=LINE, size=14, bold_first=True, color=INK, rx=8):
    out = ['<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s" stroke-width="1.4"/>' % (x, y, w, h, rx, fill, stroke)]
    n = len(lines)
    y0 = y + h / 2.0 - (n - 1) * (size + 4) / 2.0 + size / 3.0
    for i, ln in enumerate(lines):
        out.append(text(x + w / 2.0, y0 + i * (size + 4), ln, size if i == 0 else size - 2, color,
                        "middle", "bold" if (i == 0 and bold_first) else "normal"))
    return "".join(out)


def arrow(x1, y1, x2, y2, label=None, dx=6, dy=-6, color=LINE, size=12):
    out = '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.6" marker-end="url(#a)"/>' % (x1, y1, x2, y2, color)
    if label:
        out += text((x1 + x2) / 2.0 + dx, (y1 + y2) / 2.0 + dy, label, size, MUTED)
    return out


def path(d, label=None, lx=0, ly=0):
    out = '<path d="%s" fill="none" stroke="%s" stroke-width="1.6" marker-end="url(#a)"/>' % (d, LINE)
    if label:
        out += text(lx, ly, label, 12, MUTED)
    return out


def title(s, sub=None):
    out = [text(30, 40, s, 22, INK, weight="bold")]
    if sub:
        out.append(text(30, 64, sub, 14, MUTED))
    return out


# ---------------------------------------------------------------- figures
def fig_os_layers():
    W = 1100
    layers = [("Applications", "Camera, Music, Maps, Messages, Phone, Chrome", "#e8f1ff"),
              ("Application framework", "Activity Manager, Window Manager, Location, Notifications", "#eaf7f1"),
              ("Android Runtime (ART) + native libraries", "media codecs, SQLite, OpenGL, libc", "#f4effc"),
              ("Hardware Abstraction Layer (HAL)", "camera, audio, GPS, sensors, radio", "#fff4e0"),
              ("Linux kernel (monolithic, modular)", "scheduler, memory manager, drivers, Binder IPC, power", "#fdecea"),
              ("Hardware", "8-core CPU, GPU, RAM, modem, GPS, camera, flash", "#eef1f4")]
    b = title("Smartphone OS structure: each layer uses only the one below",
              "An interrupt travels up from Hardware; a system call travels down from an App")
    y = 90
    for i, (name, ex, col) in enumerate(layers):
        b.append(box(150, y, 800, 62, [name, ex], fill=col))
        if i < len(layers) - 1:
            b.append(arrow(550, y + 62, 550, y + 80))
        y += 80
    b.append(path("M 990 %d L 990 110" % (y - 30)))
    b.append(text(1000, 300, "interrupt", 13, MUTED))
    b.append(text(1000, 318, "(up)", 13, MUTED))
    b.append(path("M 110 110 L 110 %d" % (y - 30)))
    b.append(text(20, 300, "system call", 13, MUTED))
    b.append(text(20, 318, "(down)", 13, MUTED))
    return "os_layers", svg(W, y + 20, b)


def fig_process_thread():
    W, H = 1200, 600
    b = title("Process-thread model: the Camera app while recording",
              "One process, one address space, seven threads; T3 and T4 share an 8-slot frame buffer")
    b.append('<rect x="250" y="90" width="700" height="480" rx="12" fill="#f7faff" stroke="%s" stroke-width="2" stroke-dasharray="6 4"/>' % ACCENT)
    b.append(text(270, 116, "Camera app process: shared code, heap, open files", 15, ACCENT, weight="bold"))
    T = {"T1": (280, 140, ["T1 Main / UI", "touch, record button"]),
         "T2": (500, 140, ["T2 Preview render", "every 16.7 ms"]),
         "T3": (280, 280, ["T3 Capture", "producer"]),
         "T4": (720, 280, ["T4 Encoder", "consumer"]),
         "T5": (280, 430, ["T5 Audio record", "real-time, 10 ms"]),
         "T6": (720, 430, ["T6 Muxer / writer", "joins audio + video"]),
         "T7": (720, 140, ["T7 Binder threads", "IPC with services"])}
    for k, (x, y, lines) in T.items():
        b.append(box(x, y, 200, 64, lines, fill="white"))
    for i in range(8):
        b.append('<rect x="%d" y="296" width="20" height="32" fill="%s" stroke="%s"/>' % (510 + i * 24, "#cfe0ff" if i < 5 else "white", LINE))
    b.append(text(606, 350, "frame buffer: semaphores empty/full + mutex", 12, MUTED, "middle"))
    b.append(arrow(480, 312, 506, 312))
    b.append(arrow(702, 312, 718, 312))
    b.append(arrow(820, 344, 820, 428))
    b.append(arrow(480, 462, 718, 462))
    b.append(arrow(460, 280, 560, 206, "preview frames", 10, 8))
    # outside
    b.append(box(30, 140, 170, 64, ["Touch screen", "hardware"], fill="#fff4e0"))
    b.append(box(30, 280, 170, 64, ["Camera HAL", "frame-ready IRQ"], fill="#fff4e0"))
    b.append(box(30, 430, 170, 64, ["Microphone", "audio HAL"], fill="#fff4e0"))
    b.append(box(1000, 140, 170, 64, ["system_server", "camera service"], fill="#eaf7f1"))
    b.append(box(1000, 430, 170, 64, ["Kernel", "file system, flash"], fill="#fdecea"))
    b.append(arrow(200, 172, 278, 172, "input event", -30, -8))
    b.append(arrow(200, 312, 278, 312))
    b.append(arrow(200, 462, 278, 462))
    b.append(arrow(920, 172, 998, 172, "Binder IPC", -32, -8))
    b.append(arrow(920, 462, 998, 462, "write()", -20, -8))
    return "process_thread", svg(W, H, b)


def fig_states():
    W, H = 1150, 470
    b = title("Process state diagram of a phone app", "The Cached state is special to phones: stopped, kept in RAM, killable at any time")
    S = {"New": (40, 200), "Ready": (260, 200), "Running": (520, 200), "Waiting": (520, 370),
         "Cached": (790, 90), "Terminated": (930, 300)}
    col = {"Running": "#e8f1ff", "Cached": "#fff4e0", "Terminated": "#fdecea"}
    for k, (x, y) in S.items():
        b.append(box(x, y, 160, 56, [k], fill=col.get(k, "#f3f6fa"), size=16))
    b.append(arrow(200, 228, 258, 228, "admitted", -26, -8))
    b.append(path("M 420 214 L 518 214", "dispatch", 440, 206))
    b.append(path("M 518 244 L 420 244", "preempted / slice over", 380, 266))
    b.append(path("M 600 256 L 600 368", "I/O, GPS, lock", 610, 320))
    b.append(path("M 518 398 L 340 398 L 340 258", "interrupt: event done", 360, 390))
    b.append(path("M 680 214 L 788 130", "Home pressed", 700, 150))
    b.append(path("M 790 104 L 340 104 L 340 198", "user returns (warm start)", 470, 96))
    b.append(path("M 950 146 L 1000 298", "lmkd kill", 990, 220))
    b.append(path("M 680 236 L 928 318", "exit / crash", 760, 300))
    return "state_diagram", svg(W, H, b)


def fig_gantts():
    names = list(sched.algos.keys())
    W, row = 1200, 92
    H = 110 + row * len(names) + 70
    b = title("Gantt charts: the same 9 phone tasks under 5 algorithms (1 tick = 10 ms)",
              "Generated by sched.py. Red = touch input (P7), dark pink = incoming call (P8)")
    x0, x1 = 230, 1170
    T = 34
    sc = (x1 - x0) / float(T)
    for r, name in enumerate(names):
        g, rows = sched.algos[name]
        y = 100 + r * row
        short = name.replace(" (preemptive, +1 per 4 ticks waited)", "").replace(" (non-preemptive)", "").replace(" (preemptive)", "")
        b.append(text(30, y + 26, short, 15, INK, weight="bold"))
        n = len(rows)
        avg = lambda k: sum(rr[k] for rr in rows) / float(n)
        b.append(text(30, y + 46, "avg WT %.2f  RT %.2f" % (avg(6), avg(7)), 12, MUTED))
        for p, s, e in g:
            b.append('<rect x="%.1f" y="%d" width="%.1f" height="40" fill="%s" stroke="white" stroke-width="1.5"/>' % (
                x0 + s * sc, y + 8, (e - s) * sc, PCOL.get(p, "#ddd")))
            if (e - s) * sc > 22:
                b.append(text(x0 + (s + e) / 2.0 * sc, y + 33, p, 13, "white", "middle", "bold"))
        for t in range(0, T + 1, 2):
            b.append(text(x0 + t * sc, y + 66, t, 11, MUTED, "middle"))
    y = 100 + row * len(names) + 10
    x = 30
    for p, name, a, burst, pr in sched.T:
        b.append('<rect x="%d" y="%d" width="14" height="14" fill="%s"/>' % (x, y, PCOL[p]))
        lab = "%s %s" % (p, name.split(" (")[0])
        b.append(text(x + 20, y + 12, lab, 12, INK))
        x += 22 + int(len(lab) * 6.4)
        if x > 1050:
            x, y = 30, y + 24
    return "gantt_charts", svg(W, H, b)


def fig_multicore():
    W, H = 1400, 520
    b = title("Multi-core task allocation (Energy Aware Scheduling + cpusets)",
              "Urgent visible work on fast cores; background apps fenced onto little cores")
    clusters = [("Prime core", "fastest, 5 power units", "#fdecea", [("C7", "Camera UI", "+ preview, call UI")]),
                ("Big cores", "fast, 3 power units", "#e8f1ff", [("C6", "capture", "+ encoder"), ("C5", "surfaceflinger", "Maps route"),
                                                                ("C4", "system_server", "Messages UI")]),
                ("Little cores", "efficient, 1 power unit", "#eaf7f1", [("C3", "audio rec + out", "real-time"), ("C2", "music decode", "GPS"),
                                                                       ("C1", "download", "muxer"), ("C0", "email, backup", "kswapd")])]
    b.append(box(570, 80, 260, 50, ["Scheduler", "EAS + cpusets + aging"], fill="#fff4e0"))
    x = 40
    for name, sub, col, cores in clusters:
        w = 30 + 150 * len(cores)
        b.append('<rect x="%d" y="190" width="%d" height="300" rx="12" fill="%s" stroke="%s"/>' % (x, w, col, LINE))
        b.append(text(x + 14, 214, name, 15, INK, weight="bold"))
        b.append(text(x + 14, 234, sub, 13, MUTED))
        for k, (c, l1, l2) in enumerate(cores):
            b.append(box(x + 15 + k * 150, 260, 135, 200, [c, l1, l2], fill="white", size=17))
        b.append(arrow(700, 130, x + w / 2.0, 188))
        x += w + 20
    return "multicore", svg(W, H, b)


def fig_interrupt():
    W, H = 1200, 330
    b = title("How a touch interrupt is handled", "Top half runs in microseconds; the real work is deferred so other interrupts are not blocked")
    steps = [("Touch panel", "raises IRQ line", "#fff4e0"), ("Interrupt controller", "GIC picks by priority", "#fff4e0"),
             ("Top half (kernel)", "read x,y; ack IRQ", "#fdecea"), ("Bottom half / thread", "build input event", "#fdecea"),
             ("Input dispatcher", "framework picks window", "#eaf7f1"), ("App UI thread", "handles tap, redraws", "#e8f1ff")]
    for i, (a, s, col) in enumerate(steps):
        x = 30 + i * 192
        b.append(box(x, 110, 170, 80, [a, s], fill=col, size=14))
        if i < len(steps) - 1:
            b.append(arrow(x + 170, 150, x + 190, 150))
    b.append(text(30, 240, "Software interrupts follow the reverse path: a system call (trap) from the app switches the CPU into the kernel;", 14, MUTED))
    b.append(text(30, 262, "a page fault is an exception the kernel answers by loading the page; lmkd ends an app with a SIGKILL signal.", 14, MUTED))
    b.append(text(30, 296, "Touch budget: whole path well under one 16.7 ms frame. Prototype, proposed policy: 10 ms worst case (20 ms when throttled).", 14, INK, weight="bold"))
    return "interrupt_path", svg(W, H, b)


def fig_policy():
    W, H = 1100, 560
    b = title("Proposed scheduling decision (every tick and every interrupt)")
    b.append(box(420, 70, 260, 50, ["Interrupt or timer tick"], fill="#fff4e0", size=15))
    qs = [("Real-time job ready?", "audio, every 10 ms", "Run now on a LITTLE core"),
          ("Top-app job ready?", "touch, call, camera", "Run on PRIME, else BIG"),
          ("Foreground job ready?", "music, Maps, GPS", "Run on BIG, else little"),
          ("Background job", "sync, backup, download", "LITTLE cores only")]
    for i, (q, ex, act) in enumerate(qs):
        y = 150 + i * 95
        b.append(box(380, y, 340, 60, [q, ex], fill="white"))
        b.append(box(800, y, 260, 60, [act], fill="#e8f1ff", size=14))
        b.append(arrow(720, y + 30, 798, y + 30, "yes" if i < 3 else "", -10, -8))
        if i < 3:
            b.append(arrow(550, y + 60, 550, y + 93, "no", 8, 4))
    b.append(arrow(550, 120, 550, 148))
    b.append(box(40, 435, 260, 60, ["Waited 100 ms?", "aging: raise one class"], fill="#fdecea"))
    b.append(path("M 380 465 L 302 465"))
    b.append(path("M 170 433 L 170 245 L 378 245", "promoted", 180, 330))
    return "proposed_policy", svg(W, H, b)


def fig_memory():
    W, H = 1150, 300
    b = title("Memory reclaim on a phone: compress first, kill second",
              "Prototype thresholds on an 8 GB phone: low = 700 MB free, critical = 350 MB free")
    steps = [("App asks for RAM", "e.g. Camera 4K +500 MB", "#e8f1ff"), ("Free < 700 MB?", "memory pressure (PSI)", "#fff4e0"),
             ("kswapd -> zRAM", "compress cached apps ~3:1", "#eaf7f1"), ("Free < 350 MB?", "still critical", "#fff4e0"),
             ("lmkd kill", "highest oom_adj first", "#fdecea")]
    for i, (a, s, col) in enumerate(steps):
        x = 30 + i * 222
        b.append(box(x, 110, 195, 80, [a, s], fill=col, size=15))
        if i < len(steps) - 1:
            b.append(arrow(x + 195, 150, x + 220, 150, "yes" if i in (1, 3) else "", -10, -14))
    b.append(text(30, 240, "Kill order: oldest cached app first (oom_adj up to 999), then services (500), then perceptible apps (200: music, Maps, recording).", 14, INK))
    b.append(text(30, 264, "The foreground app (0) and system processes (-900) are never killed. Prototype run: only Chrome (oom_adj 960) was killed.", 14, INK))
    return "memory_reclaim", svg(W, H, b)


def bars(b, x0, y0, w, h, groups, series, colors, vmax, unit, fmt="%g"):
    """Grouped bar chart: groups = [(label, [v per series])]."""
    b.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s"/>' % (x0, y0 + h, x0 + w, y0 + h, LINE))
    gw = w / float(len(groups))
    bw = gw * 0.8 / len(series)
    for gi, (gl, vals) in enumerate(groups):
        gx = x0 + gi * gw + gw * 0.1
        for si, v in enumerate(vals):
            bh = h * v / float(vmax)
            bx = gx + si * bw
            b.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (bx + 2, y0 + h - bh, bw - 4, max(bh, 0.5), colors[si]))
            b.append(text(bx + bw / 2.0, y0 + h - bh - 6, (fmt % v) + unit, 12, INK, "middle"))
        b.append(text(x0 + gi * gw + gw / 2.0, y0 + h + 22, gl, 13, INK, "middle"))


def fig_benchmark():
    W, H = 1200, 620
    conds = [("Normal", {}), ("Heavy load", {"heavy": True}), ("Throttled", {"throttled": True}),
             ("Heavy + throttled", {"heavy": True, "throttled": True})]
    res = [(c, {p: E.Engine(p, **kw).run(3000) for p in E.POLICIES}) for c, kw in conds]
    colors = ["#c9ced6", "#8592a3", ACCENT]
    b = title("Prototype results: same workload, 30 s of phone time, 3 policies x 4 conditions",
              "Grey = Round Robin, dark grey = Priority only, blue = Proposed (priority + aging + EAS + cpusets)")
    b.append(text(30, 110, "Video/UI frames late (%)  - lower is better", 16, INK, weight="bold"))
    bars(b, 40, 125, 1120, 160, [(c, [r[p]["UI/video frames late (%)"] for p in E.POLICIES]) for c, r in res],
         E.POLICIES, colors, 100, "%")
    b.append(text(30, 370, "Worst background wait (ms)  - lower is better (starvation)", 16, INK, weight="bold"))
    bars(b, 40, 385, 1120, 170, [(c, [r[p]["worst background wait (ms)"] for p in E.POLICIES]) for c, r in res],
         E.POLICIES, colors, 560, "")
    return "benchmark", svg(W, H, b)


def fig_single_core():
    W, H = 1200, 420
    names = list(sched.algos.keys())
    short = ["FCFS", "SJF", "Priority", "Round Robin", "Priority + aging"]
    b = title("Single-core comparison (ticks of 10 ms): average waiting and response time",
              "Light = average waiting time, blue = average response time, red = touch response time")
    groups = []
    for n, s in zip(names, short):
        rows = sched.algos[n][1]
        k = float(len(rows))
        groups.append((s, [round(sum(r[6] for r in rows) / k, 2), round(sum(r[7] for r in rows) / k, 2), rows[6][7]]))
    bars(b, 40, 100, 1120, 240, groups, ["WT", "RT", "touch"], ["#c9ced6", ACCENT, "#e5484d"], 22, "")
    return "single_core", svg(W, H, b)


FIGS = [fig_os_layers, fig_process_thread, fig_states, fig_gantts, fig_multicore, fig_interrupt,
        fig_policy, fig_memory, fig_benchmark, fig_single_core]


def to_png(svg_path, w, h, out_w=2400):
    """macOS only. QuickLook draws SVG into an 800x800 viewport and clips the rest, so we render a square
    copy (figure scaled to 800 wide, centred vertically) and centre-crop it back with sips."""
    with open(svg_path) as fh:
        s = fh.read()
    pad = (w - h) / 2.0
    head_end = s.index(">") + 1
    sq = ('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 %.1f %d %d" font-family="%s">'
          '<rect x="0" y="%.1f" width="%d" height="%d" fill="white"/>' % (-pad, w, w, FONT, -pad, w, w)) + s[head_end:]
    tmp = svg_path[:-4] + "_sq.svg"
    with open(tmp, "w") as fh:
        fh.write(sq)
    subprocess.run(["qlmanage", "-t", "-s", str(out_w), "-o", OUT, tmp], capture_output=True)
    os.remove(tmp)
    png = tmp + ".png"
    if not os.path.exists(png):
        return None
    final = svg_path[:-4] + ".png"
    subprocess.run(["sips", "-c", str(int(round(out_w * h / float(w)))), str(out_w), png, "--out", final], capture_output=True)
    os.remove(png)
    return final


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in FIGS:
        name, s = f()
        p = os.path.join(OUT, name + ".svg")
        with open(p, "w") as fh:
            fh.write(s)
        w = int(s.split('width="')[1].split('"')[0]); h = int(s.split('height="')[1].split('"')[0])
        png = to_png(p, w, h) if sys.platform == "darwin" else None
        print("wrote", p, "+ png" if png else "")


if __name__ == "__main__":
    main()
