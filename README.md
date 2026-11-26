# PhoneOS: Mobile Phone Multitasking

**Operating Systems · Case Study 5.** A working model of how a phone's OS records video, plays music, runs Maps, downloads a file and answers a call, all at the same time.

**▶ Live demo: https://phoneos-multitasking-demo.onrender.com**
(free hosting: if the site has been idle, the first visit takes about a minute to wake up)

![Step 4: 8 cores live under heavy load and overheating, with our policy keeping every frame on time](docs/multicore.jpg)

All the OS logic is in **Python 3.9+, standard library only**. The browser page only draws what Python sends back. The assignment allows C/C++, Java, Python, OS simulation tools or spreadsheets.

## The demo in 5 steps

Each step has a **"What's happening now"** box that explains every click as it happens, plus the OS concept and a line for the presenter to say.

| Step | What you do | What you see | OS concepts |
| --- | --- | --- | --- |
| 1 · OS structure | Press 📞 Incoming call, 👆 Touch or 💬 SMS | The event climbs Hardware → Linux kernel → HAL → Runtime → Framework → App | Layered structure, interrupts, HAL, Binder IPC |
| 2 · Threads | Record with 1 thread, then 3 threads; tick "Slow encoder" | ~16 fps vs 30 fps on **real Python threads**; the 8-slot buffer fills and drops frames, but the preview never freezes | Multithreading, producer–consumer, semaphores, mutex |
| 3 · Scheduling | Click FCFS, SJF, Priority, Round Robin, Priority + aging | An animated Gantt chart, a WT/TAT/RT table and the touch task (P7) highlighted | CPU scheduling, starvation, aging |
| 4 · Multi-core | Pick a policy, tick Heavy load and Overheating, press 📞 | 8 live core lanes (prime / big / little); Round Robin ≈ 94% of frames late, our policy 0% | big.LITTLE, EAS, cpusets, cache affinity, thermal throttling |
| 5 · Memory | Press buttons 1 → 5 | kswapd compresses old apps into zRAM, then lmkd kills Chrome (highest oom_adj); the camera is never killed | RAM, zRAM, kswapd, lmkd, oom_adj |

![Step 5: memory pressure while recording; lmkd kills Chrome, the camera keeps recording](docs/memory.jpg)

## Run it on your computer

```bash
git clone https://github.com/bhaveshlakhmani25-ui/phoneos-multitasking-demo.git
cd phoneos-multitasking-demo
python3 demo.py          # Windows: py demo.py
```

Your browser opens the demo. Nothing to install. Press Ctrl+C in the terminal to stop it.

## Our proposed scheduling policy

1. **Priority classes + aging:** real-time audio > the app on screen > foreground > services > background. A task that waits gains priority, so nothing starves.
2. **The right core for the job (EAS):** the camera and touch run on the prime and big cores.
3. **cpusets:** background apps are locked to the little, battery-saving cores.
4. **Cache affinity:** a task stays on the same core when it can.

## Results

From `benchmark.py`: 30 s of simulated phone time, 3 policies × 4 conditions.

| Heavy load + overheating | Round Robin | Priority only | **Our policy** |
| --- | --- | --- | --- |
| Video/UI frames late | 99.8% | – | **0%** |
| Worst background wait | – | 530 ms | **160 ms** |

The trade-off: under our policy, background work (downloads, backup) finishes more slowly, so the screen and sound never stutter.

Real measurements on the computer that runs them (they vary a little between runs):

| Script | Result |
| --- | --- |
| `pipeline.py` | 1 thread ≈ 16 fps, 3 threads = 30 fps |
| `multicore.py` | 8 processes ≈ 4× faster; 4 threads give 1× because of Python's GIL |

## Files

| File | What it does |
| --- | --- |
| `demo.py` + `demo.html` | **The main demo:** a Python web server and the page that draws it |
| `engine.py` | The phone model: threads, 3 scheduling policies, 8 big/little cores, thermal throttling, interrupts, RAM / zRAM / lmkd |
| `sched.py` | FCFS, SJF, Priority, Round Robin and Priority + aging on 9 phone tasks: Gantt order, WT, TAT, RT |
| `benchmark.py` | Same workload under 3 policies × 4 conditions, plus the memory-pressure run |
| `pipeline.py` | The Camera app on real threads: capture → 8-slot semaphore buffer → encoder → muxer |
| `multicore.py` | A real multi-core speed-up test: processes vs threads |
| `figures.py` | Draws the 10 report and slide figures (into `../figures/`) |
| `app.py` | Older Tkinter version of the simulator; use `demo.py` instead |
| `test_prototype.py` | 9 self-checks, run automatically on every push |
| `results.txt` | Output of every script, as quoted in the report |
| `render.yaml` | Render hosting config |

Other commands:

```bash
python3 sched.py                          # scheduling tables
python3 benchmark.py                      # policy comparison under load
python3 pipeline.py                       # real threads (about 9 s)
python3 multicore.py                      # real multi-core test (about 15 s)
python3 -m unittest -v test_prototype     # the 9 tests
```

## Model assumptions

One tick = 10 ms. 8 cores: C0–C3 little (speed 1), C4–C6 big (speed 2), C7 prime (speed 3). Thermal throttling slows the big cores to 1 and the prime core to 1.5. Work and power are illustrative units, not measurements of a real phone. RAM: 8 GB; kswapd compresses below 700 MB free, lmkd kills below 350 MB.

The hosted site keeps one shared simulation, so viewers who click at the same time see each other's changes.

## Deploy your own copy

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/bhaveshlakhmani25-ui/phoneos-multitasking-demo)

`render.yaml` sets up a free Python web service that runs `python demo.py`. The server listens on Render's `PORT`.
