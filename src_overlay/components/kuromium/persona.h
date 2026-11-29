// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_PERSONA_H_
#define COMPONENTS_KUROMIUM_PERSONA_H_

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>

#include "components/kuromium/kuromium_export.h"

namespace base {
class CommandLine;
}

namespace kuromium {

// Fixed-size POD-compatible Persona struct designed for lock-free shared-memory
// propagation across Browser -> Renderer / Worker / GPU / Network processes.
struct KUROMIUM_EXPORT KuromiumPersona {
  static constexpr uint32_t kMagic = 0x4B55524FU;  // "KURO"
  static constexpr uint32_t kSchemaVersion = 2;

  uint32_t magic = kMagic;
  uint32_t schema_version = kSchemaVersion;
  uint64_t seed = 0;
  uint8_t enabled = 1;
  uint8_t hide_webdriver = 1;
  uint8_t ua_mobile = 0;
  uint8_t webgl_fullparams = 1;
  uint8_t strip_proxy_headers = 1;
  uint8_t prefers_dark_mode = 0;
  uint8_t noise_enabled = 1;
  uint8_t geo_enabled = 0;

  // Wave 4-7 self-consistency controls (RFC-0001).
  uint8_t audio_noise_enabled = 0;  // Default OFF (matches stock x86-64/ARM64 Chrome).
  uint8_t rects_noise_enabled = 0;  // Default OFF (no getBoundingClientRect/getClientRects split).
  uint8_t hardware_gpu_mode = 0;    // When 1, real hardware GPU renders -> Canvas noise defaults OFF.
  uint8_t ipv4_only = 0;            // Unified IPv4-only DNS + IPv6 literal + WebRTC policy.
  uint8_t socks5_udp = 0;           // Explicit SOCKS5 UDP tunnel indicator for WebRTC.
  uint8_t battery_charging = 1;     // Desktop PC default: AC powered, 100%.

  // Domain 03: User-Agent, Client Hints & Navigator
  std::array<char, 32> os_family{};
  std::array<char, 256> ua_string{};
  std::array<char, 32> ua_platform{};
  std::array<char, 32> ua_platform_version{};
  std::array<char, 16> ua_architecture{};
  std::array<char, 8> ua_bitness{};
  std::array<char, 64> ua_model{};
  std::array<char, 64> ua_brand{};
  std::array<char, 16> ua_major_version{};
  std::array<char, 32> ua_full_version{};
  std::array<char, 32> navigator_platform{};
  std::array<char, 64> languages{};
  std::array<char, 96> accept_language{};
  uint32_t hardware_concurrency = 16;
  float device_memory = 8.0f;
  uint32_t max_touch_points = 0;
  uint64_t js_heap_size_limit = 4294705152ULL;

  // Domain 04: WebGL & WebGPU
  uint32_t gpu_profile_id = 0;
  std::array<char, 128> webgl_vendor{};
  std::array<char, 256> webgl_renderer{};
  std::array<char, 64> webgpu_vendor{};
  std::array<char, 64> webgpu_architecture{};
  std::array<char, 64> webgpu_device{};
  std::array<char, 128> webgpu_description{};
  uint32_t webgpu_subgroup_min_size = 32;
  uint32_t webgpu_subgroup_max_size = 32;
  uint64_t webgpu_max_buffer_size = 2147483648ULL;

  // Domain 05 & 07: Deterministic Noise Seeds
  uint64_t canvas_seed = 0;
  uint64_t audio_seed = 0;
  uint64_t webgl_seed = 0;
  uint64_t rects_seed = 0;

  // Domain 07, 08, 09: Audio, Screen, Window, Input, Locale & Timezone
  int32_t screen_width = 1920;
  int32_t screen_height = 1080;
  int32_t avail_width = 1920;
  int32_t avail_height = 1040;
  int32_t avail_top = 0;
  int32_t avail_left = 0;
  int32_t color_depth = 24;
  float device_pixel_ratio = 1.0f;
  int32_t outer_width_delta = 16;
  int32_t outer_height_delta = 87;
  int32_t window_screen_x = 0;
  int32_t window_screen_y = 0;
  int32_t scrollbar_width = 17;  // 17px Windows classic, 0px macOS overlay, 15px Linux.
  std::array<char, 16> color_gamut{};  // "srgb" or "p3"
  std::array<char, 16> keyboard_layout{};  // "us", "jp", "de", "fr", "uk", "es", "kr"
  int32_t audio_sample_rate = 48000;
  uint32_t audio_max_channel_count = 2;
  double audio_output_latency = 0.01;
  float battery_level = 1.0f;
  double geo_latitude = 0.0;
  double geo_longitude = 0.0;
  double geo_accuracy = 50.0;
  std::array<char, 64> timezone{};

  // Domain 10: Network & WebRTC
  uint32_t network_rtt_ms = 50;
  float network_downlink_mbps = 10.0f;
  std::array<char, 16> network_effective_type{};
  std::array<char, 48> webrtc_policy{};
  std::array<char, 64> webrtc_public_ip{};

  // Safe string accessors.
  std::string_view OsFamily() const;
  std::string_view UaString() const;
  std::string_view UaPlatform() const;
  std::string_view UaPlatformVersion() const;
  std::string_view UaArchitecture() const;
  std::string_view UaBitness() const;
  std::string_view UaModel() const;
  std::string_view UaBrand() const;
  std::string_view UaMajorVersion() const;
  std::string_view UaFullVersion() const;
  std::string_view NavigatorPlatform() const;
  std::string_view Languages() const;
  std::string_view AcceptLanguage() const;
  std::string_view WebglVendor() const;
  std::string_view WebglRenderer() const;
  std::string_view WebgpuVendor() const;
  std::string_view WebgpuArchitecture() const;
  std::string_view WebgpuDevice() const;
  std::string_view WebgpuDescription() const;
  std::string_view Timezone() const;
  std::string_view ColorGamut() const;
  std::string_view KeyboardLayout() const;
  std::string_view NetworkEffectiveType() const;
  std::string_view WebrtcPolicy() const;
  std::string_view WebrtcPublicIp() const;
};

template <size_t N>
void CopyField(std::array<char, N>& dst, std::string_view src) {
  dst.fill('\0');
  const size_t n = src.size() < (N - 1) ? src.size() : (N - 1);
  for (size_t i = 0; i < n; ++i) {
    dst[i] = src[i];
  }
}

KUROMIUM_EXPORT std::string_view HostArchString();
KUROMIUM_EXPORT std::string DeriveKeyboardLayoutFromLanguages(std::string_view languages);
KUROMIUM_EXPORT uint64_t DeriveJsHeapLimitForMemory(float device_memory);
KUROMIUM_EXPORT KuromiumPersona BuildDefaultPersona(uint64_t seed);
KUROMIUM_EXPORT KuromiumPersona BuildPersonaFromCommandLine(
    const base::CommandLine& cmd);
KUROMIUM_EXPORT void ApplyGpuProfileToPersona(KuromiumPersona* persona,
                                             uint32_t gpu_profile_id);
KUROMIUM_EXPORT void ApplyOsPresetToPersona(KuromiumPersona* persona,
                                           std::string_view os_name,
                                           uint64_t seed);
KUROMIUM_EXPORT void ReseedPersona(KuromiumPersona* persona, uint64_t new_seed);
KUROMIUM_EXPORT bool ParsePersonaJsonOverrides(std::string_view json_str,
                                              KuromiumPersona* persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_PERSONA_H_
