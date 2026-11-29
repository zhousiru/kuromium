// Copyright 2026 Kuromium Authors. All rights reserved.
//
// Windows rule tables. Every Windows-specific constant that a web
// page can observe and that does not come from the sampled device catalog lives
// here, keyed only by persona ROOT variables (ui_locale, os_build, software
// flags). Hooks never carry their own copies of these tables.

#ifndef COMPONENTS_KUROMIUM_WINDOWS_CATALOG_H_
#define COMPONENTS_KUROMIUM_WINDOWS_CATALOG_H_

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace kuromium {

// --- Fonts (Windows 11 build 26100/26200; Microsoft "Windows 11 font list") --
enum class FontLayer : uint8_t { kNone = 0, kBase, kOffice, kFeatureOnDemand };
// Which layer (if any) a family name belongs to for this persona's root
// variables (ui_locale -> FOD set, office_fonts -> Office set). kNone means the
// family does not exist on this persona's Windows install.
KUROMIUM_EXPORT FontLayer WindowsFontLayer(std::string_view family,
                                           const KuromiumPersona& persona);
KUROMIUM_EXPORT bool IsWindowsFontPresent(std::string_view family,
                                          const KuromiumPersona& persona);
// All families present on this persona (used to generate fontconfig and to
// resolve "first available" generic defaults).
KUROMIUM_EXPORT std::vector<std::string> WindowsFontFamilies(
    const KuromiumPersona& persona);

// Generic family defaults exactly as Windows Chrome computes them
// (chrome/app/resources/locale_settings_win.grd + prefs_tab_helper.cc
// "first available" lists, Consolas ALT_WIN for fixed).
struct KUROMIUM_EXPORT GenericFontDefault {
  std::string script;   // ISO 15924 code, "Zyyy" = common
  std::string generic;  // standard|fixed|serif|sans-serif|cursive|fantasy|math
  std::string family;
};
KUROMIUM_EXPORT std::vector<GenericFontDefault> WindowsGenericFontDefaults(
    const KuromiumPersona& persona);

// system-ui / CSS2 menu|small-caption|status-bar family (OS display language).
KUROMIUM_EXPORT std::string WindowsSystemUiFont(const KuromiumPersona& persona);

// --- Speech (Narrator appendix A standard voices + 19 Google network voices) --
struct KUROMIUM_EXPORT WindowsVoice {
  std::string name;
  std::string lang;
  bool local_service;
  bool is_default;
};
// Google network voices only (what Chrome returns before OneCore voices load).
KUROMIUM_EXPORT std::vector<WindowsVoice> WindowsInitialVoices(
    const KuromiumPersona& persona);
// Complete list after OneCore enumeration (local voices of ui_locale first).
KUROMIUM_EXPORT std::vector<WindowsVoice> WindowsFullVoices(
    const KuromiumPersona& persona);

// --- CSS system colors (light), GetSysColor defaults ------------------------
// Returns 0xAARRGGBB for a CSS system color keyword (case-insensitive) if the
// Windows value differs from Blink's default table.
KUROMIUM_EXPORT std::optional<uint32_t> WindowsSystemColor(
    std::string_view keyword);

// --- Keyboard layout map (navigator.keyboard.getLayoutMap) ------------------
KUROMIUM_EXPORT std::vector<std::pair<std::string, std::string>>
WindowsKeyboardLayoutMap(std::string_view layout);

// --- Finch: Windows stable state exported from a real 158 client ------------
KUROMIUM_EXPORT const std::vector<std::string>& WindowsStableDisabledFeatures();

// --- WebAuthn getClientCapabilities(): the per-platform entries -----------
KUROMIUM_EXPORT std::vector<std::pair<std::string, bool>>
WindowsWebAuthnClientCapabilities(const KuromiumPersona& persona);

// UA-CH platformVersion for a Windows build (UniversalApiContract major).
KUROMIUM_EXPORT std::string WindowsPlatformVersionForBuild(std::string_view build);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_WINDOWS_CATALOG_H_
