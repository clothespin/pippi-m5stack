#pragma once

// The release stamp, printed on the boot line and reported by {"cmd":"status"}.
//
// This exists because "what is on this panel right now?" was otherwise unanswerable:
// the board gets flashed from whatever the tree happens to hold, and a desk pet runs
// headless, so a stale build is only ever discovered by noticing that something you
// fixed is still broken. The boot line turned out to be structurally uncapturable
// after a reset -- the CDC node is gone when it prints -- so status carries the
// answer too. One status call settles it before any measurement built on the
// firmware is trusted.
//
// scripts/release.sh is what writes this -- this repository's own cadence,
// independent of any bridge. The boot line prints it, and {"cmd":"status"}
// now reports it too, because the boot line is structurally uncapturable
// after a reset: the CDC node is gone when it prints (a 60-iteration re-open
// race logged 433 bytes and no boot line). One status call settles
// "what is on this panel right now?" without the reboot-timing lottery.
#define PIPPI_VERSION "0.1.0"

// The exact build within the release: `git describe` from platformio.ini.
// Two panels both answering "0.1.0" are distinguishable by their stamp --
// 7a38904-era and 819a897-era code shared a version number until the
// firmware got its own repo and its own tags. Unset outside PlatformIO
// builds (or on a tree with no tags yet), where the release stamp is all
// we have.
#ifdef PIPPI_BUILD
#define PIPPI_VERSION_BUILD PIPPI_VERSION " (" PIPPI_BUILD ")"
#else
#define PIPPI_VERSION_BUILD PIPPI_VERSION
#endif
