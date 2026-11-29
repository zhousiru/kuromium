// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/speech_voices.h"

#include "base/strings/string_util.h"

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

  // Windows / Chrome desktop TTS pack: local OS voice(s) matching primary
  // language first, followed by standard English & Google network voices.
  if (base::StartsWith(low, "ja")) {
    voices.push_back({"Microsoft Haruka - Japanese (Japan)", "ja-JP", true, true});
    voices.push_back({"Microsoft Ayumi - Japanese (Japan)", "ja-JP", true, false});
    voices.push_back({"Microsoft Ichiro - Japanese (Japan)", "ja-JP", true, false});
    voices.push_back({"Google 日本語", "ja-JP", false, false});
  } else if (base::StartsWith(low, "zh-tw") || base::StartsWith(low, "zh-hk")) {
    voices.push_back({"Microsoft Hanhan - Chinese (Traditional, Taiwan)", "zh-TW", true, true});
    voices.push_back({"Microsoft Zhiwei - Chinese (Traditional, Taiwan)", "zh-TW", true, false});
    voices.push_back({"Google 國語（臺灣）", "zh-TW", false, false});
  } else if (base::StartsWith(low, "zh")) {
    voices.push_back({"Microsoft Huihui - Chinese (Simplified, PRC)", "zh-CN", true, true});
    voices.push_back({"Microsoft Kangkang - Chinese (Simplified, PRC)", "zh-CN", true, false});
    voices.push_back({"Microsoft Yaoyao - Chinese (Simplified, PRC)", "zh-CN", true, false});
    voices.push_back({"Google 普通话（中国大陆）", "zh-CN", false, false});
  } else if (base::StartsWith(low, "de")) {
    voices.push_back({"Microsoft Hedda - German (Germany)", "de-DE", true, true});
    voices.push_back({"Microsoft Katja - German (Germany)", "de-DE", true, false});
    voices.push_back({"Google Deutsch", "de-DE", false, false});
  } else if (base::StartsWith(low, "fr")) {
    voices.push_back({"Microsoft Hortense - French (France)", "fr-FR", true, true});
    voices.push_back({"Microsoft Julie - French (France)", "fr-FR", true, false});
    voices.push_back({"Google français", "fr-FR", false, false});
  } else if (base::StartsWith(low, "es")) {
    voices.push_back({"Microsoft Helena - Spanish (Spain)", "es-ES", true, true});
    voices.push_back({"Microsoft Laura - Spanish (Spain)", "es-ES", true, false});
    voices.push_back({"Google español", "es-ES", false, false});
  } else if (base::StartsWith(low, "ko")) {
    voices.push_back({"Microsoft Heami - Korean (Korean)", "ko-KR", true, true});
    voices.push_back({"Google 한국의", "ko-KR", false, false});
  } else if (base::StartsWith(low, "pt")) {
    voices.push_back({"Microsoft Maria - Portuguese (Brazil)", "pt-BR", true, true});
    voices.push_back({"Google português do Brasil", "pt-BR", false, false});
  } else if (base::StartsWith(low, "ru")) {
    voices.push_back({"Microsoft Irina - Russian (Russia)", "ru-RU", true, true});
    voices.push_back({"Microsoft Pavel - Russian (Russia)", "ru-RU", true, false});
    voices.push_back({"Google русский", "ru-RU", false, false});
  } else if (base::StartsWith(low, "it")) {
    voices.push_back({"Microsoft Elsa - Italian (Italy)", "it-IT", true, true});
    voices.push_back({"Google italiano", "it-IT", false, false});
  } else if (base::StartsWith(low, "nl")) {
    voices.push_back({"Microsoft Frank - Dutch (Netherlands)", "nl-NL", true, true});
    voices.push_back({"Google Nederlands", "nl-NL", false, false});
  }

  const bool en_default = voices.empty();
  const bool uk_default = en_default && low == "en-gb";
  if (uk_default) {
    voices.push_back({"Microsoft Hazel - English (United Kingdom)", "en-GB", true, true});
    voices.push_back({"Microsoft George - English (United Kingdom)", "en-GB", true, false});
  }
  voices.push_back({"Microsoft David - English (United States)", "en-US", true, en_default && !uk_default});
  voices.push_back({"Microsoft Mark - English (United States)", "en-US", true, false});
  voices.push_back({"Microsoft Zira - English (United States)", "en-US", true, false});
  voices.push_back({"Google US English", "en-US", false, false});
  voices.push_back({"Google UK English Female", "en-GB", false, false});
  voices.push_back({"Google UK English Male", "en-GB", false, false});
  return voices;
}

}  // namespace kuromium
