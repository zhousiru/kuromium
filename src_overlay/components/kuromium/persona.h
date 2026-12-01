// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_PERSONA_H_
#define COMPONENTS_KUROMIUM_PERSONA_H_

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

#include "components/kuromium/kuromium_export.h"

namespace base {
class CommandLine;
}

namespace kuromium {

enum class GpuVendor : uint8_t { kUnknown = 0, kNvidia, kAmd, kIntel, kApple };

// Fixed-size POD-compatible Persona struct designed for lock-free shared-memory
// propagation across Browser -> Renderer / Worker / GPU / Network processes.
//
// Unified device model: a persona is a handful of ROOT variables
// (seed, os, ui_locale, languages, egress, catalog entry, software flags); every
// other field below is a DERIVED value materialized exactly once by
// SamplePersona()/DerivePersona(). Hooks only read; nothing outside persona.cc
// writes derived fields, and JSON / CLI overrides may only touch root variables.
struct KUROMIUM_EXPORT KuromiumPersona {
  static constexpr uint32_t kMagic = 0x4B55524FU;  // "KURO"
  static constexpr uint32_t kSchemaVersion = 3;

  uint32_t magic = kMagic;
  uint32_t schema_version = kSchemaVersion;

  // ---------------------------------------------------------------- roots --
  uint64_t seed = 0;
  uint8_t enabled = 1;
  uint8_t hide_webdriver = 1;
  uint8_t ua_mobile = 0;
  uint8_t webgl_fullparams = 1;
  uint8_t strip_proxy_headers = 1;
  uint8_t prefers_dark_mode = 0;
  uint8_t noise_enabled = 1;
  uint8_t geo_enabled = 0;
  uint8_t audio_noise_enabled = 0;  // Default OFF (stock x86-64/ARM64 Chrome).
  uint8_t rects_noise_enabled = 0;  // Default OFF.
  uint8_t hardware_gpu_mode = 0;    // 1: real hardware GPU renders.
  uint8_t ipv4_only = 0;            // Unified IPv4-only DNS + WebRTC policy.
  uint8_t proxied = 0;              // Egress goes through a proxy (WebRTC policy root).
  uint8_t device_class = 0;         // 0 desktop, 1 laptop.
  uint8_t office_fonts = 1;         // Microsoft Office font pack installed.
  uint8_t windows_hello = 1;        // Windows Hello configured (WebAuthn UVPAA).
  // Derived from the Windows version: how Windows Hello protects its keys,
  // which selects the Windows Hello AAGUID a site sees on a new passkey.
  // 0 VBS hardware (Windows 11), 1 TPM hardware (Windows 10), 2 software.
  uint8_t hello_key_protection = 0;
  uint8_t has_webcam = 1;
  uint8_t bluetooth_available = 1;
  uint8_t font_mode_real = 0;       // 1: real Windows fonts (KUROMIUM_FONT_DIR), 0: compat.
  uint8_t window_maximized = 1;
  uint8_t gpu_vendor = 0;           // GpuVendor
  uint8_t gpu_integrated = 0;
  uint32_t catalog_version = 0;
  int32_t catalog_index = -1;       // index into kWindowsDeviceCatalog, -1 = n/a

  std::array<char, 32> os_family{};      // "Windows" | "macOS" | "Linux"
  std::array<char, 16> os_build{};       // Windows build, e.g. "26100"
  std::array<char, 16> ui_locale{};      // OS display language, e.g. "en-US"
  std::array<char, 64> languages{};      // navigator.languages (comma separated)
  std::array<char, 64> timezone{};
  std::array<char, 16> keyboard_layout{};  // "us", "jp", "de", "fr", "uk", "es", "kr"
  std::array<char, 48> webrtc_policy{};
  std::array<char, 64> webrtc_public_ip{};
  double geo_latitude = 0.0;
  double geo_longitude = 0.0;
  double geo_accuracy = 50.0;

  // -------------------------------------------------------------- derived --
  // Domain 03: User-Agent, Client Hints & Navigator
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
  std::array<char, 96> accept_language{};
  uint32_t hardware_concurrency = 8;
  float device_memory = 8.0f;
  uint32_t max_touch_points = 0;
  uint64_t js_heap_size_limit = 4395630592ULL;

  // Domain 04: WebGL & WebGPU
  std::array<char, 128> webgl_vendor{};
  std::array<char, 256> webgl_renderer{};
  std::array<char, 64> webgpu_vendor{};
  std::array<char, 64> webgpu_architecture{};
  uint32_t webgpu_subgroup_min_size = 32;
  uint32_t webgpu_subgroup_max_size = 32;

