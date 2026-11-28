#!/usr/bin/env python3
"""Cadence of new content on the phone, holds, skipped frames and lag, over the gameplay windows.

    cadence.py WORKDIR --active 2.7-38.4 --active 43.6-140.2 [--link-hz 60] [--min-sharp 0.02]

--active gives the stretches of real gameplay (leave out menus, loading and pauses). A phone update
counts as new content only when it matches a newer monitor frame than any shown before, so repeated
or re-presented frames are ignored.

Prints new-content frames per second (phone vs monitor), the gap histogram in link refreshes
(2 refreshes = an even 30 fps, 1 = 60 fps at a 60 Hz link), holds >= 45 ms split into source hitches
(the monitor also paused) and stream stalls, frames never shown on the phone, lag percentiles and the
largest holds. Writes content_events.npy and cad_arrays.npy (for health_align.py).
"""
import argparse

import numpy as np

from common import parse_windows, path, times


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("--active", action="append", required=True, metavar="START-END")
    ap.add_argument("--link-hz", type=float, default=60.0, help="stream frame rate / refresh unit")
    ap.add_argument("--min-sharp", type=float, default=0.02)
    ap.add_argument("--min-score", type=float, default=0.4)
    args = ap.parse_args()
    t = times(args.workdir)
    windows = parse_windows(args.active)
    lm = np.load(path(args.workdir, "lagmatch.npy"))
    phone = np.load(path(args.workdir, "phone_updates.npy"))
    mon = np.load(path(args.workdir, "mon_updates.npy"))

    def active(x):
        return np.any([(x >= a) & (x < b) for a, b in windows], axis=0)

    good = (lm[:, 1] >= 0) & (lm[:, 4] > args.min_sharp) & (lm[:, 3] > args.min_score)
    events = []
    newest = -1
    for j, k, lag in zip(lm[good, 0].astype(int), lm[good, 1].astype(int), lm[good, 2]):
        if k > newest:
            events.append((t[phone[j]], k, lag, phone[j]))
            newest = k
    ev = np.array(events)
    np.save(path(args.workdir, "content_events.npy"), ev)
    pt, mk, lag = ev[:, 0], ev[:, 1].astype(int), ev[:, 2]
    iv = np.diff(pt) * 1000
    miv = (t[mon[mk[1:]]] - t[mon[mk[:-1]]]) * 1000
    skip = np.diff(mk) - 1
    a = active(pt[1:]) & active(pt[:-1])
    dur = sum(b - a_ for a_, b in windows)
    unit = 1000.0 / args.link_hz

    print(f"active seconds {dur:.1f}")
    print(f"phone new-content frames/s {a.sum() / dur:.1f}   monitor frames/s {active(t[mon]).sum() / dur:.1f}")
    r = np.round(iv / unit).astype(int)
    for k in range(8):
        print(f"  {k} refreshes ({k * unit:5.1f} ms): {np.sum(r[a] == k):5d}  {100 * np.mean(r[a] == k):5.1f}%")
    print(f"  >=8: {np.sum(r[a] >= 8)}")
    hold = a & (iv >= 45)
    print(f"holds >=45 ms: {hold.sum()} ({hold.sum() / dur * 60:.1f}/min), longest {iv[a].max():.1f} ms")
    print(f"  source hitches (monitor also paused >=45 ms): {(hold & (miv >= 45)).sum()}")
    print(f"  with a content frame skipped on the phone: {(hold & (skip > 0)).sum()}")
    print(f"content frames never shown on the phone: {skip[a].sum()} of {np.diff(mk)[a].sum()}")
    print(f"holds >=70 ms: {(a & (iv >= 70)).sum()}   >=100 ms: {(a & (iv >= 100)).sum()}")
    la = lag[1:][a]
    print("lag p10/25/50/75/90/99:", np.percentile(la, [10, 25, 50, 75, 90, 99]).round(1), f"mean {la.mean():.1f}")
    for i in sorted(np.argsort(-iv * a)[:12]):
        print(f"  t={pt[i]:7.3f}s hold {iv[i]:6.1f} ms  monitor gap {miv[i]:5.1f}  skipped {skip[i]}  "
              f"lag before {lag[i]:.0f} after {lag[i + 1]:.0f}")
    np.save(path(args.workdir, "cad_arrays.npy"), np.c_[pt[1:], iv, miv, skip, lag[1:], a])


if __name__ == "__main__":
    main()
