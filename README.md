# PhoneOS Multitasking Simulator — OS Case Study 5 (Mobile Phone Multitasking)

Working model for the Operating Systems case study. **Python 3.9+, standard library only** (the assignment allows C/C++, Java, Python, OS simulation tools or spreadsheets).

| File | What it shows | OS concepts |
| --- | --- | --- |
| `demo.py` + `demo.html` | **Main demo.** One command opens a 5-step guided demo in the browser: OS structure, threads, scheduling, multi-core, memory. Python runs all the OS logic; the page only draws it | all |
| `app.py` | Older Tkinter GUI simulator (may show a blank window with macOS's built-in Tk 8.5; use `demo.py`): 8 core lanes (live Gantt), policy switch, interrupt buttons, OS layer path, memory + lmkd, live camera pipeline | all |
| `engine.py` | The phone model: threads, 3 scheduling policies, 8 big/little cores, thermal throttling, interrupts, RAM/zRAM/lmkd | scheduling, multi-core, interrupts, memory, OS structure |
| `sched.py` | FCFS, SJF, Priority, Round Robin, Priority + aging on 9 phone tasks: Gantt order, WT, TAT, RT | CPU scheduling |
| `benchmark.py` | Same workload, 3 policies × 4 conditions (normal, heavy, throttled, both) + memory-pressure demo | scheduling under different loads |
| `pipeline.py` | Camera app on **real threads**: capture → 8-slot semaphore buffer → encoder → muxer; single- vs multi-threaded | threads, multithreading, synchronization |
| `multicore.py` | **Real** multi-core speedup with processes vs threads (GIL) on your computer | multi-core |
| `figures.py` | Draws all 10 report/slide figures into `../figures/` (SVG; PNG on macOS) from the same data | |
| `test_prototype.py` | 9 self-checks (incl. every demo.py endpoint) | |
| `results.txt` | Output of every script, as quoted in the report | |

## Run

**Online:** the same demo is deployed on Render from this repo (`render.yaml`). The free plan sleeps when idle, so the first visit can take about a minute to wake up.


```bash
python3 demo.py                # the main demo: opens your browser (Windows: py demo.py)
python3 sched.py               # scheduling tables used in the report
python3 benchmark.py           # policy comparison under load
python3 pipeline.py            # real threads demo (about 9 s)
python3 multicore.py           # real multi-core demo (about 15 s)
python3 -m unittest -v test_prototype
```

**Older GUI (`app.py`) on macOS:** if `python3 app.py` says `No module named '_tkinter'`, use `/usr/bin/python3 app.py`, or install Tk with `brew install python-tk`. **Windows:** the python.org installer includes Tkinter.

## Demo script for the presentation (about 4 minutes)

Run `python3 demo.py`. Use the Next button or the → key to move between steps. Each step has an "OS concept" box and a "Say this" line on the right.

1. **OS structure:** press **Incoming call**. The event climbs Hardware → Kernel → HAL → Runtime → Framework → App, one layer at a time.
2. **Threads:** press **Record with 1 thread** (about 16 fps), then **Record with 3 threads** (30 fps). Tick **Slow encoder** and record again: the buffer fills and frames are dropped, but the camera never freezes.
3. **Scheduling:** click FCFS, Priority, then Priority + aging. Watch the orange touch row (P7) and the average waiting-time bars.
4. **Multi-core:** tick **Heavy load** and **Phone overheating**, then pick **Round Robin**: about 94% of frames are late. Pick **Our policy**: 0%. Press **Incoming call**.
5. **Memory:** press buttons 1 to 5 in order. kswapd compresses cached apps first, then lmkd kills Chrome (highest oom_adj). The camera is never killed.

## Model assumptions

One tick = 10 ms. 8 cores: C0–C3 little (speed 1), C4–C6 big (speed 2), C7 prime (speed 3). Thermal throttling slows big cores to 1 and prime to 1.5. Work and power numbers are illustrative units, not measurements of a real phone. `pipeline.py` and `multicore.py` are real measurements on the computer that runs them, so their numbers vary a little between runs (e.g. 3.8–4.0× speedup, 69–70 frames encoded): in a live demo say "about".
