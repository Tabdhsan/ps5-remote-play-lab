#!/usr/bin/env python3
"""Find the perspective transform from the phone region onto the monitor region.

    homography.py WORKDIR [--times 20,30,50,60,75] [--lag-frames 4-30]

The phone shows the monitor's picture some frames later. For each sample time this matches SIFT
features between the phone frame and monitor frames a few frames earlier, keeps the lag with the most
RANSAC inliers, and saves the median transform to WORKDIR/H.npy (phone raw pixels -> monitor raw pixels).
Pick sample times with lots of detail on screen and no menus.
"""
import argparse

import cv2
import numpy as np

from common import path, region, times


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir")
    ap.add_argument("--times", default="20,30,50,60,75,95,105,120,130",
                    help="comma-separated sample times in seconds")
    ap.add_argument("--lag-frames", default="4-30", help="range of monitor frames to look back")
    args = ap.parse_args()
    t = times(args.workdir)
    mon = region(args.workdir, "mon")
    phone = region(args.workdir, "phone")
    lag_lo, lag_hi = (int(v) for v in args.lag_frames.split("-"))
    sift = cv2.SIFT_create()
    clahe = cv2.createCLAHE(2.0, (8, 8))
    best = []
    for s in (float(v) for v in args.times.split(",")):
        i = int(np.searchsorted(t, s))
        if i >= len(phone) or i - lag_hi < 0:
            continue
        pi = clahe.apply(cv2.resize(np.asarray(phone[i]), None, fx=2, fy=2))
        kp1, d1 = sift.detectAndCompute(pi, None)
        if d1 is None:
            continue
        res = []
        for lag in range(lag_lo, lag_hi, 2):
            mi = clahe.apply(np.asarray(mon[i - lag]))
            kp2, d2 = sift.detectAndCompute(mi, None)
            if d2 is None:
                continue
            good = [a for a, b in cv2.BFMatcher().knnMatch(d1, d2, k=2) if a.distance < 0.75 * b.distance]
            if len(good) < 8:
                continue
            src = np.float32([kp1[a.queryIdx].pt for a in good]) / 2
            dst = np.float32([kp2[a.trainIdx].pt for a in good])
            h, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
            if h is not None:
                res.append((int(inliers.sum()), lag, h))
        if res:
            r = max(res, key=lambda x: x[0])
            print(f"t={s:g}s inliers {r[0]} at lag {r[1]} frames")
            best.append(r)
    if not best:
        raise SystemExit("no match found: check the regions and sample times")
    hm = np.median(np.array([b[2] / b[2][2, 2] for b in best]), 0)
    print(np.round(hm, 3).tolist())
    np.save(path(args.workdir, "H.npy"), hm)


if __name__ == "__main__":
    main()
