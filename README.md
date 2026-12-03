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

## The reel

One scripted tour of the hardware, captured from the device itself: every
animated state, the provider marks, the approval dialog, the activity lamps —
and every event sound, put back on the timeline in post. This is what the
panel does; a download should look like this.

<div align="center">
  <video src="demo.webm" controls width="640"></video>
</div>

The file is recorded, not rendered: `tools/capture_video.py --demo --speed 4`
photographs the panel through the `shot` readback and re-attaches the tones at
the moments the console printed them -- the tour visits every screen,
including the stats page (see [Capture](#capture) — the same tool captured
this repository's release gates).

## Install & flash

Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/),
then pick your board:

```bash
pio run -e m5stack-core2          # or -e m5stick-s3
pio run -e m5stack-core2 -t upload
pio run -e m5stack-core2 -t erase # wipe a previously-flashed device first
```

Both environments pin `espressif32` `6.12.0` (see `platformio.ini`): its
Arduino core 2.0.17 is the last that ships the classic BLE GATT API
`src/ble_bridge.cpp` speaks. The partition table is the framework's
`no_ota.csv` — 2 MB app, ~1.9 MB LittleFS for character packs.

After an upload the port is left at the bootloader baud; reset the readback
baud before reading the log: `stty -F /dev/ttyACM0 115200 raw -echo`.
`{"cmd":"status"}` on the console answers with the running `version` and
`build` stamp — no boot-log timing lottery required.

## Configure

On the device: **A** cycles screens, **hold A** (or **C** on the Core2) opens
the menu, settings toggle sound, Bluetooth, the clock and the character.
A face-down pet naps and refills; a shake makes it dizzy. The companion
bridge — [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy) — pairs
over BLE (`/pippi scan`, `/pippi connect`) and drives the pet from a coding
session, including approval prompts answered on the device. Character packs
(`bufo` ships) are authored under `pi-pippi/characters/` and flashed with
`tools/flash_character.py`; the 1,800,000-byte cap is this device's LittleFS
budget.

## Where to look for more

| Document | What it answers |
| --- | --- |
| [REFERENCE.md](REFERENCE.md) | the complete wire protocol: Nordic UART Service UUIDs, every JSON command and status field, the file-push transport — build your own bridge or device without reading a line of this repo |
| [M5STICKS3_HARDWARE_ROADMAP.md](M5STICKS3_HARDWARE_ROADMAP.md) | board work: unused pins, power, and what each experiment found (`_ORIGINAL.md` keeps the source text) |
| [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy) | the reference bridge, character packs, and the deeper device documentation |
| `tools/` | each script's docstring: `shot.py` (panel readback), `capture_video.py` (this reel), `prep_character.py`, `flash_character.py`, `make_badges.py`, `prep_sounds.py` |
| `scripts/release.sh` | what a release promises: wire fields documented *and* parsed, badge art matching the shipped pixels, both boards building, every binary photographable |

## Provider art

`tools/make_badges.py` turns `assets/logos/` into `src/provider_badges.{h,cpp}`;
`--verify` proves the checked-in art decodes to the shipped picture (16 badges
× 2 sizes, silhouette floor 0.60). `assets/logos/SOURCES.json` records where
each mark was fetched. The mark on the home screen scales to the pet's measured
ink height at runtime (`homeBadgeH`), so a pack re-cut taller than the baked
constant never dwarfs it.

## Capture

`tools/capture_video.py` stitches a sequence of `shot` readbacks into a `.webm`
and puts the sound back in post. The readback photographs the panel but cannot
hear it, so the capture runs beside the console and timestamps every
`[snd] play <name>` the device prints; the mux synthesizes that event's
`tone()` (Hz/ms from `src/sounds.cpp`, checked against the C++ by `--selftest`)
at the recorded moment under the frames, mixed at `GAIN` (−38dBFS — the level
the desk settled on after four halvings). Demo mode is not required --
`--demo` merely arms `{"cmd":"demo","on":true}` for the scripted tour:

```bash
tools/capture_video.py --demo --seconds 95 --speed 4 --out demo.webm  # the tour above
tools/capture_video.py --seconds 20 --out /tmp/session.webm           # a live session
```

A 320x240 readback yields ~0.3-0.6fps measured (0.27-0.51 across runs at 2M),
so an event lands within a frame of its true moment -- the readback, not this
script, sets that floor. The demo therefore animates at 1/4 speed while its
scene clock keeps wall time, and `--speed 4` restores real time in post: 3fps
of a 4x-slower pet is 12fps of true motion, and every logged moment and the
audio track divide by the same factor, so a `wipe` logged at 20.7s sounds at
20.7s of the finished clip. Frames keep their measured durations, so video
and audio stay in step at whatever rate the device achieved.

## License

See [LICENSE](LICENSE).