  // Domain 05 & 07: Deterministic Noise Seeds
  uint64_t canvas_seed = 0;
  uint64_t audio_seed = 0;
  uint64_t webgl_seed = 0;
  uint64_t rects_seed = 0;

  // Domain 07, 08, 09: Audio, Screen, Window, Input
  int32_t screen_width = 1920;
  int32_t screen_height = 1080;
  int32_t avail_width = 1920;
  int32_t avail_height = 1032;
  int32_t avail_top = 0;
  int32_t avail_left = 0;
  int32_t color_depth = 24;
  float device_pixel_ratio = 1.0f;
  int32_t outer_width_delta = 0;   // maximized Windows Chrome: 0
  int32_t outer_height_delta = 87; // tab strip + toolbar (DIP)
  int32_t window_screen_x = 0;
  int32_t window_screen_y = 0;
  int32_t scrollbar_width = 15;  // Windows 10/11 Fluent 15px, macOS overlay 0, Linux 15px.
  std::array<char, 16> color_gamut{};  // "srgb" or "p3"
  int32_t audio_sample_rate = 48000;
  uint32_t audio_max_channel_count = 2;
  double audio_output_latency = 0.04;
  uint8_t battery_charging = 1;
  float battery_level = 1.0f;
  double battery_discharging_time = 0.0;  // seconds; 0 = Infinity

  // Safe string accessors.
  std::string_view OsFamily() const;
  std::string_view OsBuild() const;
  std::string_view UiLocale() const;
  // "vbs" | "tpm" | "software" and the matching Windows Hello AAGUID.
  std::string_view HelloKeyProtection() const;
  std::string_view WebAuthnAaguid() const;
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
  std::string_view Timezone() const;
  std::string_view ColorGamut() const;
  std::string_view KeyboardLayout() const;
  std::string_view WebrtcPolicy() const;
  std::string_view WebrtcPublicIp() const;
  bool IsWindows() const { return enabled && OsFamily() == "Windows"; }
};

template <size_t N>
void CopyField(std::array<char, N>& dst, std::string_view src) {
  dst.fill('\0');
  const size_t n = src.size() < (N - 1) ? src.size() : (N - 1);
  for (size_t i = 0; i < n; ++i) {
    dst[i] = src[i];
  }
}

// Root-variable constraints for the single C++ sampler.
struct KUROMIUM_EXPORT SampleConstraints {
  std::string os = "Windows";
  float device_pixel_ratio = 1.0f;  // default DPR 1.0 population
  int device_class = -1;            // -1 any, 0 desktop, 1 laptop
  int catalog_index = -1;           // explicit catalog entry (root override)
};

KUROMIUM_EXPORT std::string_view HostArchString();
KUROMIUM_EXPORT std::string DeriveKeyboardLayoutFromLanguages(std::string_view languages);
KUROMIUM_EXPORT std::string DeriveUiLocaleFromLanguages(std::string_view languages);
KUROMIUM_EXPORT float NormalizeDeviceMemory(double gib);
KUROMIUM_EXPORT uint64_t DeriveJsHeapLimitForMemory(float device_memory);
KUROMIUM_EXPORT std::string BuildAcceptLanguageHeader(std::string_view languages);

// The single sampler. Re-derives every derived field from the
// persona's root variables + catalog entry. Deterministic in (seed, roots).
KUROMIUM_EXPORT void SamplePersona(KuromiumPersona* persona,
                                   const SampleConstraints& constraints);
// Re-derives locale-dependent fields (accept-language, keyboard, ui locale)
// after a root locale variable changed.
KUROMIUM_EXPORT void DeriveLocaleFields(KuromiumPersona* persona);

KUROMIUM_EXPORT KuromiumPersona BuildDefaultPersona(uint64_t seed);
KUROMIUM_EXPORT KuromiumPersona BuildPersonaFromCommandLine(
    const base::CommandLine& cmd);

// Root-only JSON overrides (Kuromium.setPersona, --kuromium-persona-file).
// Unknown or derived keys (e.g. "webglRenderer", "hardwareConcurrency") are
// rejected and reported in |rejected_keys|; returns false on parse error or
// when any key was rejected (nothing is applied in that case).
KUROMIUM_EXPORT bool ParsePersonaJsonOverrides(
    std::string_view json_str,
    KuromiumPersona* persona,
    std::vector<std::string>* rejected_keys = nullptr);

// Serializes the persona's root variables (persisted as
// <user-data-dir>/.kuromium-persona.json so an identity keeps the same device
// across restarts and catalog updates).
KUROMIUM_EXPORT std::string SerializePersonaRoots(const KuromiumPersona& persona);

}  // namespace kuromium

#endif  // COMPONENTS_KUROMIUM_PERSONA_H_
