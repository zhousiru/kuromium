// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_SPEECH_VOICES_H_
#define COMPONENTS_KUROMIUM_SPEECH_VOICES_H_

#include <string>
#include <vector>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace kuromium {

struct KUROMIUM_EXPORT VoiceSpec {
  std::string name;
  std::string lang;
  bool is_local_service;
  bool is_default;
};

// Returns an OS- and primary-language-authentic speechSynthesis voice list so
// GeoIP personas (e.g. ja-JP, de-DE, fr-FR) match their local OS TTS pack.
KUROMIUM_EXPORT std::vector<VoiceSpec> GetVoicesForPersona(
    const KuromiumPersona& persona);

// Windows Chrome first publishes only the Google network voices and fires a
// second voiceschanged once SAPI has enumerated the OS voices; this is that
// first list (the full list for non-Windows personas).
KUROMIUM_EXPORT std::vector<VoiceSpec> GetInitialVoicesForPersona(
    const KuromiumPersona& persona);
// Delay between the two lists: 4-6 ms, drawn per persona. The two-stage order
// is Chrome's rule (tts_win.cc); the range is a single-device estimate
// (one Windows 11 / Chrome 158 machine: 4-9 ms on a cold browser).
KUROMIUM_EXPORT int LocalVoicesDelayMs(const KuromiumPersona& persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_SPEECH_VOICES_H_
