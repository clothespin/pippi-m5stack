# M5StickS3 Hardware Roadmap

> English translation of
> [`M5STICKS3_HARDWARE_ROADMAP_ORIGINAL.md`](M5STICKS3_HARDWARE_ROADMAP_ORIGINAL.md),
> which holds the original Chinese text unchanged. Same numbering and section
> order; every identifier, register address, pin number and threshold is
> verbatim from the source.

Unexploited or half-used on-board capabilities, ordered by value for effort.
On-board only — no Grove add-ons.

## IMU (BMI270 — accel in use; gyro / temp / interrupts idle)

### 1. Double-tap the case → P_HEART / feeding
- **Current state**: the BMI270 carries a tap interrupt of its own; today only
  an accel threshold is used, for shake.
- **Approach**: software path — two `|Δaccel|` pulses inside 50ms, spaced
  80–400ms apart, count as a double tap. Or configure the BMI270 INT1 pin for a
  hardware interrupt directly (requires going around M5Unified to reach the
  registers).
- **Trigger**: double tap while `DISP_NORMAL` → play the one-shot `P_HEART`
  animation + `statsOnFeed()`.
- **Conflict**: the thresholds have to be layered against shake (shake is
  sustained and large, tap is a single sharp spike).

### 2. Tilt to scroll the transcript
- **Current state**: the B key steps `msgScroll`. Awkward one-handed.
- **Approach**: in `DISP_NORMAL` and not `inPrompt`, pitch > +20° reads as
  "looking behind" → `scroll++`; < -20° → `scroll--`. Rate-limited to one notch
  per 600ms.
- **Risk**: shares accel with `clockUpdateOrient`, so the two need exclusivity
  (no scrolling while clocking).

### 3. Wrist-flick gesture for approval
- **Current state**: approve/deny demand a button press, which is awkward when
  a prompt pops up and your hands are full.
- **Approach**: during `inPrompt`, detect a >120° rotation about the Y axis
  within 250ms. Clockwise = approve, counter-clockwise = deny.
- **Risk**: a false touch is expensive (a permission granted by mistake). Needs
  a second "shake to confirm" gesture, or restrict to a one-way approve.
- **Suggestion**: build the one-way version first (one flick = approve once),
  deny stays on B.

### 4. Steps / activity
- **Current state**: the `fed` slot runs entirely on tokens.
- **Approach**: the BMI270 has a built-in step counter, but M5Unified 0.2.14
  does not expose it; use accel peak detection instead (1s window, zero
  crossing + peak > 1.3g counts as one step).
- **Hook**: every 100 steps = one feeding, so `fed` tracks physical activity
  too.
- **Storage**: the daily step total goes into NVS (same reset cycle as
  `tama.tokensToday`).

### 5. IMU temperature
- **Current state**: the DEVICE info page has no temperature row, and a comment
  still says "AXP192 die temp unavailable".
- **Approach**: a one-line `M5.Imu.getTemp()` call → add a "die temp" row to the
  DEVICE page.
- **Effort**: 5 minutes.

## Microphone (PDM, completely idle)

### 6. Ambient noise level
- **Approach**: `M5.Mic.begin()` + sampling on a 200ms period, compute RMS,
  normalize to 0–4 bars.
- **Placement**: a "noise" row + five-bar meter on the DEVICE info page, or a
  separate ENV info page.
- **Cost**: occupies an I2S channel, ~2KB DMA buffer.

### 7. Hand clap to wake the screen
- **Approach**: while the screen is in its breath (dimmed) state, keep sampling
  at a low rate and look for a narrow impact spike (< 30ms rise, > 12dB jump),
  two claps 100–500ms apart.
- **Value**: hands-free wake, in keeping with "the pet reacts to you".
- **Cost**: the breath state already loops every 100ms; polling the mic adds
  current draw, so standby power needs measuring.

### 8. Loud laughter / shouting → P_HEART
- **Approach**: RMS above threshold for 1.5s continuous → play the heart
  animation + one short chirp.
