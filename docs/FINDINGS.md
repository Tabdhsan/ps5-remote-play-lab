# Findings

Technical notes for anyone picking this up. The goal was PS5 Remote Play to a phone driving AR glasses,
in a different room from the console, with good enough latency, smoothness and haptics to replace
sitting at the TV. It is shelved; see the [README](../README.md) for why.

Contents:

1. [Setup](#1-setup)
2. [iOS app: architecture and what we changed](#2-ios-app-architecture-and-what-we-changed)
3. [Measurement methodology](#3-measurement-methodology)
4. [Results](#4-results)
5. [iOS gotchas](#5-ios-gotchas)
6. [Android / RayNeo Pocket TV Pro](#6-android--rayneo-pocket-tv-pro)
7. [Remote Play protocol brief](#7-remote-play-protocol-brief)
8. [Perceptibility thresholds](#8-perceptibility-thresholds)
9. [Haptics research](#9-haptics-research)
10. [Display-only alternatives](#10-display-only-alternatives)
11. [Health log fields](#health-log-fields)

---

## 1. Setup

- **Console:** PS5 on Wi-Fi. There was no Ethernet in its room, and Powerline adapters were tried and
  failed in this house. A monitor on the PS5's HDMI served as the reference picture.
- **Phone:** iPhone Duo (120 Hz ProMotion-class inner screen), iOS 27.2, sideloaded build.
- **Glasses:** RayNeo AR glasses on USB-C (1080p, ~60 Hz), used as an external display.
- **Android device:** RayNeo Pocket TV Pro (section 6).
- **Controller:** DualSense over Bluetooth.
- **Network:** home router on 5 GHz, with the phone in a neighbouring room.

## 2. iOS app: architecture and what we changed

Base: [chiaki-ng/chiaki-ng-swift](https://github.com/chiaki-ng/chiaki-ng-swift) at `83b0cff`, with
[chiaki-ng-core](https://github.com/chiaki-ng/chiaki-ng-core) at `74a35d9`. Our work is on the
`ios-duo-remote-play` branch of [Tabdhsan/chiaki-ng-swift](https://github.com/Tabdhsan/chiaki-ng-swift/tree/ios-duo-remote-play)
and [Tabdhsan/chiaki-ng-core](https://github.com/Tabdhsan/chiaki-ng-core/tree/ios-duo-remote-play).

### How the app is put together

- **Core (C/C++, `lib/chiaki-ng-core`):** discovery, registration, session, Takion transport, FEC,
  crypto, video reorder and Opus audio playout. `Scripts/build-core.sh` builds it for each platform.
- **Bridge (`lib/bridge`):** C/C++/Objective-C glue between the core and Swift: the stream session, the
  audio engine (AVAudioEngine), DualSense feedback and input.
- **Video (`Sources/Video`):**
  - `LiveEncodedVideo` and `VideoDecoderClient`: Annex B to VideoToolbox decode.
  - `PendingFrames` / `FramePacing.hpp`: queueing and pacing between the decoder and the display link.
    It has no Apple types, so native tests can drive it.
  - `VideoSurface`: the Metal layer, CAMetalDisplayLink, colour shader and optional MetalFX.
  - `DisplayPolicy.hpp`: drawable format and HDR headroom choices.
  - `ControllerHapticsRenderer` / `HapticShaper`: controller feedback.
- **Swift app (`Sources/Chiaki*`):** SwiftUI features for consoles, settings, the stream view and menu,
  and diagnostics. Also the health log (`StreamHealthLog.swift`) and the test log (`StreamTestLog.swift`).
- **Scripts:**
  - `run-ios.sh`: build, Info.plist keys, SDK stamp, App Intents metadata, sideload IPA.
  - `install-device.sh`, `pull-logs.sh`, `session-report.py`.

### What we changed, round by round

1. **Stability.** An iOS device and sideload build path, audio session handling, disconnect on
   background, decoder recovery with a budget, and safety when the stream format changes.
2. **Adaptive smoothing.** The viewer picks Automatic, Lowest latency or Smooth. Automatic runs unpaced
   while frames arrive steadily. After a burst it switches to a short queue shown at the source cadence,
   with hysteresis.
3. **Rumble and adaptive triggers.**
   - Rumble goes through Core Haptics on the controller.
   - Trigger effects go through the GameController framework, because SDL can't send them on iOS
     (section 5).
   - A motor gate stops haptic audio and rumble from fighting.
4. **Audio recovery and catch-up.**
   - A watchdog recovers from audio interruptions, but never during a phone call.
   - The playout target adapts and decays faster.
   - The app catches up with a gentle 1.005x resample instead of hard drops, and only trims hard at
     twice the target.
   - A ramp removes clicks, and the IO buffer is sized by the smoothness setting.
5. **Presets.**
   - Competitive (lowest latency), Cinematic (smooth), Cool (lower bitrate and heat) and Custom.
   - Settings that need a new session apply on reconnect.
   - A one-time migration turned upscaling off.
6. **Test panel.** An in-stream pill switches smoothness and preset live, and marks "choppy" or "good"
   moments. Both go into the log as `Playback: TEST` lines for `session-report.py`.
7. **Drain-one-per-refresh pacing.**
   - The original unpaced path showed only the newest decoded frame on each refresh.
   - Wi-Fi often bunches frames, so two would land inside one 8.3 ms refresh and one was replaced
     unseen. 60 fps in showed as ~50 on screen, with uneven motion.
   - The new path shows the oldest waiting frame on each refresh, as long as at most two are waiting and
     the oldest is at most one refresh late. Otherwise it skips to the newest.
   - On a 120 Hz link this keeps all 60 frames of a jittery 60 fps stream. Bunched frames show at most
     8.3 ms later.
8. **30 fps cadence detection.** The app detects a 30 fps game inside a 60 fps stream (every picture
   arrives twice) and shows each picture for an even number of refreshes. Switching modes doesn't flash.
9. **Late latch.** The frame is picked at the last moment before the display link's deadline, not at the
   start of the callback.
10. **HDR headroom cap.** The layer asks for a little over two stops of EDR headroom instead of the
    screen's full ~8x, and halves the extra at `serious` thermal state. This saves a lot of panel power
    for little visible loss.
11. **10-bit SDR drawable.** SDR streams render into a 10-bit sRGB drawable instead of RGBA16Float, which
    halves the memory traffic.
12. **App Intent.** "Start Remote Play" works from Shortcuts, Spotlight and the Action button.
13. **External display (glasses mode).** Video goes to the external display in its own scene and window,
    and the phone shows black behind the touch controls. This needs a scene for the external role, not
    mirroring (section 5).

Core changes (`chiaki-ng-core`):

- Video reorder queue: frame-aware release with a 4 ms head timeout and more capacity. Late units within
  capacity pass through.
- The audio playout changes above.
- User-interactive QoS on the session thread, and the voice service class on UDP sockets.
- A 1280-byte MTU fallback for VPN paths.
- An iOS unicast discovery sweep of the local /24, because sideloaded apps can't get the multicast
  entitlement.

## 3. Measurement methodology

### Slo-mo camera

A fixed iPhone films at 240 fps and sees four things: the monitor (direct HDMI from the PS5), the phone
(the stream), the controller and a [time.is](https://time.is) clock. The full protocol is in
[SLOMO-PROTOCOL.md](SLOMO-PROTOCOL.md), and the scripts are in [tools/](../tools/README.md).

- **Content-matched monitor-to-phone lag.**
  - A homography (SIFT + RANSAC) warps the phone region onto the monitor region.
  - Each frame becomes a band-passed unit vector over a mask of the area both screens show.
  - For each phone update, the most similar monitor update in the previous 300 ms gives that frame's lag.
  - This measures what streaming adds on top of the console's own latency, frame by frame, and needs no
    special test pattern.
- **Cadence histograms.** The gaps between new content frames on each screen, counted in display
  refreshes. With a 60 fps source and a 60 Hz unit, a gap of 1 refresh is perfect and 2 means a repeated
  frame. For a 30 fps game, 2 is perfect.
- **Holds and skips.** Phone gaps of 45 ms or more, split into source hitches (the monitor paused too)
  and stream stalls. Also counted: content frames the phone never showed.
- **Input-to-photon.** From the thumb starting to move (frame difference on the stick region) to the
  first motion on each screen, over 20 flicks, on both monitor and phone.
- **Log alignment.** The clock gives the UTC time of every video frame, so each 5 s health line can be
  compared with what the camera saw in the same window.

### Health log

The app writes one `Playback: health` line every 5 s and a `summary` line at the end. The lines carry no
addresses or account details. The fields are listed [at the end](#health-log-fields).

## 4. Results

All results are with the PS5 on Wi-Fi, 1080p60 HEVC at ~15 Mbps, and the phone at 120 Hz unless noted.

| Measurement | Before | After pacing fix |
|---|---|---|
| Monitor-to-phone lag (median) | 50.3 ms | 43.6 ms |
| Frames shown per 60 | ~49 | ~58 |
| Share of 2-refresh gaps (16.7 ms, the ideal at 120 Hz) | 34% | 55% |
| Cadence | uneven | mostly even |

- **Input-to-screen.** About 106–133 ms on the phone, against about 62–67 ms on the monitor. Streaming
  adds about 45–65 ms on top of the console.
- **A fixed ~24 ms from GPU done to on screen on iOS.**
  - `present_slip` was 0, so no frame missed its target.
  - The delay is the CAMetalDisplayLink's own lead time, not an app bug we could fix.
  - It is a large share of the remaining lag.
- **Cinematic at 60 Hz judders with 30 fps games, and costs about 25 ms** (75 ms median against 50 ms for
  Competitive).
  - On a 30 fps game (Spider-Man), the phone alternated 3-refresh and 1-refresh gaps instead of an even
    2/2. The monitor stayed even.
  - Don't use the deep-queue mode for 30 fps content on a 60 Hz link.
- **The remaining long stalls line up with Wi-Fi arrival gaps.**
  - The holds the camera saw correlated with the log's `gap_max` and `arrival_p95`, not with decode or
    present time.
  - With the PS5 on Wi-Fi the stream crosses Wi-Fi twice, and that sets the floor.
- **Heat.** iOS reached `serious` thermal state within minutes of streaming. It was worse with the
  glasses attached, and the phone got very hot.
- **Battery.** About 1% per minute with the glasses powered from the phone, an estimated 7–9 W in total.

## 5. iOS gotchas

- **SDK stamp.**
  - iOS sizes an app by the SDK recorded in its Mach-O `LC_BUILD_VERSION`.
  - SwiftPM records the deployment target there, so a SwiftPM-built app ran letterboxed on the Duo's
    inner screen.
  - Full screen needs an SDK stamp of 27.1 or later. `run-ios.sh` rewrites it with
    `vtool -set-build-version ios 26.0 <sdk> -replace`, and adds the `DT*` Info.plist keys Xcode would add.
- **SDL's MFi path can't send DualSense effect reports on iOS**, so adaptive triggers go through the
  GameController framework (`GCDualSenseAdaptiveTrigger`) instead.
- **SDL 3.4.16 iOS rumble dies for good once its `CHHapticEngine` stops**, for example after an audio
  interruption or going to the background. The `stoppedHandler` sets the engine to nil, and every later
  `setIntensity` call errors. We drive rumble ourselves and restart the engine.
- **Don't override `application(_:configurationForConnecting:options:)` in a SwiftUI
  `@UIApplicationDelegateAdaptor`.** Even returning the session's own configuration for the main role made
  setting the main scene's delegate recurse through SwiftUI's delegate inspection, and the stack
  overflowed at launch. Claim the external display by observing `UIScene` connect and disconnect
  notifications instead.
- **Without a scene for the external role, iOS mirrors the phone.** It scales the phone UI onto the
  glasses (double scaling), and frames miss vsync at the glasses' 60 Hz. Give the external role its own
  scene configuration and window.
- **AWDL (AirDrop, Handoff, Continuity) causes periodic ~60 ms Wi-Fi hiccups** while the radio hops
  channels. Turning AirDrop off helps. So does putting the router's 5 GHz radio on channel 149 or 44, the
  usual AWDL channels, so each hop costs less.
- **Sideloaded apps get no multicast entitlement**, so console discovery can't broadcast. The core sweeps
  the local /24 with unicast instead, or you can enter the console's address.
- **Game Mode and 120 Hz keys.** Info.plist needs `GCSupportsGameMode` and
  `GCSupportsControllerUserInteraction`, plus `CADisableMinimumFrameDurationOnPhone` for 120 Hz and
  `UIApplicationSupportsIndirectInputEvents`.

## 6. Android / RayNeo Pocket TV Pro

The work is on the `smooth-pacing` branch of [Tabdhsan/momiji](https://github.com/Tabdhsan/momiji/tree/smooth-pacing),
based on [Momiji](https://github.com/yazanj082/momiji) 1.1.4.

### Device

The RayNeo Pocket TV Pro:

- Amlogic S905X5M, Android 14.
- **32-bit userspace only (armeabi-v7a).**
- `c2.amlogic` low-latency decoders.
- Kernel 5.15 with `CONFIG_HID_PLAYSTATION`.
- `rmem_max` of 256 KB.
- Glasses at 1080p, 59.94/60 Hz.
- Two USB-C ports.

### Stock Momiji test (Spider-Man, PS5 on Wi-Fi)

- Decode takes 3.8–5.7 ms, so the device is not the bottleneck.
- At 15 Mbps there were about 7 unrecoverable frames per minute; at 10 Mbps, about 2.7.
- The median of the worst arrival gap in each 10 s was about 36–38 ms at both bitrates.
- The PS5 sends only 1–2 FEC parity units per frame, so a small burst of loss can't be recovered.
- Momiji discarded out-of-order packets.
- Root cause: the PS5 is on Wi-Fi, so the stream crosses Wi-Fi twice.

### Momiji Smooth fork (built, never streamed or tested)

- A video reorder queue (a C port of the iOS core's) instead of discarding out-of-order packets.
- A frame pacer on vsync with an adaptive jitter buffer. It uses AChoreographer and
  `releaseOutputBufferAtTime`, ported from `FramePacing.hpp`.
- A 1 MB `SO_RCVBUF`, DSCP EF and `SO_PRIORITY` 6 on the Takion socket.
- A 1280-byte MTU fallback when Senkusha fails, and over VPN addresses.
- 0.5% audio catch-up.
- Settings import from another Momiji.
- `scripts/stream-report.sh` to summarise a stream's log.
- Its own application ID, so it installs next to stock Momiji. It builds armeabi-v7a and arm64-v8a.

Build it with JDK 17, NDK 26.1.10909125 and CMake 3.22.1:

```sh
cd android && ./gradlew assembleFdroidRelease
```

You need your own signing key. The build was **never streamed or tested**.

### Haptics on Android

Apps can't reach the DualSense's haptics or adaptive triggers over Bluetooth, because that needs hidraw,
which means root. Bluetooth gives two-motor rumble, gyro, the light bar and the touchpad. Over USB, Momiji
plays haptics through the DualSense's USB audio channels 3–4 (not tested here).

### Registration quirks

- Untick "Broadcast" when a host address is set, or registration fails.
- The PSN passkey sign-in page shows its QR code only in the WebView.

Verdict: Momiji 1.1.4 is the best existing Android client. Use it rather than this fork.

## 7. Remote Play protocol brief

- **Discovery:** UDP 987 (PS4) and 9302 (PS5), a text-based search and wake-up protocol.
- **Session:** HTTP-style requests over TCP 9295 set up the session and the control channel. The client
  proves it holds the registration key from pairing.
- **Takion:** an SCTP-like transport over UDP 9296 (init/cookie handshake, data chunks, acks). It carries
  protobuf control messages, video, audio and feedback.
- **Senkusha:** UDP 9297, the RTT and MTU probe that runs before the stream.
- **Crypto:** ECDH for the session key (secp256k1, with secp521r1 in newer paths). Payloads use AES-128 in
  CTR mode, and GMAC authenticates packets.
- **FEC:** Cauchy Reed-Solomon (Jerasure) parity units for each video frame. The PS5 sends few of them:
  1–2 per frame in our tests.
- **Media:** H.264 or HEVC video (HDR optional) and Opus audio. DualSense haptics arrive as an audio
  stream, and trigger effects as feedback events.
- **Internet play:** PSN holepunch (STUN-like) when the console isn't on the local network.

## 8. Perceptibility thresholds

- In back-to-back comparisons, skilled players can tell apart **about 20–40 ms** of extra latency. Casual
  play tolerates more.
- **Jitter is more visible than constant delay.** An uneven cadence, or a single 50–100 ms hold, is
  noticed more than a steady extra 20 ms.
- **Audio lag** becomes noticeable at about **100–125 ms** behind the picture.

So the ~45–65 ms streaming adds over the monitor is noticeable side by side, and the Wi-Fi holds are what
feels worst.

## 9. Haptics research

- **iOS:**
  - Core Haptics on a game controller (`GCController.haptics`) is parametric only: intensity and
    sharpness curves for each locality.
  - There is no raw HID output. The PS5 sends the DualSense's voice-coil haptics as an audio waveform,
    and iOS can't play that faithfully.
  - The best option is shaping the waveform's envelope into Core Haptics events (`HapticShaper.c`).
  - Adaptive triggers work through `GCDualSenseAdaptiveTrigger`.
- **Android:** see section 6.
- **PS5 side:** when Remote Play starts, the PS5 drops its local controller ("Server shutting down"). You
  can't keep the controller paired to the console for native haptics while watching the stream somewhere
  else.

## 10. Display-only alternatives

These apply if the phone or glasses only need to be a screen, with the controller still talking to the
PS5 directly.

- **The PS5 has no cast output:** no Miracast, AirPlay or Chromecast from the console.
- **A capture card plus encoding and streaming** to the glasses costs about 50–90 ms, which is worse than
  Remote Play.
- **Zero-delay wireless HDMI kits** (Teradek-class, uncompressed or near-lossless) are the low-latency
  option, with the glasses taking HDMI through an adapter. The catches are cost and line of sight.
- **Bluetooth range:** a controller paired to the PS5 across a hallway and through walls risks dropouts
  and input lag. Test that before buying anything.

---

## Health log fields

One line every 5 s (`Playback: health`) and a `summary` line at the end. The main fields:

| Field | Meaning |
|---|---|
| `t` | stream time (s) |
| `mbps`, `kbps`, `res`, `codec` | measured bitrate, requested bitrate, resolution, codec |
| `loss`, `pkt_gap` | frame loss %, missing transport sequence numbers % |
| `fec_fixed`, `kf_req` | frames repaired by FEC, keyframe requests |
| `rtt`, `rtt_max`, `jitter` | round trip and arrival jitter (ms) |
| `fps_in`, `fps_shown`, `content_fps` | frames received, frames displayed, the game's own rate |
| `dropped`, `replaced`, `lost`, `repeats` | frames dropped, replaced unseen within a refresh, lost, repeated |
| `gaps`, `gap_max`, `arrival_p95` | arrival gaps over the threshold, the largest one, 95th percentile arrival interval |
| `smooth`, `queue`, `depth_s` | pacing mode, mean queue depth, time spent at each pacing level |
| `present_p50`, `present_p95`, `present_slip`, `present_split`, `present_iv` | decode-to-screen times and misses |
| `latched`, `latch_missed`, `vsync_miss`, `link_hz` | late-latch and display-link stats |
| `decode_p95`, `dec_err`, `decode_recover`, `decode_giveup` | decode time and recoveries |
| `audio_under`, `audio_target` | audio underruns and the playout target (ms) |
| `gpu`, `drawable`, `headroom`, `screen`, `presenter` | render cost and output details |
| `thermal`, `thermal_max`, `battery` | device thermal state, battery state |
| `rumble`, `haptic_frames`, `haptic_fail` | controller feedback counters |
| `route` | `local` or `remote` (no addresses) |
