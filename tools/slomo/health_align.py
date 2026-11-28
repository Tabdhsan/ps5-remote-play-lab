#!/usr/bin/env python3
"""Line up the app's 5 s health log lines with what the camera saw in the same 5 s.

    health_align.py WORKDIR chiaki.log --t0 21:04:23.772

--t0 is the UTC wall-clock time of video t=0 (read the time.is clock with grab.py and subtract the
video time of that frame). The log's timestamps must be UTC too (the chiaki-ng-swift log is).

For each `Playback: health` line, prints the camera's view of the window it covers (content frames,
median and p90 lag, stream holds >= 45 ms) next to the log's own fields, then correlations, so you can
tell which logged numbers actually predict visible stutter.
"""
import argparse
import re

import numpy as np

from common import path, times

FIELDS = ["fps_in", "fps_shown", "replaced", "gaps", "gap_max", "arrival_p95", "queue",
          "present_p50", "present_p95", "present_split", "thermal", "mbps"]


def seconds(hms):
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def num(v):
    m = re.match(r"-?\d+(\.\d+)?", v or "")
    return float(m.group(0)) if m else np.nan


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("log")
    ap.add_argument("--t0", required=True, help="UTC HH:MM:SS.sss at video t=0")
    ap.add_argument("--window", type=float, default=5.0, help="seconds each health line covers")
    args = ap.parse_args()
    t = times(args.workdir)
    t0 = seconds(args.t0)
    pt, iv, miv, skip, lag, act = np.load(path(args.workdir, "cad_arrays.npy")).T
    act = act > 0

    print("log time  video window   n lag50 lag90 | holds >=62 max | " + " ".join(FIELDS))
    rows = []
    for line in open(args.log, errors="replace"):
        if "Playback: health" not in line:
            continue
        m = re.match(r"^\d{4}-\d\d-\d\dT(\d\d:\d\d:[\d.]+)Z", line)
        if not m:
            continue
        te = seconds(m.group(1)) - t0
        tb = te - args.window
        if te < 1 or tb > t[-1]:
            continue
        kv = dict(re.findall(r"(\w+)=(\S+)", line))
        w = act & (pt >= tb) & (pt < te)
        lw = lag[w]
        holds = iv[w & (iv >= 45) & (miv < 45)]
        ls = f"{w.sum():3d} {np.median(lw):5.1f} {np.percentile(lw, 90):5.1f}" if w.sum() > 5 else f"{w.sum():3d}   -     -  "
        print(f"{m.group(1)[:8]} v{max(tb, 0):5.1f}-{min(te, t[-1]):5.1f} {ls} | {len(holds):3d} "
              f"{int((holds >= 62).sum()):3d} {holds.max() if len(holds) else 0:5.1f} | "
              + " ".join(kv.get(f, "-") for f in FIELDS))
        if w.sum() > 5:
            rows.append((np.median(lw), len(holds), num(kv.get("replaced")), num(kv.get("fps_shown")),
                         num(kv.get("gap_max")), num(kv.get("arrival_p95")), num(kv.get("present_p50"))))
    if len(rows) < 3:
        return
    r = np.array(rows)

    def corr(a, b):
        ok = ~np.isnan(r[:, a]) & ~np.isnan(r[:, b])
        if ok.sum() < 3 or np.std(r[ok, a]) == 0 or np.std(r[ok, b]) == 0:
            return np.nan
        return np.corrcoef(r[ok, a], r[ok, b])[0, 1]

    print(f"corr(holds, replaced)={corr(1, 2):.2f}  corr(holds, fps_shown)={corr(1, 3):.2f}  "
          f"corr(holds, gap_max)={corr(1, 4):.2f}  corr(holds, arrival_p95)={corr(1, 5):.2f}  "
          f"corr(lag50, present_p50)={corr(0, 6):.2f}")


if __name__ == "__main__":
    main()
