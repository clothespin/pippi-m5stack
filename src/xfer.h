#pragma once
#include <Arduino.h>
#include <LittleFS.h>
#include "ble_bridge.h"
#include <mbedtls/base64.h>
#include <ArduinoJson.h>

static File     _xFile;
static uint32_t _xExpected = 0, _xWritten = 0;
static char     _xCharName[24] = "";
static bool     _xActive = false;
static uint32_t _xTotal = 0, _xTotalWritten = 0;

// Ack goes to both streams — we don't track which one delivered the command,
// and writes to a clientless SerialBT just drop. The bridge listens on
// whichever port it opened.
static void _xAck(const char* what, bool ok, uint32_t n = 0) {
  char b[64];
  int len = snprintf(b, sizeof(b), "{\"ack\":\"%s\",\"ok\":%s,\"n\":%lu}\n", what, ok?"true":"false", (unsigned long)n);
  Serial.write(b, len);
  bleWrite((const uint8_t*)b, len);
}

static uint32_t _xWipeDir(const char* dir) {
  File d = LittleFS.open(dir);
  if (!d || !d.isDirectory()) { LittleFS.mkdir(dir); return 0; }
  uint32_t freed = 0;
  File f = d.openNextFile();
  while (f) {
    freed += f.size();
    char p[80];
    snprintf(p, sizeof(p), "%s/%s", dir, f.name());
    f.close();
    LittleFS.remove(p);
    f = d.openNextFile();
  }
  d.close();
  return freed;
}

// Only one character lives on the device at a time. Installing a new one
// under a different name would otherwise leave the old one's files eating
// space. Wipe everything under /characters/, return total bytes reclaimed.
static uint32_t _xWipeAllChars() {
  File root = LittleFS.open("/characters");
  if (!root || !root.isDirectory()) { LittleFS.mkdir("/characters"); return 0; }
  uint32_t freed = 0;
  File sub = root.openNextFile();
  while (sub) {
    if (sub.isDirectory()) {
      char p[64];
      snprintf(p, sizeof(p), "/characters/%s", sub.name());
      sub.close();
      freed += _xWipeDir(p);
      LittleFS.rmdir(p);
    } else {
      sub.close();
    }
    sub = root.openNextFile();
  }
  root.close();
  return freed;
}

// Called from data.h when incoming JSON has a "cmd" key. Returns true if
// it was a transfer command (caller should skip state-update parsing).
// Needs characterClose()/characterInit() declared before this include.
void characterClose();
bool characterInit(const char* name);
void petNameSet(const char* name);
const char* petName();
void ownerSet(const char* name);
const char* ownerName();
// Defined inline in data.h, which is what includes this header. Declared here so
// `cmd:demo` can reach them; the inline specifier has to match the definitions.
inline bool dataDemo();
inline void dataSetDemo(bool on);
#include "stats.h"
#include "version.h"
#include <M5Unified.h>
#include "capture.h"
#include "sounds.h"   // enum Snd and playSound() for `cmd:snd`

