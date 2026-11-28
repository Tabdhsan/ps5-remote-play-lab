#!/usr/bin/env python3
"""Content-matched monitor -> phone lag for every phone update.

    lag.py WORKDIR [--max-lag-ms 300]

For each phone update, compares the phone picture (a couple of frames after the onset, once it has
settled) with every monitor update in the preceding --max-lag-ms, using the band-passed vectors from
vectors.py, and takes the best match. `sharp` is how far the best match beats every non-neighbouring
candidate; low sharpness means a static or repetitive scene where the match is ambiguous.

Writes WORKDIR/lagmatch.npy with rows (phone update #, monitor update #, lag ms, score, sharp).
"""
import argparse

import numpy as np

from common import path, times


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("--max-lag-ms", type=float, default=300.0)
    args = ap.parse_args()
    t = times(args.workdir)
    mv = np.load(path(args.workdir, "MV.npy"), mmap_mode="r")
    pv = np.load(path(args.workdir, "PV.npy"), mmap_mode="r")
    n = len(mv)
    mon = np.load(path(args.workdir, "mon_updates.npy"))
    phone = np.load(path(args.workdir, "phone_updates.npy"))

    def settled(u, k, after):
        nxt = u[k + 1] if k + 1 < len(u) else n
        return min(u[k] + after, nxt - 1)

    mon_rep = np.array([settled(mon, k, 3) for k in range(len(mon))])
    mr = np.asarray(mv[mon_rep]).astype(np.float32)
    out = []
    for j in range(len(phone)):
        v = np.asarray(pv[settled(phone, j, 2)]).astype(np.float32)
        tj = t[phone[j]]
        cand = np.where((t[mon] >= tj - args.max_lag_ms / 1000) & (t[mon] <= tj))[0]
        if len(cand) < 3:
            out.append((j, -1, np.nan, 0, 0))
            continue
        c = mr[cand] @ v
        b = int(c.argmax())
        others = np.r_[c[: max(0, b - 1)], c[b + 2 :]]
        sharp = c[b] - (others.max() if len(others) else 0)
        out.append((j, cand[b], (tj - t[mon[cand[b]]]) * 1000, c[b], sharp))
    out = np.array(out)
    np.save(path(args.workdir, "lagmatch.npy"), out)
    ok = out[:, 1] >= 0
    print("matched", int(ok.sum()), "of", len(phone))
    for th in (0.0, 0.02, 0.05):
        g = ok & (out[:, 4] > th) & (out[:, 3] > 0.4)
        if g.sum():
            print(f"sharp>{th}: n={int(g.sum())} lag p10/25/50/75/90 =",
                  np.percentile(out[g, 2], [10, 25, 50, 75, 90]).round(1))


if __name__ == "__main__":
    main()
