#!/usr/bin/env python3
"""Find the frames where each screen shows a new picture, and print cadence histograms.

    updates.py WORKDIR [--phone-hz 120] [--window 10]

A screen "updates" when its masked frame difference jumps above a rolling noise floor. Long runs above
the floor (fast motion) are split at internal minima. Writes mon_updates.npy, phone_updates.npy
(frame indices of each update onset) and mot.npy (rolling monitor motion level).

The histogram bins are centred on whole phone refreshes (8.3 ms at 120 Hz), per --window seconds.
"""
import argparse

import numpy as np

from common import path, rolling_percentile, times


def onsets(x, k_mult, k_add, max_len):
    n = len(x)
    noise = rolling_percentile(x, 60, 10)
    above = x > np.maximum(noise * k_mult, noise + k_add)
    out = []
    i = 1
    while i < n:
        if not above[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and above[j + 1]:
            j += 1
        seg = x[i : j + 1]
        starts = [i]
        if j - i + 1 > max_len:
            for k in range(2, len(seg) - 2):
                local = 0.6 * max(seg[max(0, k - 3) : k].max(), seg[k + 1 : k + 4].max())
                if seg[k] < seg[k - 1] and seg[k] <= seg[k + 1] and seg[k] < local and i + k - starts[-1] >= 2:
                    starts.append(i + k)
        out += starts
        i = j + 1
    return np.array(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("--phone-hz", type=float, default=120.0)
    ap.add_argument("--window", type=float, default=10.0, help="seconds per histogram row")
    args = ap.parse_args()
    t = times(args.workdir)
    m = np.load(path(args.workdir, "diffs_masked.npz"))
    mdm, pdm = m["mdm"], m["pdm"]
    t = t[: len(mdm)]

    mon = onsets(mdm, 1.6, 0.5, 5)
    phone = onsets(pdm, 1.6, 0.6, 3)
    np.save(path(args.workdir, "mon_updates.npy"), mon)
    np.save(path(args.workdir, "phone_updates.npy"), phone)
    np.save(path(args.workdir, "mot.npy"), rolling_percentile(mdm, 48, 50))

    vs = 1000.0 / args.phone_hz
    bins = [0] + [(k + 0.5) * vs for k in range(1, 11)] + [11.5 * vs, 2000]
    for name, u in (("MONITOR", mon), ("PHONE", phone)):
        iv = np.diff(t[u]) * 1000
        print(f"{name}: {len(u)} updates, {len(u) / (t[-1] - t[0]):.1f}/s")
        print("   bins (ms):", [round(b, 1) for b in bins])
        a = 0.0
        while a < t[-1]:
            b = a + args.window
            sel = (t[u[1:]] >= a) & (t[u[1:]] < b)
            hist, _ = np.histogram(iv[sel], bins)
            print(f"  {a:5.0f}-{b:5.0f}s {sel.sum() / args.window:5.1f}/s |" + " ".join(f"{c:4d}" for c in hist))
            a = b


if __name__ == "__main__":
    main()
