// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/font_policy.h"

#include <array>
#include <string>

#include "base/strings/string_util.h"
#include "components/kuromium/noise.h"

namespace kuromium {

namespace {

// Optional Windows Office/Creative/Dev font families toggled per seed (like real
// Windows 11 installs that may or may not have Office / Dev font packs), giving
// each cold-start identity a distinct, realistic font fingerprint subset.
constexpr std::string_view kOptionalWindowsFonts[] = {
    "bookman old style",
    "century",
    "century gothic",
    "century schoolbook",
    "garamond",
    "gill sans mt",
    "haettenschweiler",
    "lucida bright",
    "lucida calligraphy",
    "lucida fax",
    "lucida handwriting",
    "ms reference sans serif",
    "mt extra",
    "wingdings 2",
    "wingdings 3",
    "cascadia code",
    "cascadia mono",
    "rockwell",
};

constexpr std::array<std::string_view, 29> kLinuxOnlyFontPrefixes = {{
    "dejavu",
    "ubuntu",
    "cantarell",
    "droid sans",
    "droid serif",
    "freesans",
    "freeserif",
    "freemono",
    "liberation",
    "carlito",
    "caladea",
    "nimbus",
    "urw ",
    "c059",
    "d050000l",
    "p052",
    "z003",
    "standard symbols ps",
    "bitstream vera",
    "arimo",
    "tinos",
    "cousine",
    "gelasio",
    "selawik",
    "noto sans",
    "noto serif",
    "noto mono",
    "noto color emoji",
    "wenquanyi",
}};

constexpr std::array<std::string_view, 8> kMacOnlyFontPrefixes = {{
    "sf pro",
    "sf mono",
    "helvetica neue",
    "apple color emoji",
    "avenir",
    "menlo",
    "monaco",
    "lucida grande",
}};

constexpr std::array<std::string_view, 8> kWindowsOnlyFontPrefixes = {{
    "segoe ui",
    "calibri",
    "cambria",
    "consolas",
    "candara",
    "corbel",
    "constantia",
    "ms gothic",
}};

bool MatchesAnyPrefix(std::string_view lower_family,
                      const auto& prefixes) {
  for (std::string_view prefix : prefixes) {
    if (lower_family.rfind(prefix, 0) == 0) {
      return true;
    }
  }
  return false;
}

}  // namespace

bool IsFontFamilyAllowed(std::string_view family,
                         const KuromiumPersona& persona) {
  if (!persona.enabled || family.empty()) {
    return true;
  }
  const std::string lower = base::ToLowerASCII(family);
  const std::string_view os = persona.OsFamily();

  if (os == "Windows") {
    if (MatchesAnyPrefix(lower, kLinuxOnlyFontPrefixes)) return false;
    if (MatchesAnyPrefix(lower, kMacOnlyFontPrefixes)) return false;
    // Per-seed realistic subset gating for optional Office/Dev font packs.
    for (size_t i = 0; i < std::size(kOptionalWindowsFonts); ++i) {
      if (lower == kOptionalWindowsFonts[i]) {
        return ((Mix64(persona.seed ^ (0xF017ULL + i)) & 1ULL) == 0);
      }
    }
    return true;
  }
  if (os == "macOS") {
    if (MatchesAnyPrefix(lower, kLinuxOnlyFontPrefixes)) return false;
    if (MatchesAnyPrefix(lower, kWindowsOnlyFontPrefixes)) return false;
    return true;
  }
  return true;
}

std::string MapLocalFontUniqueName(std::string_view unique_name,
                                   const KuromiumPersona& persona) {
  if (!persona.enabled || unique_name.empty() || persona.OsFamily() == "Linux") {
    return std::string();
  }
  const std::string lower = base::ToLowerASCII(unique_name);
  struct Entry {
    std::string_view alias;
    std::string_view target;
  };
  static constexpr Entry kMap[] = {
      {"arial", "Liberation Sans"},
      {"arial regular", "Liberation Sans"},
      {"arialmt", "Liberation Sans"},
      {"arial bold", "Liberation Sans Bold"},
      {"arial italic", "Liberation Sans Italic"},
      {"arial black", "Liberation Sans Bold"},
      {"arial narrow", "Nimbus Sans Narrow Regular"},
      {"helvetica", "Nimbus Sans Regular"},
      {"helvetica neue", "Nimbus Sans Regular"},
      {"calibri", "Carlito Regular"},
      {"calibri regular", "Carlito Regular"},
      {"calibri bold", "Carlito Bold"},
      {"calibri light", "Carlito Regular"},
      {"segoe ui", "Carlito Regular"},
      {"segoe ui variable", "Carlito Regular"},
      {"segoe ui semibold", "Carlito Bold"},
      {"segoe ui light", "Carlito Regular"},
      {"segoe ui historic", "Carlito Regular"},
      {"segoe ui symbol", "DejaVu Sans"},
      {"segoe ui emoji", "Noto Color Emoji"},
      {"segoe print", "P052 Italic"},
      {"segoe script", "P052 Italic"},
      {"segoe mdl2 assets", "Standard Symbols PS Regular"},
      {"segoe fluent icons", "Standard Symbols PS Regular"},
      {"hololens mdl2 assets", "Standard Symbols PS Regular"},
      {"apple color emoji", "Noto Color Emoji"},
      {"bahnschrift", "Nimbus Sans Narrow Regular"},
      {"candara", "Carlito Regular"},
      {"candara light", "Carlito Regular"},
      {"corbel", "Carlito Regular"},
      {"corbel light", "Carlito Regular"},
      {"ebrima", "DejaVu Sans"},
      {"gabriola", "P052 Italic"},
      {"gadugi", "DejaVu Sans"},
      {"ink free", "P052 Italic"},
      {"javanese text", "Caladea Regular"},
      {"leelawadee ui", "Carlito Regular"},
      {"malgun gothic", "DejaVu Sans"},
      {"marlett", "D050000L Regular"},
      {"microsoft himalaya", "Caladea Regular"},
      {"microsoft jhenghei", "DejaVu Sans"},
      {"microsoft jhenghei ui", "DejaVu Sans"},
      {"microsoft new tai lue", "DejaVu Sans"},
      {"microsoft phagspa", "DejaVu Sans"},
      {"microsoft sans serif", "Liberation Sans"},
      {"microsoft tai le", "DejaVu Sans"},
      {"microsoft yahei", "DejaVu Sans"},
      {"microsoft yahei ui", "DejaVu Sans"},
      {"microsoft yi baiti", "DejaVu Sans"},
      {"mingliu-extb", "DejaVu Serif"},
      {"pmingliu-extb", "DejaVu Serif"},
      {"mongolian baiti", "Caladea Regular"},
      {"ms gothic", "DejaVu Sans Mono"},
      {"ms pgothic", "DejaVu Sans"},
      {"ms ui gothic", "DejaVu Sans"},
      {"mv boli", "DejaVu Sans"},
      {"myanmar text", "DejaVu Sans"},
      {"nirmala ui", "Carlito Regular"},
      {"sans serif collection", "Carlito Regular"},
      {"simsun", "DejaVu Serif"},
      {"nsimsun", "DejaVu Serif"},
      {"simsun-extb", "DejaVu Serif"},
      {"sitka", "Caladea Regular"},
      {"sitka text", "Caladea Regular"},
      {"sitka small", "Caladea Regular"},
      {"sylfaen", "Caladea Regular"},
      {"symbol", "Standard Symbols PS Regular"},
      {"tahoma", "Liberation Sans"},
      {"verdana", "DejaVu Sans"},
      {"trebuchet ms", "Arimo Regular"},
      {"lucida sans unicode", "DejaVu Sans"},
      {"impact", "Nimbus Sans Narrow Bold"},
      {"comic sans ms", "DejaVu Sans"},
      {"franklin gothic medium", "Nimbus Sans Bold"},
      {"times new roman", "Liberation Serif"},
      {"timesnewromanpsmt", "Liberation Serif"},
      {"times", "Nimbus Roman Regular"},
      {"cambria", "Caladea Regular"},
      {"cambria math", "Caladea Regular"},
      {"constantia", "Caladea Regular"},
      {"georgia", "C059 Roman"},
      {"palatino linotype", "P052 Roman"},
      {"book antiqua", "P052 Roman"},
      {"garamond", "Nimbus Roman Regular"},
      {"courier new", "Liberation Mono"},
      {"consolas", "Cousine Regular"},
      {"cascadia code", "Cousine Regular"},
      {"cascadia mono", "Cousine Regular"},
      {"lucida console", "DejaVu Sans Mono"},
      {"webdings", "D050000L Regular"},
      {"wingdings", "D050000L Regular"},
      {"yu gothic", "DejaVu Sans"},
      {"yu gothic ui", "DejaVu Sans"},
  };
  for (const auto& entry : kMap) {
    if (lower == entry.alias) {
      return std::string(entry.target);
    }
  }
  return std::string();
}

}  // namespace kuromium
