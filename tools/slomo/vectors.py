#!/usr/bin/env python3
"""Warp the phone onto the monitor, mask the shared area, and store band-passed frame vectors.

    vectors.py WORKDIR [--exclude x0,y0,x1,y1 ...]

Works at half the monitor region's raw size. --exclude boxes are in those half-size pixels and remove
things that differ between the two screens: the app's overlay pills, game HUD and minimap, anything
covering part of the phone. Check the mask with --preview OUT.png before the long run.

Writes WORKDIR/mask.npy, MV.npy / PV.npy (one unit vector per frame for monitor / phone, float16)
and diffs_masked.npz (`mdm`, `pdm`: masked frame differences, used by updates.py).
"""
import argparse

import cv2
import numpy as np

from common import path, region, times


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("--exclude", action="append", default=[], metavar="X0,Y0,X1,Y1")
    ap.add_argument("--erode", type=int, default=5, help="pixels trimmed off the mask edge")
    ap.add_argument("--preview", metavar="OUT.png", help="write the mask over one frame and stop")
    ap.add_argument("--preview-t", type=float, default=30.0)
    args = ap.parse_args()
    t = times(args.workdir)
    mon = region(args.workdir, "mon")
    phone = region(args.workdir, "phone")
    n_frames = min(len(t), len(mon), len(phone))
    h = np.load(path(args.workdir, "H.npy"))
    hh = np.diag([0.5, 0.5, 1.0]) @ h
    W, H = mon.shape[2] // 2, mon.shape[1] // 2

    mask = cv2.warpPerspective(np.full(phone.shape[1:], 255, np.uint8), hh, (W, H))
    mask = cv2.erode(mask, np.ones((args.erode, args.erode), np.uint8)) > 0
    for box in args.exclude:
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        mask[y0:y1, x0:x1] = False
    print("mask pixels", int(mask.sum()))

    def half_mon(i):
        return cv2.resize(np.asarray(mon[i]), (W, H), interpolation=cv2.INTER_AREA)

    def warped_phone(i):
        return cv2.warpPerspective(np.asarray(phone[i]), hh, (W, H), flags=cv2.INTER_AREA)

    if args.preview:
        i = min(int(np.searchsorted(t, args.preview_t)), n_frames - 1)
        m, p = half_mon(i), warped_phone(min(i + 12, n_frames - 1))
        dim = lambda x: np.where(mask, x, x // 3).astype(np.uint8)
        cv2.imwrite(args.preview, cv2.resize(np.vstack([dim(m), dim(p)]), None, fx=3, fy=3,
                                             interpolation=cv2.INTER_NEAREST))
        print(args.preview)
        return

    np.save(path(args.workdir, "mask.npy"), mask)
    n = int(mask.sum())
    mv = np.lib.format.open_memmap(path(args.workdir, "MV.npy"), mode="w+", dtype=np.float16, shape=(n_frames, n))
    pv = np.lib.format.open_memmap(path(args.workdir, "PV.npy"), mode="w+", dtype=np.float16, shape=(n_frames, n))
    mdm = np.zeros(n_frames, np.float32)
    pdm = np.zeros(n_frames, np.float32)

    def bandpass(x):
        x = x.astype(np.float32)
        y = cv2.GaussianBlur(x, (0, 0), 0.8) - cv2.GaussianBlur(x, (0, 0), 5)
        v = y[mask]
        v -= v.mean()
        return v / (np.linalg.norm(v) + 1e-6)

    prev_m = prev_p = None
    for i in range(n_frames):
        m = half_mon(i).astype(np.int16)
        p = warped_phone(i).astype(np.int16)
        if prev_m is not None:
            mdm[i] = np.abs(m - prev_m)[mask].mean()
            pdm[i] = np.abs(p - prev_p)[mask].mean()
        prev_m, prev_p = m, p
        mv[i] = bandpass(m)
        pv[i] = bandpass(p)
        if i % 5000 == 0:
            print(i, flush=True)
    mv.flush()
    pv.flush()
    np.savez(path(args.workdir, "diffs_masked.npz"), mdm=mdm, pdm=pdm)


if __name__ == "__main__":
    main()
