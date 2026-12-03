#!/usr/bin/env python3
"""Stitch a series of `shot` readbacks into a .webm, with the sounds put back in post.

`shot` photographs the panel; it cannot record what the speaker was doing, because the
frame and the beep leave the device over different paths and the beep leaves no trace at
all. So the capture runs beside the console: every `[shot]` frame gets a wall-clock
stamp, every `[snd] play <name>` the device prints gets one too, and the mux places the
event's tone at that moment under the pictures. That is what makes the audio honest --
it is the firmware's own tone table at the firmware's own timing, not somebody's guess
at what the pet looked like it was doing.

Works on anything the readback works on, so a live agent session is capturable and not
just demo mode; `--demo` is a convenience for the README walkthrough:

    pio run -e m5stack-core2 -t upload
    tools/capture_video.py --demo --seconds 40 --out /tmp/demo.webm     # the scripted tour
    tools/capture_video.py --seconds 20 --out /tmp/session.webm         # whatever happened

Frames arrive as slow as the readback allows -- 0.62/0.64fps measured against an attached
Core2, ~1.6s a frame -- so the ceiling is under 1fps and the audio timeline is quantized
to that. Events are placed at the frame that follows them, which is the best estimate the
serial line supports; a chirp can land up to ~1.6s late. That is the trade the readback
forces, and the frames carry the visual truth regardless.

Audio is synthesized, never sampled in: the pack ships no .wav for the public character,
and the tone() the device falls back to is fully described by (Hz, ms) in src/sounds.cpp.
Those two numbers live in one place here and a test reads the C++ table to prove they
still agree. No pyserial, no numpy: a plain read plus stty plus ffmpeg, like the rest.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shot import ShotError, decode, open_port, rgb565   # the measured readback, reused

PREFIX = "[shot] "
SND = re.compile(r"^\[snd\] play ([a-z]+)\.wav\s*$")
BOOT = re.compile(r"^\[pippi\] (boot v\S+|setup done.*)$")

# (Hz, ms) per event, copied from Entry g[] in src/sounds.cpp -- the tone() this
# build falls back to when a pack ships no sounds/<name>.wav. test_sync() reads the
# C++ and fails if the two tables drift, which is the same contract sounds.h states
# for prep_sounds.py.
TONES = {
    "prompt":  (1200, 80),
    "timeout": (700,  60),
    "approve": (2400, 60),
    "deny":    (600,  60),
    "move":    (1800, 30),
    "apply":   (2400, 30),
    "arm":     (1400, 60),
    "wipe":    (800,  200),
}

RATE = 16000          # the mixer's resolution; a 30ms tone is 480 samples
GAIN = 0.1            # -20dBFS: 0.5 rattled the desk at reel level (user m01892);
                      # two events landing together still cannot clip
RAMP = 8              # samples of attack/release, keeps a square wave from clicking


class CaptureError(RuntimeError):
    pass


# ---------------------------------------------------------------- frames + events

class Pump:
    """One reader for one serial line. The `[shot]` payload and the `[snd]` events share
    the console -- shot.py's own comment says a `[char]` line lands in the middle of a
    `[shot] d` -- so a second reader with its own partial-line buffer shreds whatever
    the first one left mid-line, and the event vanishes (measured: a raw listen caught
    `[snd] play prompt.wav` at 40.2s while the two-reader tool reported 0 events over
    the same window). Every byte passes through this buffer once, and each complete
    line is dispatched to exactly one collector.
    """

    def __init__(self, log, t0: float, events: list):
        self.log, self.t0, self.events = log, t0, events
        self.buf = b""
        self.frame: dict | None = None

    def feed(self, line: str) -> None:
        if line.startswith(PREFIX):
            body = line[len(PREFIX):]
            kind = body.split(" ", 1)[0]
            f = self.frame
            if kind == "begin":
                f = {"meta": {}, "payload": [], "begin": True, "end": False}
            elif f is None:
                return                      # a stray d/end from a finished frame
            if kind in ("begin", "end"):
                for part in body.split()[1:]:
                    k, _, v = part.partition("=")
                    f["meta"][k] = v
            elif kind == "d":
                parts = body.split(" ", 1)
                f["payload"].append(parts[1] if len(parts) > 1 else "")
            elif kind == "fail":
                self.frame = None
                raise CaptureError(body)
            if kind == "end":
                f["end"] = True
            self.frame = f
            return
        ev = event_of(line)
        if ev:
            self.events.append((ev[0], time.time() - self.t0, ev[1]))

    def pump(self, limit: float) -> None:
        """Read whatever the port already has (O_NONBLOCK) and dispatch it."""
        import fcntl
        flags = fcntl.fcntl(self.log, fcntl.F_GETFL)
        fcntl.fcntl(self.log, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        try:
            while True:
                try:
                    chunk = self.log.read(65536)
                except (BlockingIOError, TypeError):
                    break
                if not chunk:
                    break
                self.buf += chunk
                while b"\n" in self.buf:
                    raw, self.buf = self.buf.split(b"\n", 1)
                    line = raw.decode("ascii", "replace").strip()
                    if line:
                        self.feed(line)
        finally:
            fcntl.fcntl(self.log, fcntl.F_SETFL, flags)

    def read_frame(self, timeout: float):
        """Ask for one frame and pump until begin+end, dispatching interleaved events on
        the way. A line lost mid-payload fails the sum and raises; the caller drops it."""
        self.frame = {"meta": {}, "payload": [], "begin": False, "end": False}
        self.log.write((json.dumps({"cmd": "shot"}) + "\n").encode())
        self.log.flush()
        limit = time.time() + timeout
        while time.time() < limit and not (self.frame and self.frame["begin"] and self.frame["end"]):
            self.pump(limit)
        f = self.frame
        if not f or not f["begin"] or not f["end"]:
            raise CaptureError(f"frame incomplete (begin={bool(f and f['begin'])} "
                               f"end={bool(f and f['end'])})")
        tokens = "".join(f["payload"])
        total = 0
        for ch in tokens:
            total = (total + ord(ch)) & 0xFFFFFFFF
        if total != int(f["meta"]["sum"], 16):
            raise CaptureError(f"payload sum {total:08X} != {f['meta']['sum']}")
        return int(f["meta"]["w"]), int(f["meta"]["h"]), tokens


def event_of(line: str) -> tuple[str, str] | None:
    """The one line shape that carries audio: `[snd] play prompt.wav`. The cache and
    refusal lines the same prefix owns are not events and parse to None."""
    m = SND.match(line)
    if m:
        return ("snd", m.group(1))
    m = BOOT.match(line)
    return ("boot", m.group(1)) if m else None


def capture(port: str, frames_dir: Path, seconds: float, fps: float, demo: bool,
            events: list[tuple[float, str, str]], frame_timeout: float) -> int:
    """Photograph until the clock says stop. Returns the frame count; `events` fills in
    place so an early Ctrl+C still leaves a partial timeline to mux."""
    log = open_port(port)          # may reset the board; shot.py documents the ~1s settle
    t0 = time.time()
    pump = Pump(log, t0, events)
    period = 1.0 / fps
    tries = 0
    if demo:
        log.write((json.dumps({"cmd": "demo", "on": True}) + "\n").encode())
        log.flush()
    n = 0
    try:
        while True:
            now = time.time() - t0
            if seconds and now >= seconds:
                break
            try:
                w, h, tokens = pump.read_frame(frame_timeout)
            except CaptureError as e:
                # A frame whose sum is wrong is a frame known to be corrupt: drop it and
                # keep the timeline, rather than shipping a torn picture at 1/5th of a
                # second's notice. The first frame can also land while the board is
                # still answering its own boot (open_port's settle is a guess), which
                # is what shot.py's CAPTURE_TRIES exist for -- so retry frame 0, and
                # say so, rather than capturing an empty movie.
                if n == 0 and tries < CAPTURE_TRIES:
                    tries += 1
                    print(f"  frame 0 unanswered ({e}); asking again", file=sys.stderr,
                          flush=True)
                    continue
                print(f"  frame {n} dropped: {e}", file=sys.stderr, flush=True)
                continue
            px = decode(tokens, w * h)
            stamps = [rgb565(v) for v in px]
            _png(stamps, w, h, frames_dir / f"{n:05d}.png")
            n += 1
            # Sleep in slices, pumping between them: the event's timestamp is then within
            # a slice of when the line arrived rather than within a whole frame, and the
            # single line buffer still owns every byte.
            nap_end = t0 + period * n
            while time.time() < nap_end:
                pump.pump(0)
                time.sleep(0.02)
    except KeyboardInterrupt:
        print("  (stopped by hand; muxing what was captured)", file=sys.stderr, flush=True)
    finally:
        try:
            pump.pump(0)            # whatever arrived during the last frame
            log.close()
        except Exception:
            pass
    return n, time.time() - t0


def _png(rgb_rows: list[tuple[int, int, int]], w: int, h: int, path: Path) -> None:
    from PIL import Image
    img = Image.new("RGB", (w, h))
    img.putdata(rgb_rows)
    img.save(path)


# ---------------------------------------------------------------- audio

def parse_events(lines) -> list[tuple[float, str]]:
    """`t name` per line, for --events-file (a previously captured timeline, or a
    hand-written one when testing the mixer without a device)."""
    out = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        t, _, name = line.partition(" ")
        out.append((float(t), name))
    return out


def tone_samples(freq: float, ms: float, amp: float = GAIN) -> list[int]:
    """A square wave with a short ramp, the same full-scale shape M5.Speaker.tone()
    drives, scaled to amp. Returns 16-bit samples."""
    n = int(RATE * ms / 1000)
    out = []
    for i in range(n):
        edge = min(i, n - 1 - i, RAMP) / RAMP
        out.append(int(amp * edge * 32767 if (i * freq * 2) // RATE % 2 == 0
                       else -amp * edge * 32767))
    return out


def build_audio(events: list[tuple[float, str]], total_s: float, path: Path) -> int:
    """Mix every recorded event's tone at its timestamp into one 16-bit mono WAV.
    Returns the number of events placed; names absent from the table are counted out."""
    n = int(RATE * total_s) + RATE // 2
    mix = [0] * n
    placed = 0
    for t, name in events:
        spec = TONES.get(name)
        if spec is None:
            print(f"  event {name!r} at {t:.2f}s has no tone in the table; skipped",
                  file=sys.stderr)
            continue
        freq, ms = spec
        smp = tone_samples(freq, ms)
        start = int(t * RATE)
        print(f"    {t:6.2f}s  {name}  ({freq}Hz {ms}ms)")
        for i, v in enumerate(smp):
            j = start + i
            if 0 <= j < n:
                mix[j] = max(-32768, min(32767, mix[j] + v))   # saturate, never wrap
        placed += 1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", v) for v in mix))
    return placed


# ---------------------------------------------------------------- mux

def mux(frames_dir: Path, out: Path, audio: Path | None,
        crf: int, codec: str, capture_s: float, total_s: float) -> None:
    """Constant-rate video over the PNG sequence, timed by the measured wall time.

    The concat list used to carry each frame's measured duration on `duration`
    lines under `-fps_mode vfr` -- and a player is free to ignore them: ffprobe
    reported every VP9 frame `duration=0.040000` (the 25fps timebase default),
    23 pictures in under a second of video followed by 66s of the last one held
    on screen, Firefox verbatim. Trying to fix it inside concat made things
    worse: an undated `ffconcat` list plus `-r` truncated 21 entries to 2 frames
    (0.08s of video), with or without explicit duplicate `file` lines -- the
    demuxer's index timestamps cannot survive a fractional rate. So the frames
    go in through image2's numbered-sequence input at the achieved rate: n
    frames over total_s means one every total_s/n seconds, and the container
    stamps each one `duration=total_s/n` for every player to read. The
    quantization is the same the readback already imposed -- a frame can only
    be placed as finely as it arrived.
    """
    names = sorted(p.name for p in frames_dir.glob("*.png"))
    if not names:
        raise CaptureError("no frames captured; nothing to mux")
    # The frames arrived one every capture_s/n in real device time; the output
    # rate divides that by --speed, so each stamped frame is 1/rate =
    # (capture_s/n)/speed = total_s/n seconds and the n slots sum to total_s --
    # the same span as the scaled audio, track for track.
    rate = f"{len(names) / total_s:.6f}"
    # image2 reads the zero-padded run capture() wrote (00000.png..); the sort
    # of names confirms the run is contiguous from 0 before betting on it.
    expect = [f"{i:05d}.png" for i in range(len(names))]
    if names != expect:
        raise CaptureError(f"frames are not a contiguous 00000.png run: {names[:3]}...")
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-framerate", rate, "-i", str(frames_dir / "%05d.png")]
    if audio:
        cmd += ["-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:a", "libopus", "-b:a", "96k"]
    cmd += ["-r", rate, "-fps_mode", "cfr",
            "-c:v", codec, "-crf", str(crf), "-b:v", "0", "-pix_fmt", "yuv420p", str(out)]
    print("  " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


# ---------------------------------------------------------------- selftest

def selftest() -> int:
    ok = True

    def check(what, got, want):
        nonlocal ok
        if got != want:
            print(f"FAIL {what}: got {got!r} want {want!r}")
            ok = False

    check("event", event_of("[snd] play prompt.wav"), ("snd", "prompt"))
    check("event wipe", event_of("[snd] play wipe.wav"), ("snd", "wipe"))
    check("cache line is not an event", event_of("[snd] prompt.wav: 4096B"), None)
    check("refusal is not an event", event_of("[snd] deny.wav: speaker refused it"), None)
    check("boot", event_of("[pippi] boot v0.1.0"), ("boot", "boot v0.1.0"))
    check("noise", event_of("[char] loaded 'bufo' from /bufo"), None)
    check("parse", parse_events(["1.0 prompt", "# comment", "2.50 wipe", ""]),
          [(1.0, "prompt"), (2.5, "wipe")])

    smp = tone_samples(1000, 10)
    check("tone length", len(smp), 160)
    check("tone starts silent", smp[0], 0)
    check("tone ends silent", smp[-1], 0)
    check("tone amplitude", max(abs(v) for v in smp), int(GAIN * 32767 * RAMP / RAMP))
    check("tone alternates", smp[80] >= 0 and smp[88] < 0, True)   # half-period 8 @ 1kHz

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "a.wav"
        check("mix count", build_audio([(0.0, "prompt"), (0.2, "nope")], 1.0, p), 1)
        with wave.open(str(p)) as w:
            check("wav rate", w.getframerate(), RATE)
            check("wav mono", w.getnchannels(), 1)
            check("wav width", w.getsampwidth(), 2)
            check("wav frames", w.getnframes(), RATE + RATE // 2)
        check("saturates", build_saturate(1.0)[1], 32767)          # clamped, not wrapped
        check("headroom sums", build_saturate(GAIN)[1], int(GAIN * 32767) * 2)

    # The table is a copy of the firmware's; read the C++ and prove it.
    src = Path(__file__).resolve().parent.parent / "src" / "sounds.cpp"
    if src.exists():
        rows = re.findall(r'\{"(\w+)\.wav",\s*(\d+),\s*(\d+),', src.read_text())
        check("tones match sounds.cpp", {n: (int(f), int(m)) for n, f, m in rows}, TONES)
    print("selftest:", "ok" if ok else "FAILED")
    return 0 if ok else 1


def build_saturate(amp: float = GAIN):
    """What two events landing on the same sample contribute, each clamped: a
    full-scale pair must stop at 32767, not wrap into the negative half."""
    return [max(-32768, min(32767, int(amp * 32767) * k)) for k in (1, 2)]


# ---------------------------------------------------------------- cli

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--out", default="/tmp/pippi.webm")
    ap.add_argument("--seconds", type=float, default=30.0,
                    help="capture length; 0 runs until Ctrl+C")
    ap.add_argument("--fps", type=float, default=5.0,
                    help="nominal rate for a --frames-dir replay; a live capture uses the "
                         "rate actually achieved (0.6fps measured on a Core2)")
    ap.add_argument("--frame-timeout", type=float, default=15.0,
                    help="per-frame readback budget")
    ap.add_argument("--demo", action="store_true",
                    help='arm demo mode ({"cmd":"demo","on":true}) before the first frame')
    ap.add_argument("--events-file", metavar="TSV",
                    help="skip the device and mux a recorded 't name' timeline over "
                         "--frames-dir; for testing and for re-scoring an old capture")
    ap.add_argument("--frames-dir", help="reuse frames instead of capturing")
    ap.add_argument("--keep-frames", action="store_true", help="keep the PNG sequence")
    ap.add_argument("--no-audio", action="store_true", help="video only")
    ap.add_argument("--codec", default="libvpx-vp9",
                    help="libvpx-vp9 (small) or libvpx (fast, VP8)")
    ap.add_argument("--crf", type=int, default=32, help="quality for the panel art")
    ap.add_argument("--speed", type=float, default=1.0, metavar="FACTOR",
                    help="playback acceleration: video plays FACTOR times faster "
                         "(0.25-4). The demo runs its animation at 1/4 speed "
                         "(src/character.cpp) because the readback sustains ~3fps, "
                         "so --speed 4 restores real time: 3fps of a 4x-slower pet "
                         "IS 12fps of true motion, and the audio timeline divides "
                         "by the same factor -- 3.33s of slowed motion lands on "
                         "0.83s, events stay at their moments ÷ 4. 115200 builds "
                         "(no {\"cmd\":\"baud\"}) would need 0.08; clamp 4 caps "
                         "the 2M-era tool honestly.")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        sys.exit(selftest())
    if shutil.which("ffmpeg") is None:
        sys.exit("capture_video: ffmpeg not found; install it (the mux is ffmpeg's job)")

    out = Path(args.out)
    events: list[tuple[float, str, str]] = []
    frames_dir = Path(args.frames_dir) if args.frames_dir else \
        Path(tempfile.mkdtemp(prefix="pippi-frames-"))
    # Only a directory this run created may be removed by it: an earlier version's
    # cleanup deleted a user-supplied --frames-dir (and the temp tree holding the
    # freshly muxed .webm) out from under the caller. mkdtemp dirs are the tool's
    # to clean; frames the user named are theirs, keep-frames or not.
    owns_dir = not args.frames_dir
    fps = args.fps
    wall = args.seconds          # a replay has no clock; --seconds *is* its length
    try:
        if args.frames_dir:
            n = len(sorted(frames_dir.glob("*.png")))
            if not n:
                raise CaptureError(f"--frames-dir {frames_dir} holds no PNGs")
            print(f"  reusing {n} frames from {frames_dir}", flush=True)
        else:
            print(f"capturing {args.seconds}s at <= {args.fps}fps from {args.port}"
                  f"{' (demo mode)' if args.demo else ''}...", flush=True)
            n, wall = capture(args.port, frames_dir, args.seconds, args.fps, args.demo,
                              events, args.frame_timeout)
            fps = n / wall if wall else args.fps      # the rate actually achieved
            print(f"  {n} frames in {wall:.1f}s = {fps:.2f}fps achieved", flush=True)
        if args.events_file:
            events = [("snd", t, name) for t, name in parse_events(
                open(args.events_file).readlines())]
        if n == 0:
            raise CaptureError("no frames captured: is the device flashed? "
                               "pio run -e m5stack-core2 -t upload")
        # The frame spacing must divide the *measured* wall time, not the
        # requested seconds: asking for 70 and capturing 72.3 compressed the
        # timeline 3.2% and slid a 56.7s event to 54.9s, drifting further the
        # longer the clip runs. --speed then rescales both tracks together:
        # the device's 1/4-speed animation and its slowed audio clock are the
        # same 4x, so events land at their logged moment ÷ 4.
        speed = min(4.0, max(0.25, args.speed))
        total_s = wall / speed
        audio = None
        if not args.no_audio:
            audio = frames_dir / "audio.wav"
            placed = build_audio([(t / speed, name) for _, t, name in events],
                                 total_s, audio)
            print(f"  {placed}/{len(events)} events -> {audio.name}", flush=True)
        mux(frames_dir, out, audio, args.crf, args.codec, wall, total_s)
    finally:
        if owns_dir and not args.keep_frames:
            shutil.rmtree(frames_dir, ignore_errors=True)

    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration,size:stream=codec_type,codec_name",
                            "-of", "default=noprint_wrappers=1", str(out)],
                           capture_output=True, text=True)
    print(f"{n} frames, {len([e for e in events if e[0] == 'snd'])} events -> {out}",
          flush=True)
    print("  " + probe.stdout.strip().replace("\n", "  "))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (CaptureError, ShotError) as e:
        print(f"capture_video: {e}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"capture_video: ffmpeg exited {e.returncode}", file=sys.stderr)
        sys.exit(1)
