"""Shared helpers for the slo-mo analysis scripts.

Every script works on one WORKDIR made by extract.py:

    WORKDIR/meta.json        regions and their raw frame sizes
    WORKDIR/t.npy            presentation time of every video frame, in seconds from the first frame
    WORKDIR/raw/<name>.raw   grey 8-bit frames of each cropped region, frame after frame
"""
import json
import os

import numpy as np


def meta(workdir):
    with open(os.path.join(workdir, "meta.json")) as f:
        return json.load(f)


def times(workdir):
    return np.load(os.path.join(workdir, "t.npy"))


def region(workdir, name):
    """The frames of one region as a read-only (N, h, w) uint8 memmap."""
    m = meta(workdir)["regions"][name]
    h, w = m["h"], m["w"]
    a = np.memmap(os.path.join(workdir, "raw", f"{name}.raw"), dtype=np.uint8, mode="r")
    n = a.size // (h * w)
    return a[: n * h * w].reshape(n, h, w)


def path(workdir, name):
    return os.path.join(workdir, name)


def rolling_percentile(x, half_window, q, step=20):
    """A cheap rolling percentile, evaluated every `step` samples."""
    out = np.zeros_like(x)
    for i in range(0, len(x), step):
        out[i : i + step] = np.percentile(x[max(0, i - half_window) : i + half_window], q)
    return out


def parse_windows(specs):
    """['2.7-38.4', '43.6-140.2'] -> [(2.7, 38.4), (43.6, 140.2)]."""
    out = []
    for s in specs or []:
        a, b = s.split("-")
        out.append((float(a), float(b)))
    return out
