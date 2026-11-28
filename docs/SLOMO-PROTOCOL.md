# Slo-mo latency test: how to film

One clip, filmed at 240 fps, that shows four things at once:

- the **monitor**, fed straight from the console over HDMI (the reference picture);
- the **phone**, showing the Remote Play stream;
- the **controller**, with your thumb on the right stick;
- a **clock**: [time.is](https://time.is) in a browser window, so the clip can be lined up with the app's log.

Each slo-mo frame is 4.17 ms. The analysis is in [tools/README.md](../tools/README.md).

## Before you start (5 min)

**Camera phone**

- Settings → Camera → Record Slo-mo → 1080p at 240 fps.
- At least ~2 GB free (a 2 minute clip is around 1 GB).
- A prop to hold it still in landscape (books, a mug). It must not move during the clip.
- Room lights on so the thumb is easy to see. Turn off any lights that flicker.

**Console and phone under test**

- Phone brightness at max, auto-brightness off. Monitor in its game / low-latency mode.
- The console outputs to the monitor directly while streaming to the phone. (On a PS5 the local output
  keeps going during Remote Play, so this works.)
- A game with a lot of fine detail and a free camera. Rocket League Free Play with Ball Cam off worked
  well: park the car facing down the field, so a camera swing changes the whole picture. A 30 fps game
  (for example Spider-Man) is a good second clip to test 30 fps cadence.
- Keep everything else the same across clips: same spot, same Wi-Fi, no AirDrop / Handoff changes
  partway. Note the stream settings (preset, bitrate, resolution, codec) for each clip.

## Framing

- Phone propped right next to the monitor, both screens sharp and as large as possible. The phone's
  picture should be at least ~350 px wide in the clip.
- The controller held next to the screens, thumb and right stick seen from the side.
- The clock somewhere in frame, readable.
- 30–50 cm from the camera. Tap the screens in the camera app to focus there and lock exposure (long press).
- Nothing should cover part of the screens. If something does, exclude it in the mask step later.

## The clip

Start recording, say the clip's name out loud (slo-mo records sound), then:

1. **20 stick flicks.** Flick the right stick hard left, hold ½ s, let go, wait 2 s. Then hard right,
   hold ½ s, let go, wait 2 s. Repeat until 20. Flick sharply: a slow push makes the onset hard to see.
2. **10 jumps** (or any instant action with a big visual change), 2 s apart.
3. **30 s of continuous camera circles** (or driving), for cadence and stalls under constant motion.

Stop. No replays, menus or pause screens during these, or note their times so they can be left out of
the `--active` windows.

## Getting the file off the phone

You need the **original** 240 fps file, not a re-timed export:

- Photos → select the clip → Share → Options → turn on **All Photos Data**, then AirDrop it to the
  computer; or
- import with Image Capture.

Check with `ffprobe` that it is ~240 fps and that `diffs.py` shows one frame interval of 4.17 ms.

Right after filming, pull the app logs for the same minutes (the iOS fork's `Scripts/pull-logs.sh`) so the
health lines can be lined up with `health_align.py`.

## Optional clips

- **Menu test:** on the console's home screen, D-pad right, wait 1 s, D-pad left, wait 1 s, 20 times. The
  tile highlight moves instantly with no camera easing, which gives a very clean onset.
- **Setting A vs B:** the same clip with one setting changed (for example a low-latency preset vs a smooth
  one), back to back, to measure what the setting costs.

## Privacy

The clip shows your screens, your room and possibly notifications. Don't publish clips, frames or the
extracted raw data without checking them.
