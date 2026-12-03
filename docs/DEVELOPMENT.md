# pippi-m5stack — development notes

Deep documentation for building, releasing, and instrumenting the firmware.
End users do not need this page; [README.md](../README.md) is the front door.

## Release gates

`scripts/release.sh --check` is what a release promises, in order:

- the working tree is clean — a release is built from a commit, not a moment;
- every wire field in `REFERENCE.md` is documented *and* parsed;
- all 16 provider badges × 2 sizes decode to the shipped picture (worst
  silhouette match 0.72, floor 0.60);
- both environments (`m5stack-core2`, `m5stick-s3`) build, and every shipping
  binary can be photographed.

Both environments pin `espressif32` `6.12.0` (see `platformio.ini`): its
Arduino core 2.0.17 is the last that ships the classic BLE GATT API
`src/ble_bridge.cpp` speaks — the 3.x cores replaced it with NimBLE. One
platform version serves both boards, so switching environments reuses the
same framework download. The partition table is the framework's `no_ota.csv`
(2 MB app, ~1.9 MB LittleFS for character packs), which stays inside 4 MB so
any board revision works.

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
at the recorded moment under the frames. Demo mode is not required --
`--demo` merely arms `{"cmd":"demo","on":true}` for the scripted tour:

```bash
tools/capture_video.py --demo --seconds 95 --speed 4 --out demo.webm  # the tour above
tools/capture_video.py --seconds 20 --out /tmp/session.webm           # a live session
```

A 320x240 readback yields ~0.3-0.6fps measured (0.27-0.51 across runs at 2M via
`{"cmd":"baud"}`), so an event lands within a frame of its true moment -- the
readback, not this script, sets that floor. The demo therefore animates at 1/4
speed while its scene clock keeps wall time, and `--speed 4` restores real time
in post: 3fps of a 4x-slower pet is 12fps of true motion, and every logged
moment and the audio track divide by the same factor, so a `wipe` logged at
20.7s sounds at 20.7s of the finished clip. Frames keep their measured
durations, so video and audio stay in step at whatever rate the device
achieved.

`--frames-dir` replays an existing frame run (`--keep-frames` keeps one);
the audio mix rides `GAIN` in `tools/capture_video.py`.

## Serial console

The console speaks one JSON command per line (`REFERENCE.md` owns the full
contract). Handy during development:

- `{"cmd":"status"}` — version, build stamp, session data;
- `{"cmd":"baud","rate":2000000}` — re-tunes UART0 for the readback (the ack
  leaves at the old rate; 115200 returns on every boot);
- `{"cmd":"demo","on":true}` — arm the scripted tour;
- `{"cmd":"snd","name":"approve"}` — fire one event sound on demand;
- `{"cmd":"shot"}` — one panel photograph as `[shot]` lines.

Opening the port from Python resets the board (modem lines); a shell `echo`
does not — which is how commands are sent by hand.

## Tools

Each script's docstring is authoritative: `shot.py` (panel readback),
`capture_video.py` (the reel), `prep_character.py` (pack prep + `--align`),
`flash_character.py` (LittleFS push), `make_badges.py` (provider art),
`prep_sounds.py` (pack sound conversion).
