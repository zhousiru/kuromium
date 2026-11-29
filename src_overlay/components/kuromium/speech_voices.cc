// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/speech_voices.h"

#include "base/strings/string_util.h"
#include "components/kuromium/windows_catalog.h"

namespace kuromium {

namespace {

std::string PrimaryLang(std::string_view languages) {
  size_t comma = languages.find(',');
  std::string_view first =
      (comma == std::string_view::npos) ? languages : languages.substr(0, comma);
  while (!first.empty() && first.front() == ' ') first.remove_prefix(1);
  while (!first.empty() && first.back() == ' ') first.remove_suffix(1);
  return first.empty() ? std::string("en-US") : std::string(first);
}

}  // namespace

std::vector<VoiceSpec> GetVoicesForPersona(const KuromiumPersona& persona) {
  const std::string primary = PrimaryLang(persona.Languages());
  const std::string low = base::ToLowerASCII(primary);
  const bool is_mac = (persona.OsFamily() == "macOS");

  std::vector<VoiceSpec> voices;
  if (is_mac) {
    if (base::StartsWith(low, "ja")) {
      voices.push_back({"Kyoko", "ja-JP", true, true});
      voices.push_back({"Otoya", "ja-JP", true, false});
    } else if (base::StartsWith(low, "zh-tw") || base::StartsWith(low, "zh-hk")) {
      voices.push_back({"Meijia", "zh-TW", true, true});
    } else if (base::StartsWith(low, "zh")) {
      voices.push_back({"Tingting", "zh-CN", true, true});
    } else if (base::StartsWith(low, "de")) {
      voices.push_back({"Anna", "de-DE", true, true});
    } else if (base::StartsWith(low, "fr")) {
      voices.push_back({"Thomas", "fr-FR", true, true});
      voices.push_back({"Amelie", "fr-CA", true, false});
    } else if (base::StartsWith(low, "es")) {
      voices.push_back({"Monica", "es-ES", true, true});
      voices.push_back({"Paulina", "es-MX", true, false});
    } else if (base::StartsWith(low, "ko")) {
      voices.push_back({"Yuna", "ko-KR", true, true});
    } else if (base::StartsWith(low, "pt")) {
      voices.push_back({"Luciana", "pt-BR", true, true});
    } else if (base::StartsWith(low, "ru")) {
      voices.push_back({"Milena", "ru-RU", true, true});
    } else if (base::StartsWith(low, "it")) {
      voices.push_back({"Alice", "it-IT", true, true});
    } else if (base::StartsWith(low, "nl")) {
      voices.push_back({"Xander", "nl-NL", true, true});
    }
    const bool en_default = voices.empty();
    const bool uk_default = en_default && low == "en-gb";
    voices.push_back({"Samantha", "en-US", true, en_default && !uk_default});
    voices.push_back({"Alex", "en-US", true, false});
    voices.push_back({"Daniel", "en-GB", true, uk_default});
    voices.push_back({"Karen", "en-AU", true, false});
    voices.push_back({"Moira", "en-IE", true, false});
    return voices;
  }

  // Windows: Narrator appendix A voices of the OS display language (not of
  // navigator.languages) + the 19 Google network voices (windows_catalog.cc).
  for (const auto& v : WindowsFullVoices(persona)) {
    voices.push_back({v.name, v.lang, v.local_service, v.is_default});
  }
  return voices;
}

std::vector<VoiceSpec> GetInitialVoicesForPersona(const KuromiumPersona& persona) {
  if (persona.OsFamily() != "Windows") {
    return GetVoicesForPersona(persona);
  }
  std::vector<VoiceSpec> voices;
  for (const auto& v : WindowsInitialVoices(persona)) {
    voices.push_back({v.name, v.lang, v.local_service, v.is_default});
  }
  return voices;
}

int LocalVoicesDelayMs(const KuromiumPersona& persona) {
  return 4 + static_cast<int>((persona.seed >> 17) % 3ULL);
}

}  // namespace kuromium
