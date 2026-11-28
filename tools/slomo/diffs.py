#!/usr/bin/env python3
"""Per-frame change of every region: mean absolute difference to the previous frame, and mean brightness.

    diffs.py WORKDIR

Writes WORKDIR/diffs.npz with `t`, `<region>` (frame difference) and `<region>_mean` for each region.
Also prints the frame-interval histogram, which should be a single 1/240 s bin for a good clip.
"""
import argparse

import numpy as np

from common import meta, path, region, times


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    args = ap.parse_args()
    t = times(args.workdir)
    iv = np.round(np.diff(t) * 1e5) / 100
    vals, counts = np.unique(iv, return_counts=True)
    print("frame interval (ms) histogram:", dict(zip(vals.tolist()[:6], counts.tolist()[:6])))

    out = {"t": t}
    for name in meta(args.workdir)["regions"]:
        a = region(args.workdir, name)
        n = min(len(a), len(t))
        d = np.zeros(n, np.float32)
        mean = np.zeros(n, np.float32)
        for i in range(0, n, 2000):
            j = min(n, i + 2000)
            lo = max(0, i - 1)
            x = a[lo:j].astype(np.int16)
            dd = np.abs(np.diff(x, axis=0)).mean(axis=(1, 2))
            d[lo + 1 : j] = dd
            mean[i:j] = a[i:j].mean(axis=(1, 2))
        out[name] = d
        out[name + "_mean"] = mean
        print(name, n)
    np.savez(path(args.workdir, "diffs.npz"), **out)


if __name__ == "__main__":
    main()
