// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_FONT_POLICY_H_
#define COMPONENTS_KUROMIUM_FONT_POLICY_H_

#include <string>
#include <string_view>
#include <vector>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace kuromium {

// Returns false when a Linux-only host font family is probed under a non-Linux
// persona (Windows / macOS), preventing OS detection via font enumeration.
KUROMIUM_EXPORT bool IsFontFamilyAllowed(std::string_view family,
                                        const KuromiumPersona& persona);

// Maps Windows/macOS local() font unique names (e.g. "Arial", "Segoe UI",
// "Calibri") to bundled metric-compatible font fullnames on Linux hosts.
// Returns empty string if no mapping applies.
KUROMIUM_EXPORT std::vector<std::string> MapLocalFontUniqueNameCandidates(
    std::string_view unique_name,
    const KuromiumPersona& persona);
KUROMIUM_EXPORT std::string MapLocalFontUniqueName(
    std::string_view unique_name,
    const KuromiumPersona& persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_FONT_POLICY_H_
