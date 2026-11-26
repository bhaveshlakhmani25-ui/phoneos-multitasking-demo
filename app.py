"""PhoneOS Multitasking Simulator: the GUI working model for Case Study 5.

    python3 app.py

Panels:
  OS structure     - the 6 layers; each interrupt lights its path from hardware up to the app
  Interrupts       - buttons raise hardware interrupts (touch, call, SMS, GPS, DMA); log below
  CPU cores        - 8 lanes (4 little, 3 big, 1 prime), a live Gantt chart of which thread runs where
  Scheduler        - switch policy (RR / Priority / Proposed), heavy load, thermal throttling; live metrics
  Memory           - RAM per process, zRAM, and lmkd kills in oom_adj order
  Camera pipeline  - REAL threads: capture -> 8-slot semaphore buffer -> encoder -> muxer
Standard library only (tkinter). Works on Python 3.9+.
"""
import tkinter as tk
from tkinter import ttk

import engine as E
from pipeline import Recorder, SLOTS

BG, PANEL, INK, MUTED, GRID = "#0f1720", "#18222e", "#e8eef5", "#8a9bb0", "#2a3645"
CORE_TINT = {"little": "#2f6f4f", "big": "#2f5f8f", "prime": "#8f4f2f"}
PROC_COLOR = {"Camera": "#4ea1ff", "Music": "#b48cff", "Maps": "#38c9a0", "System": "#9aa7b4",
              "Downloads": "#f2c14e", "Email": "#e6875a", "Photos": "#e66a8a", "Phone": "#ff4d4d",
              "Messages": "#7fd1ff", "Chrome": "#c9a26b", "Play Store": "#9ccc65", "Game": "#d17bd9"}
LANE_TICKS = 70   # ticks of history shown in the Gantt
FONT = ("Helvetica", 11)
BOLD = ("Helvetica", 11, "bold")
TITLE = ("Helvetica", 13, "bold")


