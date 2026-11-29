// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_WEBRTC_POLICY_H_
#define COMPONENTS_KUROMIUM_WEBRTC_POLICY_H_

#include <optional>
#include <string>
#include <string_view>

#include "components/kuromium/kuromium_export.h"
#include "components/kuromium/persona.h"

namespace kuromium {

// Filters or rewrites an ICE candidate string according to persona WebRTC
// policy and optional spoofed public exit IP.
// RFC-0001 GAP-S01: Never fabricates a `srflx` candidate from a `host`/.local
// candidate; only rewrites a genuinely gathered `srflx` candidate.
// Returns std::nullopt to suppress/drop the candidate, or the sanitized string.
KUROMIUM_EXPORT std::optional<std::string> FilterOrRewriteIceCandidate(
    std::string_view candidate,
    const KuromiumPersona& persona);

// Sanitizes local SDP text: strips private LAN IPs or rewrites genuinely
// gathered srflx candidate / c= IPv4 addresses to persona.WebrtcPublicIp().
KUROMIUM_EXPORT std::string SanitizeSdp(std::string_view sdp,
                                       const KuromiumPersona& persona);

// Sanitizes IP/address fields inside RTCStatsReport (pc.getStats()) so stats
// never leak private LAN IPs or contradict filtered ICE candidates.
KUROMIUM_EXPORT std::optional<std::string> SanitizeRtcStatsIp(
    std::string_view ip,
    std::string_view candidate_type,
    const KuromiumPersona& persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_WEBRTC_POLICY_H_
