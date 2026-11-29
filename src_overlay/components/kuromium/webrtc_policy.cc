// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/webrtc_policy.h"

#include <sstream>
#include <vector>

#include "base/strings/string_split.h"
#include "base/strings/string_util.h"

namespace kuromium {

namespace {

bool IsPrivateOrLocalIpv4(std::string_view ip) {
  if (ip == "127.0.0.1" || ip == "0.0.0.0") return true;
  if (base::StartsWith(ip, "10.")) return true;
  if (base::StartsWith(ip, "192.168.")) return true;
  if (base::StartsWith(ip, "169.254.")) return true;
  if (base::StartsWith(ip, "172.")) {
    size_t dot2 = ip.find('.', 4);
    if (dot2 != std::string_view::npos) {
      int second = 0;
      for (size_t i = 4; i < dot2; ++i) {
        if (ip[i] < '0' || ip[i] > '9') return false;
        second = second * 10 + (ip[i] - '0');
      }
      if (second >= 16 && second <= 31) return true;
    }
  }
  return false;
}

bool LooksLikeIpv4(std::string_view token) {
  int dots = 0;
  for (char c : token) {
    if (c == '.') {
      ++dots;
    } else if (c < '0' || c > '9') {
      return false;
    }
  }
  return dots == 3 && token.size() >= 7 && token.size() <= 15;
}

bool LooksLikeIpv6(std::string_view token) {
  return token.find(':') != std::string_view::npos && token.size() >= 2;
}

}  // namespace

std::optional<std::string> FilterOrRewriteIceCandidate(
    std::string_view candidate,
    const KuromiumPersona& persona) {
  if (!persona.enabled || candidate.empty()) {
    return std::string(candidate);
  }

  const std::string_view spoof_ip = persona.WebrtcPublicIp();
  const bool block_non_proxied =
      (persona.WebrtcPolicy() == "disable_non_proxied_udp");

  std::vector<std::string> tokens = base::SplitString(
      candidate, " ", base::KEEP_WHITESPACE, base::SPLIT_WANT_NONEMPTY);
  // Standard ICE candidate format:
  // candidate:<foundation> <component> <proto> <priority> <ip> <port> typ <type> ...
  if (tokens.size() < 8) {
    return std::string(candidate);
  }

  std::string& ip_token = tokens[4];
  const std::string& cand_type = tokens[7];

  // Unified IPv4-only consistency (RFC-0001 / Camoufox ipv4-only-network).
  if (persona.ipv4_only && LooksLikeIpv6(ip_token)) {
    return std::nullopt;
  }

  // RFC-0001 GAP-S01 (no-made-up-srflx):
  // NEVER convert a host / mDNS .local candidate into a fabricated `srflx`
  // candidate! A server-verified STUN check will immediately flag a `srflx`
  // whose STUN Binding Request never arrived.
  if (base::EndsWith(ip_token, ".local")) {
    // mDNS host candidates are privacy-safe and authentic for Chrome.
    return std::string(candidate);
  }

  if (cand_type == "srflx" || cand_type == "prflx") {
    if (!spoof_ip.empty() && (LooksLikeIpv4(ip_token) || LooksLikeIpv6(ip_token))) {
      ip_token = std::string(spoof_ip);
      for (size_t i = 8; i + 1 < tokens.size(); ++i) {
        if (tokens[i] == "raddr" &&
            (LooksLikeIpv4(tokens[i + 1]) || LooksLikeIpv6(tokens[i + 1]))) {
          tokens[i + 1] = "0.0.0.0";
        }
      }
      return base::JoinString(tokens, " ");
    }
    if (block_non_proxied) {
      return std::nullopt;
    }
  }

  if (cand_type == "host") {
    // Drop raw private/public host IP candidates to prevent LAN/WAN leak;
    // mDNS .local host candidates were already allowed above.
    if (LooksLikeIpv4(ip_token) || LooksLikeIpv6(ip_token)) {
      if (block_non_proxied || !spoof_ip.empty() || IsPrivateOrLocalIpv4(ip_token)) {
        return std::nullopt;
      }
    }
  }

  if (cand_type == "relay") {
    // Scrub raddr inside TURN relay candidates so local LAN IP never leaks.
    for (size_t i = 8; i + 1 < tokens.size(); ++i) {
      if (tokens[i] == "raddr" &&
          (LooksLikeIpv4(tokens[i + 1]) || LooksLikeIpv6(tokens[i + 1]))) {
        tokens[i + 1] = "0.0.0.0";
      }
    }
    return base::JoinString(tokens, " ");
  }

  return std::string(candidate);
}

std::string SanitizeSdp(std::string_view sdp, const KuromiumPersona& persona) {
  if (!persona.enabled || sdp.empty()) {
    return std::string(sdp);
  }
  const std::string_view spoof_ip = persona.WebrtcPublicIp();
  const bool block_non_proxied =
      (persona.WebrtcPolicy() == "disable_non_proxied_udp");
  if (spoof_ip.empty() && !block_non_proxied && !persona.ipv4_only) {
    return std::string(sdp);
  }

  std::string out;
  out.reserve(sdp.size());
  size_t pos = 0;
  while (pos < sdp.size()) {
    size_t eol = sdp.find('\n', pos);
    std::string_view line = (eol == std::string_view::npos)
                                ? sdp.substr(pos)
                                : sdp.substr(pos, eol - pos);
    bool had_cr = !line.empty() && line.back() == '\r';
    if (had_cr) line.remove_suffix(1);

    bool emit = true;
    std::string rewritten;
    if (base::StartsWith(line, "a=candidate:")) {
      auto filtered = FilterOrRewriteIceCandidate(line.substr(2), persona);
      if (!filtered.has_value()) {
        emit = false;
      } else {
        rewritten = "a=" + *filtered;
      }
    } else if (base::StartsWith(line, "c=IN IP4 ")) {
      std::string_view ip = line.substr(9);
      if (ip != "0.0.0.0") {
        if (IsPrivateOrLocalIpv4(ip)) {
          rewritten = "c=IN IP4 0.0.0.0";
        } else if (!spoof_ip.empty()) {
          rewritten = "c=IN IP4 " + std::string(spoof_ip);
        } else if (block_non_proxied) {
          rewritten = "c=IN IP4 0.0.0.0";
        }
      }
    } else if (base::StartsWith(line, "c=IN IP6 ")) {
      if (persona.ipv4_only || block_non_proxied) {
        rewritten = "c=IN IP4 0.0.0.0";
      }
    }

    if (emit) {
      if (!rewritten.empty()) {
        out += rewritten;
      } else {
        out.append(line.data(), line.size());
      }
      if (had_cr) out += '\r';
      if (eol != std::string_view::npos) out += '\n';
    }

    if (eol == std::string_view::npos) break;
    pos = eol + 1;
  }
  return out;
}

std::optional<std::string> SanitizeRtcStatsIp(
    std::string_view ip,
    std::string_view candidate_type,
    const KuromiumPersona& persona) {
  if (!persona.enabled || ip.empty()) {
    return std::string(ip);
  }
  if (base::EndsWith(ip, ".local")) {
    return std::string(ip);
  }
  if (persona.ipv4_only && LooksLikeIpv6(ip)) {
    return std::nullopt;
  }
  const std::string_view spoof_ip = persona.WebrtcPublicIp();
  const bool block_non_proxied =
      (persona.WebrtcPolicy() == "disable_non_proxied_udp");
  if ((candidate_type == "srflx" || candidate_type == "prflx") &&
      !spoof_ip.empty()) {
    return std::string(spoof_ip);
  }
  if (IsPrivateOrLocalIpv4(ip) || block_non_proxied) {
    return std::nullopt;
  }
  return std::string(ip);
}

}  // namespace kuromium
