# pippi-m5stack

> Forked from
> [anthropics/claude-desktop-buddy](https://github.com/anthropics/claude-desktop-buddy)
> and generalized to support multiple coding agents, not just Claude.
> Extracted from the [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy)
> monorepo by `git subtree split -P src`, so `git blame` still reaches back
> through every firmware commit.

The firmware for the desk pet **pippi** — a small M5Stack companion that
watches your coding agent over Bluetooth. It sleeps when nothing is
happening, wakes when sessions start, waves when an approval is waiting, and
lets you answer from the device; your agent keeps asking in the terminal and
the first answer wins. This repository turns an M5StickS3 or M5Stack Core2
into that pet.

## See it work

One scripted tour of the hardware, captured from the device itself: every
animated state, the provider marks, the approval dialog, the activity lamps —
and every event sound, put back on the timeline in post. This is what the
panel does; a download should look like this.

<div align="center">
  <video src="demo.webm" controls width="640"></video>
</div>

## Install

You need [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/)
and an M5Stack board on USB.

```bash
pio run -e m5stack-core2 -t upload    # or -e m5stick-s3
```

That's the whole install: press any button to wake the pet, then pair it with
the [pi-pippi bridge](https://github.com/kaichen/m5stack-desktop-buddy)
(`/pippi scan`, `/pippi connect`). Flashing a second time keeps settings;
`pio run -e m5stack-core2 -t erase` wipes a previously-flashed device first.

After an upload the port is left at the bootloader baud; reset it before
reading the console: `stty -F /dev/ttyACM0 115200 raw -echo`. Asking
`{"cmd":"status"}` answers with the running `version` and `build` stamp, so
you can confirm what is on the device without a boot-log timing lottery.

## Configure

On the device:

| Press | Does |
| --- | --- |
| **A** | next screen (home · pet · stats) |
| **B** | scroll the transcript / next page |
| **C** or **hold A** | open the menu |
| tap (Core2) | the button or row under your finger |

The settings menu toggles sound, Bluetooth, the clock, and the character;
*next pet* cycles the built-in characters. Face the pet down and it naps,
refilling energy; shake it and it gets dizzy. Menu → *turn off* is a hard off
on the Core2 (its power controller): wake it with the side button or USB.

The companion bridge drives everything else from a coding session —
renaming the pet, saying whose desk it is, choosing which actions ask for
approval, and streaming custom character packs
(`tools/flash_character.py -e m5stack-core2 ../pi-pippi/characters/bufo`
flashes one over USB instead of Bluetooth).

## Which board

| Board | Panel | Input | Notes |
| ----- | ----- | ----- | ----- |
| **M5StickS3** | 135×240 portrait ST7789V2 | A, B | pocketable |
| **M5Stack Core2** | 320×240 landscape ILI9341 + capacitive touch | A, B, C, touch | needs a v1.1/Grey board (PSRAM) |

## If something is off

- **Black screen** — the panel auto-powers-off after 30s; any button or tap
  wakes it (the wake tap is eaten, so brushing past can't answer a prompt).
- **`canvas alloc failed` at boot** — the board is an original Core2 v1.0
  without PSRAM; v1.1 and Grey are supported.
- **Shake/face-down misfire** — the motion thresholds live in
  `src/main.cpp` and vary with how the board sits on your desk.
- **Which build is on the device?** — `{"cmd":"status"}` on the console.

## Where to look for more

| Document | What it answers |
| --- | --- |
| [REFERENCE.md](REFERENCE.md) | the complete wire protocol: Nordic UART Service UUIDs, every JSON command and status field, the file-push transport — build your own bridge or device without reading a line of this repo |
| [M5STICKS3_HARDWARE_ROADMAP.md](M5STICKS3_HARDWARE_ROADMAP.md) | board work: unused pins, power, and what each experiment found (`_ORIGINAL.md` keeps the source text) |
| [pi-pippi](https://github.com/kaichen/m5stack-desktop-buddy) | the reference bridge, character packs, and the deeper device documentation |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | building and releasing: gates, `tools/`, provider art, the capture pipeline |
| `scripts/release.sh` | what a release promises: wire fields documented *and* parsed, badge art matching the shipped pixels, both boards building, every binary photographable |

## License

See [LICENSE](LICENSE).
