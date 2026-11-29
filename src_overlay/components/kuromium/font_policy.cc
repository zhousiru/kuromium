// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/font_policy.h"

#include <array>
#include <string>
#include <utility>

#include "base/strings/string_util.h"
#include "components/kuromium/windows_catalog.h"

namespace kuromium {

namespace {

#include "components/kuromium/font_compat_table.inc"

constexpr std::array<std::string_view, 8> kMacOnlyFontPrefixes = {{
    "sf pro", "sf mono", "helvetica neue", "apple color emoji", "avenir",
    "menlo", "monaco", "lucida grande",
}};
constexpr std::array<std::string_view, 8> kWindowsOnlyFontPrefixes = {{
    "segoe ui", "calibri", "cambria", "consolas", "candara", "corbel",
    "constantia", "ms gothic",
}};
constexpr std::array<std::string_view, 22> kLinuxOnlyFontPrefixes = {{
    "dejavu", "ubuntu", "cantarell", "droid sans", "droid serif", "freesans",
    "freeserif", "freemono", "liberation", "carlito", "caladea", "nimbus",
    "urw ", "c059", "d050000l", "p052", "z003", "standard symbols ps",
    "arimo", "tinos", "cousine", "noto",
}};

bool MatchesAnyPrefix(std::string_view lower_family, const auto& prefixes) {
  for (std::string_view prefix : prefixes) {
    if (lower_family.rfind(prefix, 0) == 0) {
      return true;
    }
  }
  return false;
}

bool IsGenericOrInternal(std::string_view lower) {
  return lower == "serif" || lower == "sans-serif" || lower == "monospace" ||
         lower == "cursive" || lower == "fantasy" || lower == "system-ui" ||
         lower == "emoji" || lower == "math" || lower == "fangsong" ||
         lower.rfind("-webkit-", 0) == 0 || lower.rfind("ui-", 0) == 0;
}

// "Arial Bold" / "Arial-BoldMT" / "ArialMT" -> ("Arial", " Bold").
std::string StripStyle(std::string_view unique_name, std::string* style) {
  static constexpr std::string_view kStyles[] = {
      " Bold Italic", " Italic", " Bold", " Regular", " Light", " Semibold",
      " Semilight", " Black", "-BoldItalicMT", "-ItalicMT", "-BoldMT", "MT",
      "PSMT", "-Bold", "-Italic", "-Regular",
  };
  std::string name(unique_name);
  for (std::string_view s : kStyles) {
    if (name.size() > s.size() &&
        base::EndsWith(name, s, base::CompareCase::INSENSITIVE_ASCII)) {
      if (style) {
        std::string st(s);
        if (st.find("Bold") != std::string::npos && st.find("Italic") != std::string::npos) {
          st = " Bold Italic";
        } else if (st.find("Bold") != std::string::npos) {
          st = " Bold";
        } else if (st.find("Italic") != std::string::npos) {
          st = " Italic";
        } else if (st == "MT" || st == "PSMT" || st == "-Regular") {
          st = " Regular";
        }
        *style = st;
      }
      name.resize(name.size() - s.size());
      break;
    }
  }
  // PostScript names drop spaces ("TimesNewRoman"): not reconstructed here.
  return name;
}

std::string CompatTarget(std::string_view family) {
  for (const auto& [win, target] : kCompatAliases) {
    if (base::EqualsCaseInsensitiveASCII(win, family)) {
      return std::string(target);
    }
  }
  return std::string();
}

}  // namespace

bool IsFontFamilyAllowed(std::string_view family,
                         const KuromiumPersona& persona) {
  if (!persona.enabled || family.empty()) {
    return true;
  }
  const std::string lower = base::ToLowerASCII(family);
  if (IsGenericOrInternal(lower)) {
    return true;
  }
  const std::string_view os = persona.OsFamily();
  if (os == "Windows") {
    // exactly the persona's Windows install (base + Office if
    // installed + FOD of the display language); in compat mode only families
    // with a bundled substitute can exist at all.
    std::string fam(family);
    if (!IsWindowsFontPresent(fam, persona)) {
      // local() unique names carry the style ("Arial Bold", "Arial-BoldMT").
      fam = StripStyle(family, nullptr);
      if (fam == family || !IsWindowsFontPresent(fam, persona)) {
        return false;
      }
    }
    return persona.font_mode_real || !CompatTarget(fam).empty();
  }
  if (os == "macOS") {
    if (MatchesAnyPrefix(lower, kLinuxOnlyFontPrefixes)) return false;
    if (MatchesAnyPrefix(lower, kWindowsOnlyFontPrefixes)) return false;
    return true;
  }
  if (MatchesAnyPrefix(lower, kMacOnlyFontPrefixes)) return false;
  return true;
}

std::vector<std::string> MapLocalFontUniqueNameCandidates(
    std::string_view unique_name,
    const KuromiumPersona& persona) {
  if (!persona.enabled || unique_name.empty() || !persona.IsWindows() ||
      persona.font_mode_real) {
    // Real mode: fontconfig carries the real full/PostScript names.
    return {};
  }
  std::string style;
  std::string family = StripStyle(unique_name, &style);
  if (!IsWindowsFontPresent(family, persona)) {
    family = std::string(unique_name);
    style.clear();
    if (!IsWindowsFontPresent(family, persona)) {
      return {};
    }
  }
  std::string target = CompatTarget(family);
  if (target.empty()) {
    return {};
  }
  if (style.empty() || style == " Regular") {
    // Regular faces are named either "<Family>" or "<Family> Regular" (or
    // "Roman" for URW) depending on the font.
    return {target, target + " Regular", target + " Roman", target + " Book"};
  }
  return {target + style};
}

std::string MapLocalFontUniqueName(std::string_view unique_name,
                                   const KuromiumPersona& persona) {
  auto c = MapLocalFontUniqueNameCandidates(unique_name, persona);
  return c.empty() ? std::string() : c.front();
}

}  // namespace kuromium
