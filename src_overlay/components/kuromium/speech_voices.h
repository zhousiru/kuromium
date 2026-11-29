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

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_SPEECH_VOICES_H_
