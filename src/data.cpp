// The home screen's state, instantiated exactly once.
//
// data.h declares these `extern`. They used to be `static`, which handed every
// translation unit including data.h a private copy: the serial `cmd:demo`
// handler (xfer.cpp) toggled xfer.o's `_demoMode` and answered `ok:true` while
// main.o -- the file that actually rotates the scenes and voices the entry
// cues -- kept playing asleep. A 90s capture logged 0 events behind an ack
// that swore the tour was running. One definition, one truth.
#include "data.h"

uint32_t _lastLiveMs    = 0;
uint32_t _lastBtByteMs  = 0;
bool     _demoMode      = false;
uint8_t  _demoIdx       = 0;
uint32_t _demoNext      = 0;
uint32_t _demoAnswerAt  = 0;
