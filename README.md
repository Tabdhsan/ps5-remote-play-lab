# PS5 Remote Play Lab

> ⚠️ **Unfinished project. Shelved.** It stopped because of:
>
> 1. **Heat:** the iPhone reaches iOS "serious" thermal state within minutes, and gets very hot with AR glasses attached.
> 2. **Battery:** about 1% per minute with the glasses powered from the phone (an estimated 7–9 W), plus worries about long-term battery health.
> 3. **Haptics:** phones can't drive the DualSense's voice-coil haptics or adaptive triggers over Bluetooth, and the PS5 drops its own controller when Remote Play starts, so full haptics aren't possible.

**Goal:** to play video games in another room (the PS5 is in a different room) while wearing RayNeo GT AR
glasses.

This repo holds the write-up, the measurements and the measurement tools from a day-long experiment. The
experiment streamed PS5 Remote Play to an iPhone Duo driving RayNeo AR glasses, and to a RayNeo Pocket TV
Pro (Android). The code lives in three forks.

## The forks

| Fork | Branch | What it is | State |
|---|---|---|---|
| [Tabdhsan/chiaki-ng-swift](https://github.com/Tabdhsan/chiaki-ng-swift/tree/ios-duo-remote-play) | `ios-duo-remote-play` | iPhone / iPhone Duo port of the native Swift chiaki-ng app: frame pacing, rumble and adaptive triggers, audio recovery, presets, test panel, health log, glasses mode | Works, shelved |
| [Tabdhsan/chiaki-ng-core](https://github.com/Tabdhsan/chiaki-ng-core/tree/ios-duo-remote-play) | `ios-duo-remote-play` | Core changes the iOS app needs: video reorder queue, audio playout catch-up, QoS, MTU fallback, unicast discovery | Works, shelved |
| [Tabdhsan/momiji](https://github.com/Tabdhsan/momiji/tree/smooth-pacing) | `smooth-pacing` | "Momiji Smooth": Android fork of Momiji 1.1.4 for the Pocket TV, with a reorder queue, vsync frame pacer, socket tuning and audio catch-up | **Built but never streamed or tested** |

To build the iOS app, clone the fork with `--recurse-submodules`. Its `.gitmodules` points at the core
fork. For Android, use [upstream Momiji](https://github.com/yazanj082/momiji/releases); it is the best
existing Android client.

## Verdict

It works, but not well enough to replace the TV, and the phone pays for it in heat and battery.

- **Latency:** streaming adds about 45–65 ms on top of the console. Input-to-screen was about 106–133 ms
  on the phone, against 62–67 ms on a monitor connected directly. Side by side, the difference is
  noticeable.
- **Smoothness:** fixing the frame pacing took the phone from ~49 to ~58 of 60 frames shown, and the
  median monitor-to-phone lag from 50.3 to 43.6 ms. The remaining stalls line up with Wi-Fi arrival gaps:
  with the PS5 on Wi-Fi, the stream crosses Wi-Fi twice.
- **iOS floor:** about 24 ms of fixed display-link lead from GPU done to on screen, which the app can't
  remove.
- **Heat, battery and haptics:** see the warning at the top. These stopped the project, not the picture.

## Why it was shelved, in more detail

- **Heat.** iOS thermal state reaches `serious` within minutes. With the glasses attached, the phone gets
  very hot to hold. Capping HDR headroom and using a 10-bit SDR drawable helped, but not enough.
- **Battery.** About 1% per minute with the glasses, an estimated 7–9 W. A long session would mean daily
  deep cycles and heat, which is bad for battery health.
- **Haptics.**
  - iOS exposes only parametric Core Haptics for controllers, with no raw HID output. Android apps can't
    reach DualSense haptics over Bluetooth without root.
  - You can't keep the controller on the PS5 for native haptics either: the PS5 drops its local
    controller when Remote Play starts ("Server shutting down").
  - The PS5 has no cast output to use the glasses as a plain screen.

## Future options

- **Wire the PS5.** Ethernet or MoCA (Powerline failed in this house). Removing one Wi-Fi hop is the
  biggest single fix for stalls.
- **A zero-delay wireless HDMI kit** (Teradek-class) from the PS5 to the glasses. This keeps the
  controller on the PS5 with full haptics. Check Bluetooth range across the hallway first.
- **A capture card** into a computer that streams to the glasses. It costs about 50–90 ms, worse than
  Remote Play.
- **Wait for PC ports** (GTA and others), then stream from a PC or Mac with Moonlight / Sunshine, which
  has better clients and pacing.
- **A Mac port** of this work: the chiaki-ng-swift base already targets macOS.

## What's here

- [docs/FINDINGS.md](docs/FINDINGS.md): detailed technical findings for someone continuing the work.
  Covers the iOS architecture and every change, the measurement method, results, iOS gotchas, the
  Android / Pocket TV findings, a Remote Play protocol brief, perceptibility thresholds, and the haptics
  and display-only research.
- [docs/SLOMO-PROTOCOL.md](docs/SLOMO-PROTOCOL.md): how to film a 240 fps latency test.
- [tools/](tools/README.md): `session-report.py` for the app's health logs, and the slo-mo analysis
  pipeline (`tools/slomo/`): content-matched lag, cadence, holds, and log alignment.

## License

[AGPL-3.0](LICENSE), consistent with chiaki-ng and Momiji, which the forks are based on.
