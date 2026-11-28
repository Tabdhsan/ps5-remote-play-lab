# Tools

Two kinds of measurement were used in this project: the app's own health log, and a 240 fps slo-mo
camera pointed at the direct console picture and the streamed picture at the same time. The camera is
the ground truth; the log tells you why.

## session-report.py: the health log

The iOS fork writes a `Playback: health` line every 5 s (and a `summary` line at the end of a stream).
`session-report.py` splits pulled logs into sessions and prints them side by side, with flags for stalls,
low frame rate, thermal state and the in-stream test panel's marks. Standard library only.

```sh
# pull the logs off the phone (from the iOS fork)
IOS_DEVICE=<udid> IOS_BUNDLE_ID=<bundle-id> ./Scripts/pull-logs.sh
# report
python3 -I tools/session-report.py path/to/pulled-logs
python3 -I tools/session-report.py --csv health.csv path/to/pulled-logs
```

The fields are described in [docs/FINDINGS.md](../docs/FINDINGS.md#health-log-fields).

## slomo/: camera-based latency and cadence

Requirements: Python 3.10+, `numpy`, `opencv-python` (SIFT is in the main package since 4.4), and
`ffmpeg` / `ffprobe` on PATH. Run with `PYTHONDONTWRITEBYTECODE=1` if you don't want `__pycache__`.

```sh
python3 -m venv .venv && .venv/bin/pip install numpy opencv-python
export PYTHONDONTWRITEBYTECODE=1
```

How to film the clip is in [docs/SLOMO-PROTOCOL.md](../docs/SLOMO-PROTOCOL.md). In short: one fixed
camera at 240 fps sees the monitor (fed directly by the console), the phone (showing the stream), the
controller, and a [time.is](https://time.is) clock.

### Step by step

1. **Find the regions.** Grab a frame and note pixel boxes (x, y, w, h) for the monitor's picture, the
   phone's picture and the clock.

   ```sh
   python3 tools/slomo/grab.py clip.MOV frame.png --t 10
   ```

2. **Extract.** Crops each region to grey raw frames (half size by default) and saves every frame's
   presentation time. A ~2 minute clip at 240 fps is ~30k frames, a few GB of raw data.

   ```sh
   python3 tools/slomo/extract.py clip.MOV work \
       --region mon=415,5,810,480 --region phone=616,784,344,208 --region clock=160,566,360,64
   ```

3. **Frame differences.** `diffs.py work` writes per-frame change for each region. Check the printed
   interval histogram: a good original has one bin at 4.17 ms. A re-timed export will not.

4. **Homography.** `homography.py work --times 20,40,60,80` matches SIFT features between the phone
   and earlier monitor frames, and saves the phone-to-monitor transform. Choose times with a detailed,
   moving scene and no menus.

5. **Mask and vectors.** Preview the shared area first, exclude anything that differs between the two
   screens (app overlays, HUD, minimap, objects covering the phone), then run it for real:

   ```sh
   python3 tools/slomo/vectors.py work --exclude 0,0,202,24 --exclude 160,95,202,120 --preview mask.png
   python3 tools/slomo/vectors.py work --exclude 0,0,202,24 --exclude 160,95,202,120
   ```

   Each frame becomes a unit vector of band-passed pixels inside the mask (fine detail minus a blurred
   copy, which ignores brightness and colour differences between a monitor and a phone panel).

6. **Updates.** `updates.py work` finds the frames where each screen changes (a new picture) and prints
   10 s histograms of the gaps in phone refreshes. Use `--phone-hz 60` for a 60 Hz phone.

7. **Lag.** `lag.py work` matches each phone update to the monitor update with the most similar picture
   in the previous 300 ms. That time difference is the monitor-to-phone lag for that frame. Low `sharp`
   values (static scenes) are ambiguous and filtered later.

8. **Cadence.** Give the gameplay stretches (no menus or loading):

   ```sh
   python3 tools/slomo/cadence.py work --active 2.7-38.4 --active 43.6-140.2
   ```

   It counts new content frames per second on both screens, the gap histogram in 60 Hz refreshes,
   holds of 45 ms or more (and whether the source also paused, which means the game hitched, not the
   stream), content frames the phone never showed, lag percentiles and the worst holds.

9. **Line up with the log (optional).** Read the clock at a known video time with `grab.py`, work out
   the UTC time of video t=0, pull the app log for those minutes and run:

   ```sh
   python3 tools/slomo/health_align.py work chiaki.log --t0 21:04:23.772
   ```

   Each 5 s health line is printed next to what the camera saw over the same 5 s, with correlations.
   This is how we learned which logged numbers predict visible stutter (arrival gaps) and which don't.

### Input-to-photon (controller to screen)

The scripts above measure monitor-to-phone, which is the cost of streaming on top of the console's own
latency. For input-to-screen, add a `ctl` region on the thumb and stick, then for each stick flick find
the first frame where the thumb moves (frame difference in `ctl` rising above its noise) and the first
frame each screen shows the camera swinging (`mon` / `phone` difference rising). At 240 fps each frame
is 4.17 ms, so 20 flicks give a usable median. We did this by hand with frame montages; it is not
automated here.

### What not to commit

The raw crops, `.npy`/`.npz` arrays, videos, screenshots and pulled logs contain your screen, your
network and your console. `.gitignore` excludes them; keep it that way.
