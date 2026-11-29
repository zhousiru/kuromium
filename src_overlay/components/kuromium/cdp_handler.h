// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_CDP_HANDLER_H_
#define COMPONENTS_KUROMIUM_CDP_HANDLER_H_

#include <string>
#include <string_view>

#include "components/kuromium/kuromium_export.h"

namespace kuromium {

// Intercepts custom "Kuromium.*" CDP JSON commands (Kuromium.getPersona,
// Kuromium.setPersona, Kuromium.humanTrajectory, Kuromium.humanTypePlan,
// Kuromium.humanScrollPlan).
// Returns true and writes a complete CDP JSON response to |json_response| if
// the message was handled; returns false for all standard Chromium CDP calls.
//
// A persona is fixed once its BrowserContext has navigated (sticky flag set by
// the WebContentsImpl commit hook, see shared_state.h). Kuromium.setPersona is
// rejected after that; switching identity means creating a new context.
KUROMIUM_EXPORT bool MaybeHandleCdpJsonCommand(
    std::string_view json_message,
    const void* browser_context_key,
    std::string* json_response);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_CDP_HANDLER_H_
