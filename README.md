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
under `characters/`; the tooling here produces and flashes them
(`tools/prep_character.py`, `tools/clippy_pack/build_pack.py`,
`tools/flash_character.py`). The 1,800,000-byte cap is this device's LittleFS
budget.

## License

See [LICENSE](LICENSE).