- **Hook**: can count toward `fed` ("it likes a lively room").

## IR LED (GPIO 9 / RMT — the only idle light emitter, invisible to the eye)

### 9. Debug / discreet attention signal
- **Approach**: flash hard at the ceiling during `P_ATTENTION`. A phone camera
  will show it.
- **Value**: low, mainly for developers to watch timing. Optional.

### 10. NEC/RC5 remote-control protocol
- **Approach**: add a "toaster mode" entry to the menu that sends a TV
  power-off code on a key press.
- **Value**: easter-egg tier, weakly tied to pippi's tone. Skip by default.

## WiFi (built into the ESP32-S3, never enabled)

### 11. NTP self-synchronization
- **Current state**: the RTC must have time pushed to it by the desktop bridge;
  away from a desk the clock face is wrong.
- **Approach**: after associating, `configTime()` + pool.ntp.org, re-synced
  every 6 hours.
- **Depends on**: an SSID/password entry path.

### 12. OTA upgrade
- **Approach**: `ArduinoOTA.begin()`, long-press B to enter OTA mode, show the
  IP on screen.
- **Value**: a step change in developer experience — reflashing without
  unplugging.
- **Depends on**: WiFi credentials as well.

### 13. Credential delivery protocol
- **Current state**: the bottleneck blocking #11 / #12.
- **Option A (recommended)**: BLE is already authenticated, so add a `wifi_set`
  command that writes to NVS over NUS. The desktop side gains a "Configure
  WiFi" button.
- **Option B**: at boot, long-press B to open a SoftAP captive portal and
  configure from a browser. Needs a mini HTTP server: +100KB of flash.
- **Option C**: SmartConfig (an ESPTouch app on the phone) — the worst user
  experience.
- **Suggestion**: A, the cleanest; implement the protocol and 11/12 land on
  their own.

## USB (CDC can already be read in the reverse direction)

### 14. Desktop-side USB-preferred channel
- **Current state**: the firmware already reads USB CDC JSON through
  `_usbLine.feed(Serial, out)` and shares the parse path with BLE RX.
- **Approach**: when the desktop bridge sees a USB CDC port for the same
  device, it prefers USB, keeping BLE for pairing and as the wireless fallback.
- **Value**: lower latency and steadier during development and when the device
  sits at a fixed spot on the desk; state can still be injected when BLE is
  disconnected or unpaired.

## Power/UI

### 15. Charging progress animation
- **Current state**: the DEVICE page has a numeric percentage, but the main
  screen gives no visual hint.
- **Approach**: while charging over USB, draw a 16×6 battery glyph at the top of
  the main screen, filled from `M5.Power.getBatteryLevel()`, animated at 1 Hz.
- **Value**: from across the desk, at a glance, whether it is done charging.

### 16. Full-charge notification
- **Approach**: on the charging → full transition, `beep(1800, 60)` + a
  one-shot `P_HEART`.
- **Cost**: one line of `if`, free to add.

---

## Suggested landing order

1. **No-dependency items first (one evening each)**: #5 IMU temperature, #14
   USB reverse channel, #15/#16 charging UI, #1 double tap, #2 tilt scroll.
2. **Then anything needing a protocol change**: #13 WiFi credential delivery,
   then #11 NTP and #12 OTA.
3. **Easter eggs / optional**: #7 clap wake, #8 laughter feedback, #9 IR flash,
   #10 IR remote, #3 wrist-flick approval (decide after the false-positive risk
   is assessed).
4. **Only if measurement justifies it**: #4 steps/activity (needs an assessment
   of what accel peak detection costs in power).

---

## Reference

- M5StickS3 pins: `IR_TX=GPIO9`, `MIC_DATA=GPIO34`, `MIC_CLK=GPIO0`, IMU on
  `I2C0`
- BMI270 datasheet: the double-tap / single-tap / activity-detection registers
  are at `0x55`–`0x5F`
- M5Unified API: `M5.Imu.getTemp()`, `M5.Mic.record()`,
  `M5.Power.getBatteryLevel()`