class App:
    def __init__(self, root):
        self.root = root
        root.title("PhoneOS Multitasking Simulator: Case Study 5")
        root.configure(bg=BG)
        root.geometry("1360x860")
        self.running = True
        self.delay = tk.IntVar(value=120)
        self.policy = tk.StringVar(value="PROPOSED")
        self.heavy = tk.BooleanVar(value=False)
        self.throttled = tk.BooleanVar(value=False)
        self.layer_glow = [0] * len(E.LAYERS)
        self.irq_seen = 0
        self.mem_seen = 0
        self.rec = None
        self.encode_ms = tk.IntVar(value=20)
        self._build()
        self.reset()
        self.loop()

    # ---------------- layout ----------------
    def panel(self, parent, title, **grid):
        f = tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=GRID)
        f.grid(sticky="nsew", padx=5, pady=5, **grid)
        tk.Label(f, text=title, bg=PANEL, fg=INK, font=TITLE, anchor="w").pack(fill="x", padx=8, pady=(6, 2))
        return f

    def _build(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=8, pady=(8, 0))
        tk.Label(top, text="Scheduling policy:", bg=BG, fg=INK, font=BOLD).pack(side="left")
        om = tk.OptionMenu(top, self.policy, *E.POLICIES, command=lambda _v: self.reset())
        om.configure(width=10)
        om.pack(side="left", padx=4)
        self.policy_label = tk.Label(top, text="", bg=BG, fg=MUTED, font=FONT)
        self.policy_label.pack(side="left", padx=6)
        tk.Checkbutton(top, text="Heavy load (+4 background apps)", variable=self.heavy, command=self.reset,
                       bg=BG, fg=INK, selectcolor=PANEL, activebackground=BG, font=FONT).pack(side="left", padx=8)
        tk.Checkbutton(top, text="Thermal throttling", variable=self.throttled, command=self.reset,
                       bg=BG, fg=INK, selectcolor=PANEL, activebackground=BG, font=FONT).pack(side="left", padx=8)
        tk.Button(top, text="Pause / Resume", command=self.toggle, font=FONT).pack(side="right", padx=4)
        tk.Button(top, text="Reset", command=self.reset, font=FONT).pack(side="right", padx=4)
        tk.Button(top, text="Compare all policies", command=self.compare, font=FONT).pack(side="right", padx=4)
        tk.Label(top, text="Tick (ms real time)", bg=BG, fg=MUTED, font=FONT).pack(side="right")
        tk.Scale(top, from_=20, to=400, orient="horizontal", variable=self.delay, length=120, bg=BG, fg=INK,
                 highlightthickness=0, showvalue=False).pack(side="right")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=4, pady=4)
        body.columnconfigure(0, weight=0, minsize=270)
        body.columnconfigure(1, weight=1)
        body.columnconfigure(2, weight=0, minsize=330)
        body.rowconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)

        # OS structure + interrupts
        p = self.panel(body, "OS structure + interrupts", row=0, column=0, rowspan=2)
        self.layers = tk.Canvas(p, width=250, height=250, bg=PANEL, highlightthickness=0)
        self.layers.pack(padx=8)
        btns = tk.Frame(p, bg=PANEL)
        btns.pack(fill="x", padx=8, pady=4)
        for i, (label, irq) in enumerate([("Touch screen", "touch"), ("Incoming call", "call"), ("Incoming SMS", "sms"),
                                          ("GPS fix", "gps"), ("Download DMA done", "dma")]):
            tk.Button(btns, text=label, font=FONT, command=lambda q=irq: self.engine.interrupt(q)).grid(
                row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        btns.columnconfigure(0, weight=1); btns.columnconfigure(1, weight=1)
        tk.Label(p, text="Interrupt log", bg=PANEL, fg=MUTED, font=FONT, anchor="w").pack(fill="x", padx=8)
        self.irq_list = tk.Listbox(p, bg=BG, fg=INK, font=("Menlo", 10), height=14, borderwidth=0, highlightthickness=0)
        self.irq_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # cores
        p = self.panel(body, "CPU cores: live Gantt chart (newest on the right)", row=0, column=1)
        self.cores = tk.Canvas(p, height=330, bg=PANEL, highlightthickness=0)
        self.cores.pack(fill="both", expand=True, padx=8)
        self.legend = tk.Canvas(p, height=46, bg=PANEL, highlightthickness=0)
        self.legend.pack(fill="x", padx=8, pady=(0, 6))

        # camera pipeline (real threads)
        p = self.panel(body, "Camera app: real threads + semaphore buffer", row=1, column=1)
        row = tk.Frame(p, bg=PANEL)
        row.pack(fill="x", padx=8)
        self.rec_btn = tk.Button(row, text="Start recording", font=FONT, command=self.toggle_rec)
        self.rec_btn.pack(side="left")
        tk.Label(row, text="  Encoder time per frame (ms):", bg=PANEL, fg=MUTED, font=FONT).pack(side="left")
        tk.Scale(row, from_=5, to=80, orient="horizontal", variable=self.encode_ms, length=160, bg=PANEL, fg=INK,
                 highlightthickness=0, command=self._set_encode).pack(side="left")
        tk.Label(row, text="(frame budget at 30 fps = 33 ms)", bg=PANEL, fg=MUTED, font=FONT).pack(side="left")
        self.pipe = tk.Canvas(p, height=150, bg=PANEL, highlightthickness=0)
        self.pipe.pack(fill="both", expand=True, padx=8, pady=4)

        # metrics
        p = self.panel(body, "Scheduler metrics (this run)", row=0, column=2)
        self.metrics = tk.Label(p, text="", bg=PANEL, fg=INK, font=("Menlo", 11), justify="left", anchor="nw")
        self.metrics.pack(fill="both", expand=True, padx=8, pady=4)

        # memory
        p = self.panel(body, "Memory: 8 GB RAM, zRAM, low-memory killer", row=1, column=2)
        self.mem = tk.Canvas(p, height=170, width=310, bg=PANEL, highlightthickness=0)
        self.mem.pack(padx=8)
        mb = tk.Frame(p, bg=PANEL)
        mb.pack(fill="x", padx=8)
        for i, (label, fn) in enumerate([("Camera 4K (+500 MB)", lambda: self.engine.mem.grow("Camera", 500, self.engine.now)),
                                         ("Camera HDR (+900 MB)", lambda: self.engine.mem.grow("Camera", 900, self.engine.now)),
                                         ("Open a game (1.5 GB)", lambda: self.engine.mem.open_app("Game", 1500, self.engine.now)),
                                         ("Back to Camera", lambda: self.engine.mem.open_app("Camera", 0, self.engine.now))]):
            tk.Button(mb, text=label, font=("Helvetica", 10), command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        mb.columnconfigure(0, weight=1); mb.columnconfigure(1, weight=1)
        self.mem_list = tk.Listbox(p, bg=BG, fg=INK, font=("Menlo", 10), height=7, borderwidth=0, highlightthickness=0)
        self.mem_list.pack(fill="both", expand=True, padx=8, pady=(4, 8))

    # ---------------- actions ----------------
    def reset(self):
        self.engine = E.Engine(self.policy.get(), heavy=self.heavy.get(), throttled=self.throttled.get(),
                               scripted_events=False)
        self.policy_label.config(text=E.POLICY_LABEL[self.policy.get()])
        self.irq_seen = self.mem_seen = 0
        self.irq_list.delete(0, "end")
        self.mem_list.delete(0, "end")
        self.draw_legend()

    def toggle(self):
        self.running = not self.running

    def toggle_rec(self):
        if self.rec is None:
            self.rec = Recorder(encode_ms=self.encode_ms.get()).start()
            self.rec_btn.config(text="Stop recording")
        else:
            self.rec.stop()
            self.rec = None
            self.rec_btn.config(text="Start recording")

    def _set_encode(self, _v):
        if self.rec is not None:
            self.rec.encode_ms = self.encode_ms.get()

    def compare(self):
        win = tk.Toplevel(self.root, bg=PANEL)
        win.title("Same workload, 30 s of phone time, under each policy")
        cond = dict(heavy=self.heavy.get(), throttled=self.throttled.get())
        rows = {p: E.Engine(p, ticks_hint=3000, **cond).run(3000) for p in E.POLICIES}
        cols = ["metric"] + E.POLICIES
        tv = ttk.Treeview(win, columns=cols, show="headings", height=len(rows["RR"]))
        for c in cols:
            tv.heading(c, text=c)
            tv.column(c, width=260 if c == "metric" else 120, anchor="w" if c == "metric" else "e")
        for k in rows["RR"]:
            tv.insert("", "end", values=[k] + [rows[p][k] for p in E.POLICIES])
        tk.Label(win, text="Condition: %s%s" % ("heavy load " if cond["heavy"] else "normal load ",
                                                "+ thermal throttling" if cond["throttled"] else ""),
                 bg=PANEL, fg=INK, font=BOLD).pack(padx=10, pady=6)
        tv.pack(padx=10, pady=(0, 10))

    # ---------------- drawing ----------------
    def draw_legend(self):
        c = self.legend
        c.delete("all")
        procs = []
        for t in self.engine.threads.values():
            if t.proc not in procs:
                procs.append(t.proc)
        x = 0
        for i, p in enumerate(procs):
            y = 6 if i < 7 else 26
            if i == 7:
                x = 0
            c.create_rectangle(x, y, x + 12, y + 12, fill=PROC_COLOR.get(p, "#ccc"), outline="")
            c.create_text(x + 16, y + 6, text=p, fill=INK, anchor="w", font=FONT)
            x += 30 + 8 * len(p)

    def draw_layers(self):
        c = self.layers
        c.delete("all")
        n = len(E.LAYERS)
        for i, name in enumerate(reversed(E.LAYERS)):  # App on top, Hardware at the bottom
            li = n - 1 - i
            glow = self.layer_glow[li]
            fill = "#3a5f8a" if glow else BG
            y = 6 + i * 40
            c.create_rectangle(4, y, 246, y + 34, fill=fill, outline=GRID)
            c.create_text(125, y + 17, text=name, fill=INK, font=BOLD if glow else FONT)
        self.layer_glow = [max(0, g - 1) for g in self.layer_glow]

    def draw_cores(self):
        c = self.cores
        c.delete("all")
        w = max(c.winfo_width(), 400)
        lane_h, label_w = 38, 110
        cell = (w - label_w - 10) / LANE_TICKS
        hist = self.engine.history[-LANE_TICKS:]
        busy = self.engine.stats["busy"]
        now = max(1, self.engine.now)
        for ci, (name, ctype, speed, power) in enumerate(E.CORES):
            y = 4 + ci * lane_h
            c.create_rectangle(0, y, label_w - 6, y + lane_h - 6, fill=CORE_TINT[ctype], outline="")
            c.create_text(8, y + 10, text="%s %s" % (name, ctype), fill=INK, anchor="w", font=BOLD)
            c.create_text(8, y + 25, text="busy %d%%" % (100 * busy[ci] // now), fill=INK, anchor="w", font=("Helvetica", 9))
            c.create_rectangle(label_w, y, w - 10, y + lane_h - 6, fill=BG, outline="")
            for k, row in enumerate(hist):
                tname = row[ci]
                if tname:
                    proc = self.engine.threads[tname].proc
                    x = label_w + k * cell
                    c.create_rectangle(x, y + 2, x + cell, y + lane_h - 8, fill=PROC_COLOR.get(proc, "#ccc"), outline="")
            last = hist[-1][ci] if hist else None
            if last:
                c.create_text(w - 14, y + 16, text=last, fill=INK, anchor="e", font=("Helvetica", 9, "bold"))

    def draw_metrics(self):
        s = self.engine.summary()
        lines = ["t = %.1f s phone time\n" % (self.engine.now * E.TICK_MS / 1000.0)]
        for k, v in s.items():
            lines.append("%-29s %7s" % (k, v))
        ready = sorted(self.engine.ready, key=lambda j: (j.t.cls, j.release))
        lines.append("\nReady queue (%d waiting for a core):" % sum(1 for j in ready if j.last_run != self.engine.now - 1))
        for j in ready[:9]:
            lines.append("  %-15s %-11s wait %3d ms" % (j.t.name, E.CLASS_NAME[j.t.cls], j.waited * E.TICK_MS))
        self.metrics.config(text="\n".join(lines))

    def draw_memory(self):
        m = self.engine.mem
        c = self.mem
        c.delete("all")
        c.create_text(0, 8, text="RAM used %d / %d MB   free %d MB   zRAM %d MB" % (m.used(), m.TOTAL, m.free(), m.zram_mb),
                      fill=INK, anchor="w", font=("Helvetica", 10))
        x0, x1, y = 0, 308, 20
        scale = (x1 - x0) / float(m.TOTAL)
        x = x0
        segs = [("System", m.system, "#5b6b7c")] + [(n, p["mb"], PROC_COLOR.get(n, "#ccc")) for n, p in m.procs.items()
                                                      if p["state"] != "killed"] + [("zRAM", m.zram_mb, "#444")]
        for n, mb, col in segs:
            c.create_rectangle(x, y, x + mb * scale, y + 22, fill=col, outline=PANEL)
            x += mb * scale
        c.create_rectangle(x0, y, x1, y + 22, outline=INK)
        lowx = x1 - m.LOW * scale
        critx = x1 - m.CRITICAL * scale
        c.create_line(lowx, y - 3, lowx, y + 26, fill="#f2c14e", dash=(3, 2))
        c.create_line(critx, y - 3, critx, y + 26, fill="#ff4d4d", dash=(3, 2))
        rows = sorted(m.procs.items(), key=lambda kv: kv[1]["adj"])
        for i, (n, p) in enumerate(rows[:12]):
            yy = 56 + (i % 6) * 18
            xx = 0 if i < 6 else 158
            col = MUTED if p["state"] == "killed" else INK
            txt = "%-9s %4s %s" % (n[:9], p["adj"], "KILLED" if p["state"] == "killed" else p["state"][:6] + (" z" if p["zram"] else ""))
            c.create_text(xx, yy, text=txt, fill=col, anchor="w", font=("Menlo", 9))
        while self.mem_seen < len(m.log):
            t, msg = m.log[self.mem_seen]
            self.mem_list.insert("end", "%5.2fs %s" % (t * E.TICK_MS / 1000.0, msg))
            self.mem_seen += 1
        self.mem_list.see("end")

    def draw_pipeline(self):
        c = self.pipe
        c.delete("all")
        if self.rec is None:
            c.create_text(10, 20, anchor="w", fill=MUTED, font=FONT,
                          text="Press Start recording: 3 real Python threads run the capture -> encode -> mux pipeline.")
            c.create_text(10, 44, anchor="w", fill=MUTED, font=FONT,
                          text="Slide the encoder time above 33 ms to overload it: the buffer fills and frames are dropped,")
            c.create_text(10, 64, anchor="w", fill=MUTED, font=FONT, text="but the capture thread never blocks.")
            return
        s = self.rec.snapshot()
        c.create_text(10, 16, text="T3 capture (producer)", fill=INK, anchor="w", font=BOLD)
        c.create_text(470, 16, text="T4 encoder (consumer)  ->  T6 muxer", fill=INK, anchor="w", font=BOLD)
        for i in range(SLOTS):
            x = 180 + i * 34
            filled = i < s["buffer"]
            c.create_rectangle(x, 32, x + 28, 62, fill="#4ea1ff" if filled else BG, outline=GRID)
        c.create_text(180, 76, text="buffer %d/%d   semaphores: full = %d, empty = %d" % (s["buffer"], SLOTS, s["buffer"], SLOTS - s["buffer"]),
                      fill=MUTED, anchor="w", font=FONT)
        c.create_text(10, 104, anchor="w", fill=INK, font=("Menlo", 11),
                      text="captured %5d   encoded %5d   written %5d   dropped %4d (%.0f%%)" % (
                          s["captured"], s["encoded"], s["written"], s["dropped"], 100.0 * s["dropped"] / max(1, s["captured"])))

    def pull_irqs(self):
        log = self.engine.irq_log
        while self.irq_seen < len(log):
            t, name, typ, src, path = log[self.irq_seen]
            self.irq_seen += 1
            if name in ("frame",):  # 30 per second: too many to list, still lights the layers
                continue
            self.irq_list.insert("end", "%6.2fs %-6s %-8s %s" % (t * E.TICK_MS / 1000.0, name, typ, src))
            for i in range(len(path)):
                self.layer_glow[i] = 6 + i
        self.irq_list.see("end")

    def loop(self):
        if self.running:
            self.engine.step()
        self.pull_irqs()
        self.draw_layers()
        self.draw_cores()
        self.draw_metrics()
        self.draw_memory()
        self.draw_pipeline()
        self.root.after(self.delay.get(), self.loop)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
