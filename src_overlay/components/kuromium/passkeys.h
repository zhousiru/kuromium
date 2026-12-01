// Copyright 2026 Kuromium Authors. All rights reserved.
//
// Windows Hello platform authenticator for Windows personas.
//
// Chrome on Windows hands every WebAuthn request to the OS (webauthn.dll):
// Windows Hello asks for the PIN or a biometric, and the site gets a
// device-bound passkey whose AAGUID names the Windows Hello key protection.
// On Linux Chrome has no platform authenticator and a headless browser shows
// no request UI, so a Windows persona that reports UVPAA would never settle a
// create()/get(). This authenticator closes that gap: it is a normal platform
// discovery (not the DevTools virtual environment, whose timeout and TLS
// shortcuts are page-observable), its responses have the Windows Hello shape,
// and the PIN step is simulated with human timing. Credentials live only in
// memory; callers persist them through the Kuromium.passkey* CDP domain.

#ifndef COMPONENTS_KUROMIUM_PASSKEYS_H_
#define COMPONENTS_KUROMIUM_PASSKEYS_H_

#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "base/functional/callback.h"
#include "device/fido/fido_discovery_base.h"

namespace kuromium::passkeys {

// True when requests from |context_key| (a BrowserContext) are served by the
// Kuromium platform authenticator: the context's persona is Windows. Chrome's
// own WebAuthn request UI is disabled for such contexts, as Windows draws the
// dialog itself.
bool IsActiveForContext(const void* context_key);

// Appends the Kuromium platform discovery for one request. |conditional|: the
// user picks the passkey from a browser surface (conditional or ambient get),
// or the request is a conditional create; nothing completes on its own.
// |child_id| / |frame_routing_id| identify the requesting frame
// (content::GlobalRenderFrameHostId): the simulated Windows dialog takes the
// foreground from that frame's window.
void MaybeAddPlatformDiscovery(
    const void* context_key,
    int child_id,
    int frame_routing_id,
    bool conditional,
    std::vector<std::unique_ptr<device::FidoDiscoveryBase>>* discoveries);

// Delivers one CDP event (CBOR) to a DevTools session. Bind it to the session
// through a WeakPtr: a cancelled sink marks a closed session.
using EventSink = base::RepeatingCallback<void(std::vector<uint8_t> cbor)>;

// Handles Kuromium.passkey* commands. |session_key| identifies the DevTools
// session that owns |sink|.
bool MaybeHandleCdpCommand(std::string_view json_message,
                           const void* context_key,
                           const void* session_key,
                           EventSink sink,
                           std::string* json_response);

// Drops a destroyed BrowserContext's credentials, so a context reusing the
// address never inherits another identity's passkeys.
void RemoveContext(const void* context_key);

}  // namespace kuromium::passkeys

#endif  // COMPONENTS_KUROMIUM_PASSKEYS_H_
