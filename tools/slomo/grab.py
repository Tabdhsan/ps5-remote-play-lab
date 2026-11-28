#!/usr/bin/env python3
"""Save one frame of a clip as a PNG, to find region boxes and read the on-screen clock.

    grab.py CLIP.MOV OUT.png --t 12.5 [--crop x,y,w,h]

Read the time.is clock in the first frame you grab (and one near the end, as a check) to get the
wall-clock time of video t=0 for health_align.py: clock reading minus --t.
"""
import argparse
import subprocess


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("out")
    ap.add_argument("--t", type=float, default=0.0, help="video time in seconds")
    ap.add_argument("--crop", help="x,y,w,h")
    args = ap.parse_args()
    vf = []
    if args.crop:
        x, y, w, h = args.crop.split(",")
        vf = ["-vf", f"crop={w}:{h}:{x}:{y}"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{args.t:.4f}", "-i", args.clip, "-frames:v", "1",
                    *vf, args.out], check=True)
    print(args.out)


if __name__ == "__main__":
    main()
