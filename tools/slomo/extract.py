#!/usr/bin/env python3
"""Crop regions out of a 240 fps slo-mo clip into raw grey frames, plus every frame's timestamp.

    extract.py CLIP.MOV WORKDIR --region mon=415,5,810,480 --region phone=616,784,344,208 \
        [--region clock=160,566,360,64] [--scale 0.5]

Each --region is name=x,y,w,h in the clip's own pixels (open one frame with grab.py to find them).
`mon` (the reference screen fed straight from the console) and `phone` (the streamed picture) are
required by the later steps. Regions are scaled by --scale (default 0.5) to keep the files small.

Needs ffmpeg and ffprobe on PATH. Frame times come from the clip's own presentation timestamps, so
an iPhone slo-mo original (not a re-timed export) gives 1/240 s spacing.
"""
import argparse
import json
import os
import subprocess

import numpy as np


def frame_times(clip):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
         "-of", "csv=p=0", clip],
        capture_output=True, text=True, check=True).stdout
    t = np.array(sorted(float(x.strip(",")) for x in out.split() if x.strip(",") not in ("", "N/A")))
    return t - t[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("workdir")
    ap.add_argument("--region", action="append", required=True, metavar="NAME=X,Y,W,H")
    ap.add_argument("--scale", type=float, default=0.5)
    args = ap.parse_args()

    os.makedirs(os.path.join(args.workdir, "raw"), exist_ok=True)
    t = frame_times(args.clip)
    np.save(os.path.join(args.workdir, "t.npy"), t)
    print(f"{len(t)} frames, {t[-1]:.2f} s, median spacing {np.median(np.diff(t)) * 1000:.3f} ms")

    regions = {}
    for spec in args.region:
        name, box = spec.split("=")
        x, y, w, h = (int(v) for v in box.split(","))
        ow, oh = int(round(w * args.scale)), int(round(h * args.scale))
        dest = os.path.join(args.workdir, "raw", f"{name}.raw")
        with open(dest, "wb") as f:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-i", args.clip, "-fps_mode", "passthrough",
                 "-vf", f"crop={w}:{h}:{x}:{y},scale={ow}:{oh}:flags=area,format=gray",
                 "-f", "rawvideo", "-"],
                stdout=f, check=True)
        n = os.path.getsize(dest) // (ow * oh)
        regions[name] = {"x": x, "y": y, "w_src": w, "h_src": h, "w": ow, "h": oh, "frames": n}
        print(f"{name}: {n} frames of {ow}x{oh}")

    with open(os.path.join(args.workdir, "meta.json"), "w") as f:
        json.dump({"clip": os.path.basename(args.clip), "scale": args.scale, "regions": regions}, f, indent=2)


if __name__ == "__main__":
    main()
