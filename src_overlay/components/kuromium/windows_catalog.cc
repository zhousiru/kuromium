// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/windows_catalog.h"

#include <algorithm>
#include <array>
#include <cstring>

#include "base/containers/span.h"
#include "base/no_destructor.h"
#include "base/strings/string_util.h"

namespace kuromium {

namespace {

// ---------------------------------------------------------------------------
// Font layers. kBaseFonts / kOfficeFonts / kZhHansFodFonts are the complete
// fontconfig family-name sets (incl. localized names) of a real Windows 11
// 26200 install (base system, Microsoft Office, Chinese (Simplified)
// Supplemental FOD), scanned with fc-scan. Other FOD sets follow Microsoft's
// "Windows 11 font list" (Features on Demand section).
// ---------------------------------------------------------------------------
constexpr std::string_view kBaseFonts[] = {
    "Arial", "Arial Black", "Bahnschrift", "Calibri", "Calibri Light",
    "Cambria", "Cambria Math", "Candara", "Candara Light", "Cascadia Code",
    "Cascadia Mono", "Comic Sans MS", "Consolas", "Constantia", "Corbel",
    "Corbel Light", "Courier New", "Ebrima", "Franklin Gothic Medium",
    "Gabriola", "Gadugi", "Georgia", "Impact", "Ink Free", "Javanese Text",
    "Leelawadee UI", "Leelawadee UI Semilight", "Lucida Console",
    "Lucida Sans Unicode", "MS Gothic", "MS PGothic", "MS UI Gothic", "MV Boli",
    "Malgun Gothic", "Malgun Gothic Semilight", "Marlett", "Microsoft Himalaya",
    "Microsoft JhengHei", "Microsoft JhengHei Light", "Microsoft JhengHei UI",
    "Microsoft JhengHei UI Light", "Microsoft New Tai Lue", "Microsoft PhagsPa",
    "Microsoft Sans Serif", "Microsoft Tai Le", "Microsoft YaHei",
    "Microsoft YaHei Light", "Microsoft YaHei UI", "Microsoft YaHei UI Light",
    "Microsoft Yi Baiti", "MingLiU-ExtB", "MingLiU_HKSCS-ExtB",
    "MingLiU_MSCS-ExtB", "Mongolian Baiti", "Myanmar Text", "NSimSun",
    "Nirmala Text", "Nirmala Text Semilight", "Nirmala UI",
    "Nirmala UI Semilight", "PMingLiU-ExtB", "Palatino Linotype",
    "Sans Serif Collection", "Segoe Fluent Icons", "Segoe MDL2 Assets",
    "Segoe Print", "Segoe Script", "Segoe UI", "Segoe UI Black",
    "Segoe UI Emoji", "Segoe UI Historic", "Segoe UI Light",
    "Segoe UI Semibold", "Segoe UI Semilight", "Segoe UI Symbol",
    "Segoe UI Variable", "SimSun", "Sitka", "Sitka Text", "Sylfaen", "Symbol",
    "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana", "Webdings",
    "Wingdings", "Yu Gothic", "Yu Gothic Light", "Yu Gothic Medium",
    "Yu Gothic UI", "Yu Gothic UI Light", "Yu Gothic UI Semibold",
    "Yu Gothic UI Semilight", "宋体", "微軟正黑體", "微軟正黑體 Light", "微软雅黑",
    "微软雅黑 Light", "新宋体", "新細明體-ExtB", "游ゴシック", "游ゴシック Light", "游ゴシック Medium",
    "細明體-ExtB", "細明體_HKSCS-ExtB", "細明體_MSCS-ExtB", "맑은 고딕", "맑은 고딕 Semilight",
    "ＭＳ ゴシック", "ＭＳ Ｐゴシック",
};

constexpr std::string_view kOfficeFonts[] = {
    "Agency FB", "Algerian", "Arial Narrow", "Arial Rounded MT Bold",
    "Baskerville Old Face", "Bauhaus 93", "Bell MT", "Berlin Sans FB",
    "Berlin Sans FB Demi", "Bernard MT Condensed", "Blackadder ITC",
    "Bodoni MT", "Bodoni MT Black", "Bodoni MT Condensed",
    "Bodoni MT Poster Compressed", "Book Antiqua", "Bookman Old Style",
    "Bookshelf Symbol 7", "Bradley Hand ITC", "Britannic Bold", "Broadway",
    "Brush Script MT", "Californian FB", "Calisto MT", "Castellar", "Centaur",
    "Century", "Century Gothic", "Century Schoolbook", "Chiller", "Colonna MT",
    "Cooper Black", "Copperplate Gothic Bold", "Copperplate Gothic Light",
    "Curlz MT", "Dubai", "Dubai Light", "Dubai Medium", "Edwardian Script ITC",
    "Elephant", "Engravers MT", "Eras Bold ITC", "Eras Demi ITC",
    "Eras Light ITC", "Eras Medium ITC", "Felix Titling", "Footlight MT Light",
    "Forte", "Franklin Gothic Book", "Franklin Gothic Demi",
    "Franklin Gothic Demi Cond", "Franklin Gothic Heavy",
    "Franklin Gothic Medium Cond", "Freestyle Script", "French Script MT",
    "Garamond", "Gigi", "Gill Sans MT", "Gill Sans MT Condensed",
    "Gill Sans MT Ext Condensed Bold", "Gill Sans Ultra Bold",
    "Gill Sans Ultra Bold Condensed", "Gloucester MT Extra Condensed",
    "Goudy Old Style", "Goudy Stout", "Haettenschweiler", "Harlow Solid Italic",
    "Harrington", "High Tower Text", "Imprint MT Shadow", "Informal Roman",
    "Jokerman", "Juice ITC", "Kristen ITC", "Kunstler Script", "Leelawadee",
    "Lucida Bright", "Lucida Calligraphy", "Lucida Fax", "Lucida Handwriting",
    "Lucida Sans", "Lucida Sans Typewriter", "MS Outlook",
    "MS Reference Sans Serif", "MS Reference Specialty", "MT Extra", "Magneto",
    "Maiandra GD", "Matura MT Script Capitals", "Microsoft Uighur", "Mistral",
    "Modern No. 20", "Monotype Corsiva", "Niagara Engraved", "Niagara Solid",
    "OCR A Extended", "Old English Text MT", "Onyx", "Palace Script MT",
    "Papyrus", "Parchment", "Perpetua", "Perpetua Titling MT", "Playbill",
    "Poor Richard", "Pristina", "Rage Italic", "Ravie", "Rockwell",
    "Rockwell Condensed", "Rockwell Extra Bold", "Script MT Bold",
    "Showcard Gothic", "Snap ITC", "Stencil", "Tempus Sans ITC", "Tw Cen MT",
    "Tw Cen MT Condensed", "Tw Cen MT Condensed Extra Bold", "Viner Hand ITC",
    "Vivaldi", "Vladimir Script", "Wide Latin", "Wingdings 2", "Wingdings 3",
};

constexpr std::string_view kZhHansFodFonts[] = {
    "DengXian", "DengXian Light", "FangSong", "KaiTi", "Noto Sans SC",
    "Noto Serif SC", "SimHei", "SimSun-ExtB", "SimSun-ExtG", "仿宋", "楷体", "等线",
    "等线 Light", "黑体",
};


constexpr std::string_view kJaFodFonts[] = {
    "BIZ UDGothic", "BIZ UDPGothic", "BIZ UDMincho", "BIZ UDPMincho",
    "Meiryo", "Meiryo UI", "MS Mincho", "MS PMincho", "UD Digi Kyokasho N-B",
    "UD Digi Kyokasho N-R", "UD Digi Kyokasho NK-B", "UD Digi Kyokasho NK-R",
    "UD Digi Kyokasho NP-B", "UD Digi Kyokasho NP-R", "Yu Mincho",
    "Yu Mincho Demibold", "Yu Mincho Light", "Noto Sans JP", "Noto Serif JP",
    "\xE3\x83\xA1\xE3\x82\xA4\xE3\x83\xAA\xE3\x82\xAA",           // メイリオ
    "\xEF\xBC\xAD\xEF\xBC\xB3 \xE6\x98\x8E\xE6\x9C\x9D",           // ＭＳ 明朝
    "\xEF\xBC\xAD\xEF\xBC\xB3 \xEF\xBC\xB0\xE6\x98\x8E\xE6\x9C\x9D",  // ＭＳ Ｐ明朝
    "\xE6\xB8\xB8\xE6\x98\x8E\xE6\x9C\x9D",                       // 游明朝
};
constexpr std::string_view kKoFodFonts[] = {
    "Batang", "BatangChe", "Dotum", "DotumChe", "Gulim", "GulimChe",
    "Gungsuh", "GungsuhChe", "Noto Sans KR", "Noto Serif KR",
    "\xEB\xB0\x94\xED\x83\x95", "\xEB\x8F\x8B\xEC\x9B\x80",   // 바탕, 돋움
    "\xEA\xB5\xB4\xEB\xA6\xBC", "\xEA\xB6\x81\xEC\x84\x9C",   // 굴림, 궁서
};
constexpr std::string_view kZhHantFodFonts[] = {
    "DFKai-SB", "MingLiU", "MingLiU_HKSCS", "PMingLiU", "Noto Sans TC",
    "Noto Serif TC",
    "\xE6\xA8\x99\xE6\xA5\xB7\xE9\xAB\x94",                 // 標楷體
    "\xE7\xB4\xB0\xE6\x98\x8E\xE9\xAB\x94",                 // 細明體
    "\xE6\x96\xB0\xE7\xB4\xB0\xE6\x98\x8E\xE9\xAB\x94",     // 新細明體
};

// HKLM\...\FontSubstitutes + Chrome's Windows family adjustments: names
// that resolve to a core face on every Windows install.
constexpr std::pair<std::string_view, std::string_view> kFontSubstitutes[] = {
    {"Helvetica", "Arial"},
    {"Times", "Times New Roman"},
    {"Courier", "Courier New"},
    {"MS Sans Serif", "Microsoft Sans Serif"},
    {"MS Shell Dlg", "Microsoft Sans Serif"},
    {"MS Shell Dlg 2", "Tahoma"},
};

bool ContainsCaseInsensitive(base::span<const std::string_view> set,
                             std::string_view family) {
  for (std::string_view f : set) {
    if (base::EqualsCaseInsensitiveASCII(f, family)) {
      return true;
    }
  }
  return false;
}

std::string_view LowerLocale(const KuromiumPersona& p, std::string* storage) {
  *storage = base::ToLowerASCII(p.UiLocale());
  return *storage;
}

base::span<const std::string_view> FodForLocale(const KuromiumPersona& p) {
  std::string s;
  std::string_view loc = LowerLocale(p, &s);
  if (base::StartsWith(loc, "zh-tw") || base::StartsWith(loc, "zh-hk")) {
    return kZhHantFodFonts;
  }
  if (base::StartsWith(loc, "zh")) return kZhHansFodFonts;
  if (base::StartsWith(loc, "ja")) return kJaFodFonts;
  if (base::StartsWith(loc, "ko")) return kKoFodFonts;
  return {};
}

// ---------------------------------------------------------------------------
// Speech: Narrator appendix A "standard" voices per display language (what
// Windows installs with the language pack) and the 19 Google network voices of
// branded Chrome (exact names incl. U+00A0, captured from real Chrome 158).
// ---------------------------------------------------------------------------
struct LocalVoiceSet {
  const char* locale_prefix;
  const char* lang;
  const char* region_label;  // " - <Language> (<Region>)"
  std::array<const char*, 3> names;  // alphabetical (OneCore token order)
  const char* default_name;
};
constexpr LocalVoiceSet kLocalVoices[] = {
    {"en-gb", "en-GB", "English (United Kingdom)", {"George", "Hazel", "Susan"}, "Hazel"},
    {"en", "en-US", "English (United States)", {"David", "Mark", "Zira"}, "David"},
    {"zh-tw", "zh-TW", "Chinese (Traditional, Taiwan)", {"Hanhan", "Yating", "Zhiwei"}, "Hanhan"},
    {"zh-hk", "zh-HK", "Chinese (Traditional, Hong Kong SAR)", {"Danny", "Tracy", nullptr}, "Tracy"},
    {"zh", "zh-CN", "Chinese (Simplified, PRC)", {"Huihui", "Kangkang", "Yaoyao"}, "Huihui"},
    {"ja", "ja-JP", "Japanese (Japan)", {"Ayumi", "Haruka", "Ichiro"}, "Haruka"},
    {"ko", "ko-KR", "Korean (Korea)", {"Heami", nullptr, nullptr}, "Heami"},
    {"de", "de-DE", "German (Germany)", {"Hedda", "Katja", "Stefan"}, "Hedda"},
    {"fr", "fr-FR", "French (France)", {"Hortence", "Julie", "Paul"}, "Hortence"},
    {"es", "es-ES", "Spanish (Spain)", {"Helena", "Laura", "Pablo"}, "Helena"},
    {"it", "it-IT", "Italian (Italy)", {"Cosimo", "Elsa", nullptr}, "Elsa"},
    {"pt", "pt-BR", "Portuguese (Brazil)", {"Daniel", "Maria", nullptr}, "Maria"},
    {"ru", "ru-RU", "Russian (Russia)", {"Irina", "Pavel", nullptr}, "Irina"},
    {"nl", "nl-NL", "Dutch (Netherlands)", {"Frank", nullptr, nullptr}, "Frank"},
    {"pl", "pl-PL", "Polish (Poland)", {"Paulina", nullptr, nullptr}, "Paulina"},
};

constexpr std::pair<const char*, const char*> kGoogleVoices[] = {
    {"Google Deutsch", "de-DE"},
    {"Google US English", "en-US"},
    {"Google UK English Female", "en-GB"},
    {"Google UK English Male", "en-GB"},
    {"Google espa\xC3\xB1ol", "es-ES"},
    {"Google espa\xC3\xB1ol de Estados Unidos", "es-US"},
    {"Google fran\xC3\xA7" "ais", "fr-FR"},
    {"Google \xE0\xA4\xB9\xE0\xA4\xBF\xE0\xA4\xA8\xE0\xA5\x8D\xE0\xA4\xA6\xE0\xA5\x80", "hi-IN"},
    {"Google Bahasa Indonesia", "id-ID"},
    {"Google italiano", "it-IT"},
    {"Google \xE6\x97\xA5\xE6\x9C\xAC\xE8\xAA\x9E", "ja-JP"},
    {"Google \xED\x95\x9C\xEA\xB5\xAD\xEC\x9D\x98", "ko-KR"},
    {"Google Nederlands", "nl-NL"},
    {"Google polski", "pl-PL"},
    {"Google portugu\xC3\xAAs do Brasil", "pt-BR"},
    {"Google \xD1\x80\xD1\x83\xD1\x81\xD1\x81\xD0\xBA\xD0\xB8\xD0\xB9", "ru-RU"},
    {"Google\xC2\xA0\xE6\x99\xAE\xE9\x80\x9A\xE8\xAF\x9D\xEF\xBC\x88\xE4\xB8\xAD\xE5\x9B\xBD\xE5\xA4\xA7\xE9\x99\x86\xEF\xBC\x89", "zh-CN"},
    {"Google\xC2\xA0\xE7\xB2\xA4\xE8\xAA\x9E\xEF\xBC\x88\xE9\xA6\x99\xE6\xB8\xAF\xEF\xBC\x89", "zh-HK"},
    {"Google \xE5\x9C\x8B\xE8\xAA\x9E\xEF\xBC\x88\xE8\x87\xBA\xE7\x81\xA3\xEF\xBC\x89", "zh-TW"},
};

const LocalVoiceSet* LocalVoicesFor(const KuromiumPersona& p) {
  std::string s;
  std::string_view loc = LowerLocale(p, &s);
  for (const auto& set : kLocalVoices) {
    if (base::StartsWith(loc, set.locale_prefix)) {
      return &set;
    }
  }
  return &kLocalVoices[1];  // en-US
}

}  // namespace

// ------------------------------------------------------------------ fonts --
FontLayer WindowsFontLayer(std::string_view family, const KuromiumPersona& p) {
  if (ContainsCaseInsensitive(kBaseFonts, family)) return FontLayer::kBase;
  for (const auto& [alias, target] : kFontSubstitutes) {
    if (base::EqualsCaseInsensitiveASCII(alias, family)) return FontLayer::kBase;
  }
  if (p.office_fonts && ContainsCaseInsensitive(kOfficeFonts, family)) {
    return FontLayer::kOffice;
  }
  if (ContainsCaseInsensitive(FodForLocale(p), family)) {
    return FontLayer::kFeatureOnDemand;
  }
  return FontLayer::kNone;
}

bool IsWindowsFontPresent(std::string_view family, const KuromiumPersona& p) {
  // Exact (case-sensitive) for non-ASCII names; ASCII compare is case-insensitive.
  for (std::string_view f : kBaseFonts) {
    if (f == family) return true;
  }
  return WindowsFontLayer(family, p) != FontLayer::kNone;
}

std::vector<std::string> WindowsFontFamilies(const KuromiumPersona& p) {
  std::vector<std::string> out;
  for (std::string_view f : kBaseFonts) out.emplace_back(f);
  if (p.office_fonts) {
    for (std::string_view f : kOfficeFonts) out.emplace_back(f);
  }
  for (std::string_view f : FodForLocale(p)) out.emplace_back(f);
  return out;
}

std::vector<GenericFontDefault> WindowsGenericFontDefaults(
    const KuromiumPersona& p) {
  auto first_available = [&](std::initializer_list<const char*> list) {
    for (const char* f : list) {
      if (IsWindowsFontPresent(f, p)) return std::string(f);
    }
    return std::string(*std::prev(list.end()));
  };
  std::vector<GenericFontDefault> d = {
      {"Zyyy", "standard", "Times New Roman"},
      // prefs_tab_helper.cc: IDS_FIXED_FONT_FAMILY_ALT_WIN when Consolas exists.
      {"Zyyy", "fixed", "Consolas"},
      {"Zyyy", "serif", "Times New Roman"},
      {"Zyyy", "sansserif", "Arial"},
      {"Zyyy", "cursive", "Comic Sans MS"},
      {"Zyyy", "fantasy", "Impact"},
      {"Zyyy", "math", "Cambria Math"},
      {"Cyrl", "standard", "Times New Roman"},
      {"Cyrl", "fixed", "Courier New"},
      {"Cyrl", "serif", "Times New Roman"},
      {"Cyrl", "sansserif", "Arial"},
      {"Grek", "standard", "Times New Roman"},
      {"Grek", "fixed", "Courier New"},
      {"Grek", "serif", "Times New Roman"},
      {"Grek", "sansserif", "Arial"},
      {"Arab", "fixed", "Courier New"},
      {"Arab", "sansserif", "Segoe UI"},
      {"Jpan", "standard", first_available({"Noto Sans JP", "Noto Sans CJK JP", "Meiryo", "Yu Gothic"})},
      {"Jpan", "fixed", first_available({"BIZ UDGothic", "MS Gothic"})},
      {"Jpan", "serif", first_available({"Noto Serif JP", "Noto Serif CJK JP", "Yu Mincho", "MS PMincho"})},
      {"Jpan", "sansserif", first_available({"Noto Sans JP", "Noto Sans CJK JP", "Meiryo", "Yu Gothic"})},
      {"Hang", "standard", first_available({"Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic"})},
      {"Hang", "fixed", "Gulimche"},
      {"Hang", "serif", first_available({"Noto Serif KR", "Noto Serif CJK KR", "Batang"})},
      {"Hang", "sansserif", first_available({"Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic"})},
      {"Hang", "cursive", "Gungsuh"},
      {"Hans", "standard", first_available({"Noto Sans SC", "Noto Sans CJK SC", "Microsoft YaHei"})},
      {"Hans", "fixed", "NSimsun"},
      {"Hans", "serif", first_available({"Noto Serif SC", "Noto Serif CJK SC", "Simsun"})},
      {"Hans", "sansserif", first_available({"Noto Sans SC", "Noto Sans CJK SC", "Microsoft YaHei"})},
      {"Hans", "cursive", "KaiTi"},
      {"Hant", "standard", first_available({"Noto Sans TC", "Noto Sans CJK TC", "Microsoft JhengHei"})},
      {"Hant", "fixed", "MingLiU"},
      {"Hant", "serif", first_available({"Noto Serif TC", "Noto Serif CJK TC", "PMingLiU"})},
      {"Hant", "sansserif", first_available({"Noto Sans TC", "Noto Sans CJK TC", "Microsoft JhengHei"})},
      {"Hant", "cursive", "DFKai-SB"},
      {"Deva", "standard", "Nirmala UI"},
      {"Deva", "fixed", "Consolas"},
      {"Deva", "serif", "Nirmala UI"},
      {"Deva", "sansserif", "Nirmala UI"},
  };
  return d;
}

std::string WindowsSystemUiFont(const KuromiumPersona& p) {
  std::string s;
  std::string_view loc = LowerLocale(p, &s);
  if (base::StartsWith(loc, "zh-tw") || base::StartsWith(loc, "zh-hk")) {
    return "Microsoft JhengHei UI";
  }
  if (base::StartsWith(loc, "zh")) return "Microsoft YaHei UI";
  if (base::StartsWith(loc, "ja")) return "Yu Gothic UI";
  if (base::StartsWith(loc, "ko")) return "Malgun Gothic";
  return "Segoe UI";
}

// ----------------------------------------------------------------- speech --
std::vector<WindowsVoice> WindowsInitialVoices(const KuromiumPersona& p) {
  std::vector<WindowsVoice> v;
  bool first = true;
  for (const auto& [name, lang] : kGoogleVoices) {
    v.push_back({name, lang, false, first});
    first = false;
  }
  return v;
}

std::vector<WindowsVoice> WindowsFullVoices(const KuromiumPersona& p) {
  std::vector<WindowsVoice> v;
  const LocalVoiceSet* set = LocalVoicesFor(p);
  for (const char* n : set->names) {
    if (!n) continue;
    std::string name = std::string("Microsoft ") + n + " - " + set->region_label;
    v.push_back({name, set->lang, true, std::strcmp(n, set->default_name) == 0});
  }
  for (const auto& [name, lang] : kGoogleVoices) {
    v.push_back({name, lang, false, false});
  }
  return v;
}

// ---------------------------------------------------------- system colors --
std::optional<uint32_t> WindowsSystemColor(std::string_view keyword) {
  // GetSysColor() defaults of Windows 10/11 as surfaced by Chrome 158
  // (ui/color/win/native_color_mixers_win.cc), only where Blink's Linux
  // default differs (verified on a real en-US Chrome).
  struct Entry {
    std::string_view name;
    uint32_t argb;
  };
  static constexpr Entry kColors[] = {
      {"highlight", 0xFF0078D7},       {"graytext", 0xFF6D6D6D},
      {"linktext", 0xFF0066CC},        {"visitedtext", 0xFF0066CC},
      {"buttonface", 0xFFF0F0F0},      {"buttonhighlight", 0xFFF0F0F0},
      {"buttonshadow", 0xFFF0F0F0},    {"threedface", 0xFFF0F0F0},
      {"activetext", 0xFF0066CC},
  };
  for (const auto& e : kColors) {
    if (base::EqualsCaseInsensitiveASCII(e.name, keyword)) {
      return e.argb;
    }
  }
  return std::nullopt;
}

// --------------------------------------------------------------- keyboard --
std::vector<std::pair<std::string, std::string>> WindowsKeyboardLayoutMap(
    std::string_view layout) {
  std::vector<std::pair<std::string, std::string>> m;
  for (char c = 'a'; c <= 'z'; ++c) {
    m.emplace_back(std::string("Key") + static_cast<char>(c - 'a' + 'A'),
                   std::string(1, c));
  }
  for (char c = '0'; c <= '9'; ++c) {
    m.emplace_back(std::string("Digit") + c, std::string(1, c));
  }
  auto set = [&](const char* code, const char* val) {
    for (auto& kv : m) {
      if (kv.first == code) {
        kv.second = val;
        return;
      }
    }
    m.emplace_back(code, val);
  };
  // US (kbdus.dll) incl. the 102nd key Windows reports as IntlBackslash.
  set("Minus", "-");
  set("Equal", "=");
  set("BracketLeft", "[");
  set("BracketRight", "]");
  set("Backslash", "\\");
  set("Semicolon", ";");
  set("Quote", "'");
  set("Backquote", "`");
  set("Comma", ",");
  set("Period", ".");
  set("Slash", "/");
  set("IntlBackslash", "\\");
  if (layout == "uk") {
    set("Backslash", "#");
    set("Quote", "'");
    set("IntlBackslash", "\\");
  } else if (layout == "de") {
    set("KeyY", "z");
    set("KeyZ", "y");
    set("Minus", "\xC3\x9F");
    set("Equal", "\xC2\xB4");
    set("BracketLeft", "\xC3\xBC");
    set("BracketRight", "+");
    set("Semicolon", "\xC3\xB6");
    set("Quote", "\xC3\xA4");
    set("Backquote", "^");
    set("Backslash", "#");
    set("Slash", "-");
    set("IntlBackslash", "<");
  } else if (layout == "fr") {
    set("KeyQ", "a");
    set("KeyA", "q");
    set("KeyW", "z");
    set("KeyZ", "w");
    set("KeyM", ",");
    set("Semicolon", "m");
    set("Comma", ";");
    set("Period", ":");
    set("Slash", "!");
    set("IntlBackslash", "<");
  } else if (layout == "es") {
    set("Semicolon", "\xC3\xB1");
    set("Minus", "'");
    set("Equal", "\xC2\xA1");
    set("Slash", "-");
    set("IntlBackslash", "<");
  } else if (layout == "jp") {
    // kbdjpn.dll: JIS 106/109 has no 102nd key but has IntlRo / IntlYen.
    m.erase(std::remove_if(m.begin(), m.end(),
                           [](const auto& kv) { return kv.first == "IntlBackslash"; }),
            m.end());
    set("Equal", "^");
    set("BracketLeft", "@");
    set("BracketRight", "[");
    set("Quote", ":");
    set("Backslash", "]");
    set("IntlRo", "\\");
    set("IntlYen", "\\");
  }
  return m;
}

// ------------------------------------------------------------------ finch --
const std::vector<std::string>& WindowsStableDisabledFeatures() {
  // Windows-stable Finch studies served to 100% of clients that turn a
  // web-observable feature off against its upstream default, copied verbatim
  // from the variations seed (scripts/finch_seed_rollouts.py). Partial
  // experiments and non-observable internals are never pinned.
  static const base::NoDestructor<std::vector<std::string>> kDisabled({
      // FencedFramesDeprecation / DisabledLaunch
      "FencedFrames", "FencedFramesAPIChanges",
      "FencedFramesAutomaticBeaconCredentials",
      "FencedFramesCrossOriginAutomaticBeaconData",
      "FencedFramesCrossOriginEventReporting",
      "FencedFramesLocalUnpartitionedDataAccess",
      "FencedFramesReportEventHeaderChanges",
      "FencedFramesSrcPermissionsPolicy",
      // TopicsDeprecation / Disabled
      "BrowsingTopics",
      // AttributionReportingDeprecation / Disabled
      "ConversionMeasurement",
      // XMLParsingRustNonXsltKillSwitch / Disabled_EmergencyKillSwitch
      "XMLRustForNonXslt",
  });
  return *kDisabled;
}

// --------------------------------------------------------------- webauthn --
std::vector<std::pair<std::string, bool>> WindowsWebAuthnClientCapabilities(
    const KuromiumPersona& p) {
  // Only the entries Chromium computes per platform; every other capability
  // keeps Chromium's own answer so the list follows each milestone.
  //  - UVPAA: Windows Hello (webauthn.dll), the persona root.
  //  - hybridTransport: BLE adapter present.
  //  - passkeyPlatformAuthenticator: UVPAA || hybrid (InsertIsPPAACapability).
  //  - conditionalGet: webauthn.dll API v4+ (all supported Windows builds).
  //  - extension:payment: Secure Payment Confirmation is enabled on Windows.
  const bool hello = p.windows_hello != 0;
  const bool hybrid = p.bluetooth_available != 0;
  return {
      {"conditionalGet", true},
      {"extension:payment", true},
      {"hybridTransport", hybrid},
      {"passkeyPlatformAuthenticator", hello || hybrid},
      {"userVerifyingPlatformAuthenticator", hello},
  };
}

std::string WindowsPlatformVersionForBuild(std::string_view build) {
  // UniversalApiContract major: 24H2/25H2 (26100/26200) = 19, 23H2/22H2
  // (22631/22621) = 15, 21H2 (22000) = 14, Windows 10 22H2 (19045) = 10.
  if (build == "26100" || build == "26200") return "19.0.0";
  if (build == "22631" || build == "22621") return "15.0.0";
  if (build == "22000") return "14.0.0";
  if (build == "19045") return "10.0.0";
  return "19.0.0";
}

}  // namespace kuromium
