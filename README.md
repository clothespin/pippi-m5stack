# pippi-m5stack

> Forked from
> [anthropics/claude-desktop-buddy](https://github.com/anthropics/claude-desktop-buddy)
> and generalized to support multiple coding agents, not just Claude.
> Extracted from the [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy)
> monorepo by `git subtree split -P src`, so `git blame` still reaches back
> through every firmware commit.

The firmware for the desk pet **pippi**, built for M5Stack hardware
(currently M5StickS3 and M5Stack Core2). It speaks a simple, agent-neutral
BLE protocol so any desktop app or CLI bridge can push session state,
permission prompts, and transcript snippets to the device — and read
approvals back.

This repository is versioned on its own cadence, independent of any bridge.
`src/version.h` is the release stamp the panel reports; `scripts/release.sh`
is the only thing allowed to bump it.

> **Building your own bridge, or your own device for a different board?**
> You don't need this code. See **[REFERENCE.md](REFERENCE.md)** for the wire
> protocol: Nordic UART Service UUIDs, JSON schemas, and the folder push
> transport. The reference bridge lives in
> [pi-pippi/bridges/pi](https://github.com/kaichen/m5stack-desktop-buddy/tree/main/bridges/pi).

## Hardware

Two boards are supported, both via the Arduino framework and M5Unified:

| Board | Panel | Input | Power |
| ----- | ----- | ----- | ----- |
| **M5StickS3** | 135×240 portrait ST7789V2 | A, B | PM1 |
| **M5Stack Core2** | 320×240 landscape ILI9341 + capacitive touch | A, B, C, touch | AXP192 / AXP2101 |

## Build & flash

```bash
pio run -e m5stack-core2          # or -e m5stick-s3
pio run -e m5stack-core2 -t upload
```

After an upload the port is left at the bootloader baud; reset the readback
baud before reading the log: `stty -F /dev/ttyACM0 115200 raw -echo`.

`{"cmd":"status"}` on `/dev/ttyACM0` answers with the running
`version` — no boot-log timing lottery required. `{"cmd":"shot"}` streams the
panel back for `tools/shot.py`. The `m5stack-core2-capture` env adds the
`[lamp]` flip probe on top of the same capture hooks.

## Provider art

`tools/make_badges.py` turns `assets/logos/` into `src/provider_badges.{h,cpp}`;
`--verify` proves the checked-in art decodes to the shipped picture (16 badges
× 2 sizes, silhouette floor 0.60). `assets/logos/SOURCES.json` records where
each mark was fetched.

## Character packs

Packs are authored in [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy)
under `characters/`; the tooling here prepares and flashes them
(`tools/prep_character.py`, `tools/flash_character.py`). The 1,800,000-byte cap
is this device's LittleFS budget.

## Capture

`tools/capture_video.py` stitches a sequence of `shot` readbacks into a `.webm`
and puts the sound back in post. The readback photographs the panel but cannot
hear it, so the capture runs beside the console and timestamps every
`[snd] play <name>` the device prints; the mux synthesizes that event's
`tone()` (Hz/ms from `src/sounds.cpp`, checked against the C++ by `--selftest`)
at the recorded moment under the frames. Demo mode is not required --
`--demo` merely arms `{"cmd":"demo","on":true}` for the scripted tour:

```bash
tools/capture_video.py --demo --seconds 40 --out /tmp/demo.webm    # the README walkthrough
tools/capture_video.py --seconds 20 --out /tmp/session.webm        # a live session
```

A 320x240 readback yields 0.62fps measured (0.64 on a second run), so an event
lands within ~1.6s of its true moment -- the readback, not this script, sets
that floor. Frames keep their measured durations, so video and audio stay in
step at whatever rate the device achieved.

## License

See [LICENSE](LICENSE).