inline bool xferCommand(JsonDocument& doc) {
  const char* cmd = doc["cmd"];
  if (!cmd) return false;

  if (strcmp(cmd, "name") == 0) {
    const char* n = doc["name"];
    if (n) petNameSet(n);
    _xAck("name", n != nullptr);
    return true;
  }

  if (strcmp(cmd, "species") == 0) {
    extern bool pippiMode, gifAvailable;
    extern void pippiSetSpeciesIdx(uint8_t);
    uint8_t idx = doc["idx"] | 0xFF;
    speciesIdxSave(idx);
    pippiMode = !(gifAvailable && idx == 0xFF);
    if (pippiMode) pippiSetSpeciesIdx(idx);
    _xAck("species", true);
    return true;
  }

  if (strcmp(cmd, "unpair") == 0) {
    bleClearBonds();
    _xAck("unpair", true);
    return true;
  }

  if (strcmp(cmd, "owner") == 0) {
    const char* n = doc["name"];
    if (n) ownerSet(n);
    _xAck("owner", n != nullptr);
    return true;
  }

  if (strcmp(cmd, "demo") == 0) {
    // Toggles like the menu's Demo item unless `on` says otherwise, and reports the
    // state it ended in through `n` so a test script can confirm instead of assume.
    // `is<bool>()`, not `| 0u`/`| (uint32_t)`: ArduinoJson coerces a JSON number
    // only to its own type, and BOTH integer reads of a JSON *bool* return 0 --
    // measured: `{"on":true}` answered `n:0` under each spelling. The old line
    // silently took the toggle branch, so an already-running tour was turned OFF
    // behind a lying `ok:true`, muting a whole capture. `captured()` separates
    // "absent -> toggle" from "present -> obey", whatever the JSON type.
    const bool on = doc["on"].is<bool>() ? (bool)doc["on"]
                                         : !dataDemo();
    dataSetDemo(on);
    _xAck("demo", true, on ? 1 : 0);
    return true;
  }

  if (strcmp(cmd, "baud") == 0) {
    // The console line's rate, for the shot readback: the panel hands over a
    // frame in ~118ms, but 153,600 raw bytes -- or ~25KB run-length coded,
    // then hex -- crawl at 115200 (11.5KB/s), which is where the measured
    // 2-4s per frame lives. The Core2's USB-UART bridge is a CP2104, good to
    // 2M; the ESP32 re-tunes UART0 with a second begin(), keeping the config.
    // The ack goes out at the OLD rate and `n` names the one about to take
    // over, then a short drain lets the line go idle before the switch -- the
    // bytes already in the host's queue arrive normally. 115200 returns on
    // every boot, so a forgotten 2M is not sticky.
    static const uint32_t kRates[] = {115200, 230400, 460800, 921600, 1000000, 2000000};
    const uint32_t want = doc["rate"] | 0u;
    int hit = -1;
    for (int i = 0; i < (int)(sizeof(kRates) / sizeof(kRates[0])); i++)
      if (kRates[i] == want) { hit = i; break; }
    if (hit < 0) { _xAck("baud", false); return true; }
    _xAck("baud", true, want);
    Serial.flush();
    delay(20);              // the ack's last byte, then the line re-tunes
    Serial.begin(want);     // re-begins UART0 at the new rate
    return true;
  }

  if (strcmp(cmd, "status") == 0) {
    // Dump everything the info screens show. Manual printf rather than
    // ArduinoJson serialize — less heap churn, and the shape is fixed.
    int vBat = (int)M5.Power.getBatteryVoltage();
    int iBat = (int)M5.Power.getBatteryCurrent();
    int vBus = M5.Power.getVBUSVoltage();
    if (vBus < 0) vBus = 0;
    int pct = (vBat - 3200) / 10;
    if (pct < 0) pct = 0; if (pct > 100) pct = 100;
    char b[384];
    int len = snprintf(b, sizeof(b),
      "{\"ack\":\"status\",\"ok\":true,\"n\":0,\"data\":{"
      "\"name\":\"%s\",\"owner\":\"%s\",\"sec\":%s,\"version\":\"%s\",\"build\":\"%s\","
      "\"bat\":{\"pct\":%d,\"mV\":%d,\"mA\":%d,\"usb\":%s},"
      "\"sys\":{\"up\":%lu,\"heap\":%u,\"fsFree\":%lu,\"fsTotal\":%lu},"
      "\"stats\":{\"appr\":%u,\"deny\":%u,\"vel\":%u,\"nap\":%lu,\"lvl\":%u}"
      "}}\n",
      petName(), ownerName(), bleSecure() ? "true" : "false",
      PIPPI_VERSION, PIPPI_VERSION_BUILD,
      pct, vBat, iBat, (vBus > 4000) ? "true" : "false",
      millis() / 1000, ESP.getFreeHeap(),
      (unsigned long)(LittleFS.totalBytes() - LittleFS.usedBytes()),
      (unsigned long)LittleFS.totalBytes(),
      stats().approvals, stats().denials, statsMedianVelocity(),
      (unsigned long)stats().napSeconds, stats().level
    );
    Serial.write(b, len);
    bleWrite((const uint8_t*)b, len);
    return true;
  }

  if (strcmp(cmd, "snd") == 0) {
    // Fire one event sound by name, so "did the speaker actually make a noise?"
    // is a question a person can answer at the desk and a script can put a
    // timestamp against -- the `[snd] play` log line proves playSound() was
    // reached, which is not the same claim. Names are the enum Snd order, the
    // same list sounds.h and prep_sounds.py must agree on; an unknown name acks
    // ok:false rather than silently playing nothing.
    const char* n = doc["name"];
    int id = -1;
    if (n) {
      static const char* names[] = {"prompt", "timeout", "approve", "deny",
                                    "move", "apply", "arm", "wipe"};
      for (int i = 0; i < (int)(sizeof(names) / sizeof(names[0])); i++)
        if (strcmp(n, names[i]) == 0) { id = i; break; }
    }
    if (id < 0) { _xAck("snd", false); return true; }
    playSound((Snd)id);
    _xAck("snd", true, id);
    return true;
  }

  if (strcmp(cmd, "shot") == 0) {
    // The ack comes first so the host can synchronise on it and then read
    // [shot] begin / d / end off the same line without guessing where the
    // frame starts. Blocking; see capture.h.
    _xAck("shot", true);
    const bool pat = (doc["pattern"] | 0) != 0;   // `| false` reads {"pattern":1} as false
    captureStream(pat, (doc["rows"] | 0) != 0);
    return true;
  }
  if (strcmp(cmd, "char_begin") == 0) {
    const char* name = doc["name"] | "pet";
    _xTotal = doc["total"] | 0;

    // Fit check: free space after wiping everything under /characters/.
    // Do the math before touching the filesystem so a failed check leaves
    // the current character intact.
    uint32_t free = LittleFS.totalBytes() - LittleFS.usedBytes();
    uint32_t reclaimable = 0;
    {
      File r = LittleFS.open("/characters");
      if (r && r.isDirectory()) {
        File s = r.openNextFile();
        while (s) {
          if (s.isDirectory()) {
            File f = s.openNextFile();
            while (f) { reclaimable += f.size(); f.close(); f = s.openNextFile(); }
          }
          s.close(); s = r.openNextFile();
        }
        r.close();
      }
    }
    // Headroom for LittleFS metadata overhead — it's not byte-for-byte.
    uint32_t available = free + reclaimable;
    if (_xTotal > 0 && _xTotal + 4096 > available) {
      char b[96];
      int len = snprintf(b, sizeof(b),
        "{\"ack\":\"char_begin\",\"ok\":false,\"n\":%lu,\"error\":\"need %luK, have %luK\"}\n",
        (unsigned long)available, (unsigned long)(_xTotal/1024), (unsigned long)(available/1024)
      );
      Serial.write(b, len);
      bleWrite((const uint8_t*)b, len);
      return true;
    }

    strncpy(_xCharName, name, sizeof(_xCharName)-1); _xCharName[sizeof(_xCharName)-1]=0;
    characterClose();
    _xWipeAllChars();
    char dir[48]; snprintf(dir, sizeof(dir), "/characters/%s", _xCharName);
    LittleFS.mkdir(dir);
    _xTotalWritten = 0;
    _xActive = true;
    _xAck("char_begin", true);
    return true;
  }

  if (!_xActive) return strcmp(cmd, "permission") != 0;  // permission cmd is not ours

  if (strcmp(cmd, "file") == 0) {
    const char* path = doc["path"];
    _xExpected = doc["size"] | 0;
    _xWritten = 0;
    if (!path) { _xAck("file", false); return true; }
    char full[80]; snprintf(full, sizeof(full), "/characters/%s/%s", _xCharName, path);
    _xFile = LittleFS.open(full, "w");
    _xAck("file", (bool)_xFile);
    return true;
  }

  if (strcmp(cmd, "chunk") == 0) {
    const char* b64 = doc["d"];
    if (!b64 || !_xFile) { _xAck("chunk", false); return true; }
    uint8_t buf[300];
    size_t outLen = 0;
    int rc = mbedtls_base64_decode(buf, sizeof(buf), &outLen,
                                   (const uint8_t*)b64, strlen(b64));
    if (rc != 0) { _xAck("chunk", false); return true; }
    _xFile.write(buf, outLen);
    _xWritten += outLen;
    _xTotalWritten += outLen;
    // Ack every chunk — LittleFS writes can block on flash erase and the
    // UART RX buffer is only ~256 bytes. Without this the sender overruns it.
    _xAck("chunk", true, _xWritten);
    return true;
  }

  if (strcmp(cmd, "file_end") == 0) {
    bool ok = _xFile && (_xWritten == _xExpected || _xExpected == 0);
    if (_xFile) _xFile.close();
    _xAck("file_end", ok, _xWritten);
    return true;
  }

  if (strcmp(cmd, "char_end") == 0) {
    _xActive = false;
    bool ok = characterInit(_xCharName);
    extern bool pippiMode, gifAvailable;
    if (ok) { pippiMode = false; gifAvailable = true; speciesIdxSave(0xFF); }
    _xAck("char_end", ok);
    return true;
  }

  return false;
}

inline bool xferActive() { return _xActive; }
inline uint32_t xferProgress() { return _xTotalWritten; }
inline uint32_t xferTotal() { return _xTotal; }
