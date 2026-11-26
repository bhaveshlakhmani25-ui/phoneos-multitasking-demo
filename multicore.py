"""Measured multi-core speedup on THIS computer.

A CPU-bound "encode 32 video frames" job is split across 1, 2, 4 and 8 worker PROCESSES
(multiprocessing), and also across 4 THREADS for contrast. In CPython, threads share one
interpreter lock (GIL), so CPU-bound threads do not run on several cores at once; separate
processes do, exactly like separate apps on a phone.

Run:  python3 multicore.py
"""
import os
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

FRAMES = 32
WORK = 4000000  # pixels per frame (pure-Python loop = CPU-bound)


def encode_frame(seed):
    """Toy 'encoder': a deterministic pure-Python checksum over a frame of pixels."""
    acc = seed
    for px in range(WORK):
        acc = (acc * 31 + px * 7) % 1000003
    return acc


def timed(executor_cls, workers):
    t0 = time.perf_counter()
    with executor_cls(max_workers=workers) as ex:
        out = list(ex.map(encode_frame, range(FRAMES)))
    return time.perf_counter() - t0, out


def main():
    cores = os.cpu_count()
    print("This computer reports %d logical cores. Job: encode %d frames.\n" % (cores, FRAMES))
    t0 = time.perf_counter()
    ref = [encode_frame(i) for i in range(FRAMES)]
    base = time.perf_counter() - t0
    rows = [("serial, 1 core", base, 1.0)]
    for w in (2, 4, 8, cores):
        if w > cores:
            break
        t, out = timed(ProcessPoolExecutor, w)
        assert out == ref, "parallel result must equal serial result"
        rows.append(("%d processes (%d cores)" % (w, w), t, base / t))
    t, out = timed(ThreadPoolExecutor, 4)
    assert out == ref
    rows.append(("4 threads, 1 process (GIL)", t, base / t))
    print("%-30s %10s %10s" % ("configuration", "time (s)", "speedup"))
    for name, t, sp in rows:
        print("%-30s %10.2f %9.2fx" % (name, t, sp))
    return rows


if __name__ == "__main__":
    main()
