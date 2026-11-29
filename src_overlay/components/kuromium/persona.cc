// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/persona.h"

#include <algorithm>
#include <array>
#include <cstring>
#include <optional>
#include <string>
#include <vector>

#include "base/command_line.h"
#include "base/files/file_path.h"
#include "base/files/file_util.h"
#include "base/json/json_reader.h"
#include "base/rand_util.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_util.h"
#include "base/values.h"
#include "components/kuromium/gpu_profiles.h"
#include "components/kuromium/noise.h"

namespace kuromium {

namespace {

constexpr char kDefaultMajorVersion[] = "158";
constexpr char kDefaultFullVersion[] = "158.0.8127.88";

#include "components/kuromium/device_corpus.inc"

template <size_t N>
std::string_view FieldView(const std::array<char, N>& arr) {
  size_t len = 0;
  while (len < N && arr[len] != '\0') {
    ++len;
  }
  return std::string_view(arr.data(), len);
}

std::optional<std::string> GetFlag(const base::CommandLine& cmd,
                                   const char* primary,
                                   const char* alias = nullptr) {
  if (cmd.HasSwitch(primary)) {
    return cmd.GetSwitchValueASCII(primary);
  }
  if (alias && cmd.HasSwitch(alias)) {
    return cmd.GetSwitchValueASCII(alias);
  }
  return std::nullopt;
}

uint64_t LoadOrCreateProfileSeed(const base::CommandLine& cmd) {
  if (auto seed_str = GetFlag(cmd, "kuromium-seed", "fingerprint")) {
    uint64_t parsed = 0;
    if (base::StringToUint64(*seed_str, &parsed) && parsed != 0) {
      return parsed;
    }
    return HashOrigin(*seed_str);
  }

  // Persistent profile seed (CloakBrowser .cloakbrowser-seed parity).
  if (cmd.HasSwitch("user-data-dir")) {
    base::FilePath dir = cmd.GetSwitchValuePath("user-data-dir");
    if (!dir.empty()) {
      base::FilePath seed_file = dir.AppendASCII(".kuromium-seed");
      std::string content;
      if (base::ReadFileToString(seed_file, &content)) {
        base::TrimWhitespaceASCII(content, base::TRIM_ALL, &content);
        uint64_t parsed = 0;
        if (base::StringToUint64(content, &parsed) && parsed != 0) {
          return parsed;
        }
      }
      uint64_t generated = base::RandUint64();
      if (generated == 0) generated = 77889911ULL;
      base::CreateDirectory(dir);
      base::WriteFile(seed_file, base::NumberToString(generated) + "\n");
      return generated;
    }
  }

  uint64_t generated = base::RandUint64();
  return generated != 0 ? generated : 77889911ULL;
}

std::string BuildAcceptLanguageHeader(std::string_view languages) {
  if (languages.empty()) {
    return "en-US,en;q=0.9";
  }
  std::string out;
  size_t start = 0;
  int idx = 0;
  while (start < languages.size()) {
    size_t comma = languages.find(',', start);
    std::string_view part = (comma == std::string_view::npos)
                                ? languages.substr(start)
                                : languages.substr(start, comma - start);
    while (!part.empty() && part.front() == ' ') part.remove_prefix(1);
    while (!part.empty() && part.back() == ' ') part.remove_suffix(1);
    if (!part.empty()) {
      if (!out.empty()) out += ",";
      out.append(part.data(), part.size());
      if (idx > 0) {
        int q = std::max(1, 10 - idx);
        out += ";q=0.";
        out += static_cast<char>('0' + q);
      }
      ++idx;
    }
    if (comma == std::string_view::npos) break;
    start = comma + 1;
  }
  return out.empty() ? "en-US,en;q=0.9" : out;
}

const DeviceCorpusEntry* SelectCorpusEntry(std::string_view os_family,
                                           uint64_t seed) {
  const std::string_view host_arch = HostArchString();
  std::vector<const DeviceCorpusEntry*> matches;
  matches.reserve(kDeviceCorpus.size());
  for (const auto& entry : kDeviceCorpus) {
    if (os_family == entry.os_family && host_arch == entry.arch) {
      matches.push_back(&entry);
    }
  }
  if (matches.empty()) {
    // Fallback to matching OS family if host arch has no entries for that OS.
    for (const auto& entry : kDeviceCorpus) {
      if (os_family == entry.os_family) {
        matches.push_back(&entry);
      }
    }
  }
  if (matches.empty()) {
    return &kDeviceCorpus[0];
  }
  return matches[Mix64(seed ^ 0xBF01ULL) % matches.size()];
}

uint32_t MapRendererToGpuProfileId(std::string_view os_family,
                                   std::string_view vendor) {
  if (os_family == "macOS") return 4;
  std::string low = base::ToLowerASCII(vendor);
  if (low.find("intel") != std::string::npos) return 2;
  if (low.find("amd") != std::string::npos) return 3;
  return 0;
}

}  // namespace

std::string_view HostArchString() {
#if defined(__aarch64__) || defined(_M_ARM64)
  return "arm64";
#else
  return "x86_64";
#endif
}

std::string DeriveKeyboardLayoutFromLanguages(std::string_view languages) {
  size_t comma = languages.find(',');
  std::string primary = base::ToLowerASCII(
      (comma == std::string_view::npos) ? languages : languages.substr(0, comma));
  base::TrimWhitespaceASCII(primary, base::TRIM_ALL, &primary);
  if (base::StartsWith(primary, "ja")) return "jp";
  if (base::StartsWith(primary, "de")) return "de";
  if (base::StartsWith(primary, "fr")) return "fr";
  if (base::StartsWith(primary, "es")) return "es";
  if (base::StartsWith(primary, "ko")) return "kr";
  if (base::StartsWith(primary, "zh")) return "us";
  if (primary == "en-gb") return "uk";
  return "us";
}

uint64_t DeriveJsHeapLimitForMemory(float device_memory) {
  // Real 64-bit desktop Chrome V8 heap size limits aligned to RAM tier.
  if (device_memory <= 2.0f) return 1090519040ULL;
  if (device_memory <= 4.0f) return 2197815296ULL;
  return 4294705152ULL;
}

std::string_view KuromiumPersona::OsFamily() const { return FieldView(os_family); }
std::string_view KuromiumPersona::UaString() const { return FieldView(ua_string); }
std::string_view KuromiumPersona::UaPlatform() const { return FieldView(ua_platform); }
std::string_view KuromiumPersona::UaPlatformVersion() const { return FieldView(ua_platform_version); }
std::string_view KuromiumPersona::UaArchitecture() const { return FieldView(ua_architecture); }
std::string_view KuromiumPersona::UaBitness() const { return FieldView(ua_bitness); }
std::string_view KuromiumPersona::UaModel() const { return FieldView(ua_model); }
std::string_view KuromiumPersona::UaBrand() const { return FieldView(ua_brand); }
std::string_view KuromiumPersona::UaMajorVersion() const { return FieldView(ua_major_version); }
std::string_view KuromiumPersona::UaFullVersion() const { return FieldView(ua_full_version); }
std::string_view KuromiumPersona::NavigatorPlatform() const { return FieldView(navigator_platform); }
std::string_view KuromiumPersona::Languages() const { return FieldView(languages); }
std::string_view KuromiumPersona::AcceptLanguage() const { return FieldView(accept_language); }
std::string_view KuromiumPersona::WebglVendor() const { return FieldView(webgl_vendor); }
std::string_view KuromiumPersona::WebglRenderer() const { return FieldView(webgl_renderer); }
std::string_view KuromiumPersona::WebgpuVendor() const { return FieldView(webgpu_vendor); }
std::string_view KuromiumPersona::WebgpuArchitecture() const { return FieldView(webgpu_architecture); }
std::string_view KuromiumPersona::WebgpuDevice() const { return FieldView(webgpu_device); }
std::string_view KuromiumPersona::WebgpuDescription() const { return FieldView(webgpu_description); }
std::string_view KuromiumPersona::Timezone() const { return FieldView(timezone); }
std::string_view KuromiumPersona::ColorGamut() const { return FieldView(color_gamut); }
std::string_view KuromiumPersona::KeyboardLayout() const { return FieldView(keyboard_layout); }
std::string_view KuromiumPersona::NetworkEffectiveType() const { return FieldView(network_effective_type); }
std::string_view KuromiumPersona::WebrtcPolicy() const { return FieldView(webrtc_policy); }
std::string_view KuromiumPersona::WebrtcPublicIp() const { return FieldView(webrtc_public_ip); }

void ApplyGpuProfileToPersona(KuromiumPersona* persona, uint32_t gpu_profile_id) {
  const GpuProfile& gpu = GetGpuProfile(gpu_profile_id);
  persona->gpu_profile_id = gpu.id;
  CopyField(persona->webgl_vendor, gpu.webgl_vendor);
  CopyField(persona->webgl_renderer, gpu.webgl_renderer);
  CopyField(persona->webgpu_vendor, gpu.webgpu_vendor);
  CopyField(persona->webgpu_architecture, gpu.webgpu_architecture);
  CopyField(persona->webgpu_device, gpu.webgpu_device);
  CopyField(persona->webgpu_description, gpu.webgpu_description);
  persona->webgpu_subgroup_min_size = gpu.webgpu_subgroup_min_size;
  persona->webgpu_subgroup_max_size = gpu.webgpu_subgroup_max_size;
  persona->webgpu_max_buffer_size = gpu.webgpu_max_buffer_size;
}

void ApplyOsPresetToPersona(KuromiumPersona* persona,
                            std::string_view os_name,
                            uint64_t seed) {
  std::string lower = base::ToLowerASCII(os_name);
  CopyField(persona->ua_brand, "Google Chrome");
  CopyField(persona->ua_major_version, kDefaultMajorVersion);
  CopyField(persona->ua_full_version, kDefaultFullVersion);
  CopyField(persona->ua_model, "");
  persona->ua_mobile = 0;

  std::string canonical_os = "Windows";
  if (lower == "macos" || lower == "mac" || lower == "darwin") {
    canonical_os = "macOS";
  } else if (lower == "linux") {
    canonical_os = "Linux";
  }

  // Sample a BrowserForge-calibrated joint-distribution device entry matching
  // both OS and host CPU architecture (RFC-0001 GAP-D06 & GAP-D13).
  const DeviceCorpusEntry* entry = SelectCorpusEntry(canonical_os, seed);
  const bool is_arm_host = (HostArchString() == "arm64");

  if (canonical_os == "macOS") {
    CopyField(persona->os_family, "macOS");
    CopyField(persona->ua_platform, "macOS");
    CopyField(persona->ua_platform_version, "14.6.1");
    CopyField(persona->ua_architecture, is_arm_host ? "arm" : "x86");
    CopyField(persona->ua_bitness, "64");
    CopyField(persona->navigator_platform, "MacIntel");
    CopyField(persona->ua_string,
              std::string("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/") +
                  kDefaultMajorVersion + ".0.0.0 Safari/537.36");
    persona->scrollbar_width = 0;  // macOS overlay scrollbar
    CopyField(persona->color_gamut, "p3");
    persona->audio_sample_rate = 48000;
    persona->audio_max_channel_count = 2;
    persona->audio_output_latency = 0.005333;
  } else if (canonical_os == "Linux") {
    CopyField(persona->os_family, "Linux");
    CopyField(persona->ua_platform, "Linux");
    CopyField(persona->ua_platform_version, "6.8.0");
    CopyField(persona->ua_architecture, is_arm_host ? "arm" : "x86");
    CopyField(persona->ua_bitness, "64");
    CopyField(persona->navigator_platform, is_arm_host ? "Linux aarch64" : "Linux x86_64");
    CopyField(persona->ua_string,
              std::string("Mozilla/5.0 (X11; Linux x86_64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/") +
                  kDefaultMajorVersion + ".0.0.0 Safari/537.36");
    persona->scrollbar_width = 15;
    CopyField(persona->color_gamut, "srgb");
    persona->audio_sample_rate = 48000;
    persona->audio_max_channel_count = 2;
    persona->audio_output_latency = 0.02;
  } else {
    CopyField(persona->os_family, "Windows");
    CopyField(persona->ua_platform, "Windows");
    CopyField(persona->ua_platform_version, "15.0.0");
    CopyField(persona->ua_architecture, is_arm_host ? "arm" : "x86");
    CopyField(persona->ua_bitness, "64");
    CopyField(persona->navigator_platform, "Win32");
    CopyField(persona->ua_string,
              std::string("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/") +
                  kDefaultMajorVersion + ".0.0.0 Safari/537.36");
    persona->scrollbar_width = 17;  // Windows classic scrollbar width
    CopyField(persona->color_gamut, "srgb");
    persona->audio_sample_rate = 48000;
    persona->audio_max_channel_count = 2;
    persona->audio_output_latency = 0.01;
  }

  // Apply the coherent BrowserForge device tuple atomically.
  persona->screen_width = entry->screen_width;
  persona->screen_height = entry->screen_height;
  persona->avail_width = entry->avail_width;
  persona->avail_height = entry->avail_height;
  persona->avail_top = entry->avail_top;
  persona->avail_left = 0;
  persona->device_pixel_ratio = entry->device_pixel_ratio;
  persona->outer_width_delta = entry->outer_width_delta;
  persona->outer_height_delta = entry->outer_height_delta;
  persona->hardware_concurrency = entry->hardware_concurrency;
  persona->device_memory = entry->device_memory;
  persona->js_heap_size_limit = DeriveJsHeapLimitForMemory(entry->device_memory);

  persona->gpu_profile_id = MapRendererToGpuProfileId(canonical_os, entry->webgl_vendor);
  CopyField(persona->webgl_vendor, entry->webgl_vendor);
  CopyField(persona->webgl_renderer, entry->webgl_renderer);
  CopyField(persona->webgpu_vendor, entry->webgpu_vendor);
  CopyField(persona->webgpu_architecture, entry->webgpu_architecture);
  CopyField(persona->webgpu_device, entry->webgpu_device);
  CopyField(persona->webgpu_description, entry->webgpu_description);
  persona->webgpu_subgroup_min_size = entry->webgpu_subgroup_min_size;
  persona->webgpu_subgroup_max_size = entry->webgpu_subgroup_max_size;
  persona->webgpu_max_buffer_size =
      static_cast<uint64_t>(entry->webgpu_max_buffer_mb) * 1024ULL * 1024ULL;
}

void ReseedPersona(KuromiumPersona* persona, uint64_t new_seed) {
  if (new_seed == 0) {
    new_seed = base::RandUint64();
    if (new_seed == 0) new_seed = 77889911ULL;
  }
  persona->seed = new_seed;
  persona->canvas_seed =
      (persona->noise_enabled && !persona->hardware_gpu_mode)
          ? Mix64(new_seed ^ 0x43414E56ULL)
          : 0ULL;
  persona->webgl_seed =
      (persona->noise_enabled && !persona->hardware_gpu_mode)
          ? Mix64(new_seed ^ 0x57474C32ULL)
          : 0ULL;
  // RFC-0001 GAP-S02 & GAP-S03: Audio & ClientRects noise default OFF so
  // stock Chrome population invariants hold cleanly unless explicitly enabled.
  persona->audio_seed =
      persona->audio_noise_enabled ? Mix64(new_seed ^ 0x41554449ULL) : 0ULL;
  persona->rects_seed =
      persona->rects_noise_enabled ? Mix64(new_seed ^ 0x52454354ULL) : 0ULL;

  // Realistic non-zero desktop window coordinates (small offset or maximized 0,0).
  const uint64_t h_pos = Mix64(new_seed ^ 0x504F53ULL);
  if ((h_pos & 3ULL) == 0) {
    persona->window_screen_x = 0;
    persona->window_screen_y = (persona->OsFamily() == "macOS") ? 38 : 0;
  } else {
    persona->window_screen_x = static_cast<int32_t>((h_pos % 96ULL) + 8);
    persona->window_screen_y = static_cast<int32_t>(((h_pos >> 8) % 48ULL) + 8);
  }
  // Realistic desktop broadband network profile.
  constexpr std::array<uint32_t, 3> kRtts = {50, 50, 100};
  persona->network_rtt_ms = kRtts[Mix64(new_seed ^ 0x4E4554ULL) % kRtts.size()];
  persona->network_downlink_mbps = 10.0f;
  CopyField(persona->network_effective_type, "4g");
  persona->battery_charging = 1;
  persona->battery_level = 1.0f;
  persona->max_touch_points = 0;
}

KuromiumPersona BuildDefaultPersona(uint64_t seed) {
  KuromiumPersona p;
  ReseedPersona(&p, seed);
  ApplyOsPresetToPersona(&p, "Windows", p.seed);
  CopyField(p.languages, "en-US,en");
  CopyField(p.accept_language, BuildAcceptLanguageHeader("en-US,en"));
  CopyField(p.keyboard_layout, DeriveKeyboardLayoutFromLanguages("en-US,en"));
  CopyField(p.timezone, "America/New_York");
  CopyField(p.webrtc_policy, "disable_non_proxied_udp");
  CopyField(p.webrtc_public_ip, "");
  return p;
}

KuromiumPersona BuildPersonaFromCommandLine(const base::CommandLine& cmd) {
  uint64_t seed = LoadOrCreateProfileSeed(cmd);
  KuromiumPersona p = BuildDefaultPersona(seed);

  if (cmd.HasSwitch("kuromium-disable")) {
    p.enabled = 0;
    return p;
  }

  // Hardware GPU mode check before noise seeding (RFC GAP-S03).
  if (auto gm = GetFlag(cmd, "kuromium-gpu-mode")) {
    std::string lower = base::ToLowerASCII(*gm);
    if (lower == "hardware" || lower == "hw") {
      p.hardware_gpu_mode = 1;
      p.canvas_seed = 0;
      p.webgl_seed = 0;
    }
  }

  // OS preset first so individual flags or persona file can override fields.
  if (auto os_flag = GetFlag(cmd, "kuromium-os", "fingerprint-platform")) {
    ApplyOsPresetToPersona(&p, *os_flag, seed);
  } else if (auto ua_plat = GetFlag(cmd, "kuromium-ua-platform", "uxr-ua-platform")) {
    ApplyOsPresetToPersona(&p, *ua_plat, seed);
  }

  // Optional BrowserForge / external JSON persona file loaded at tick 0.
  if (auto pfile = GetFlag(cmd, "kuromium-persona-file")) {
    base::FilePath fp = base::FilePath::FromUTF8Unsafe(*pfile);
    std::string content;
    if (base::ReadFileToString(fp, &content)) {
      ParsePersonaJsonOverrides(content, &p);
      if (base::EndsWith(*pfile, ".kuromium-tmp.json")) {
        base::DeleteFile(fp);
      }
    }
  }

  if (auto v = GetFlag(cmd, "kuromium-platform", "uxr-platform")) {
    CopyField(p.navigator_platform, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-platform", "uxr-ua-platform")) {
    CopyField(p.ua_platform, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-platform-version", "uxr-ua-platform-version")) {
    CopyField(p.ua_platform_version, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-arch", "uxr-ua-arch")) {
    CopyField(p.ua_architecture, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-bitness", "uxr-ua-bitness")) {
    CopyField(p.ua_bitness, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-brand", "uxr-ua-brand")) {
    CopyField(p.ua_brand, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-os", "uxr-ua-os")) {
    CopyField(p.ua_string,
              std::string("Mozilla/5.0 (") + *v +
                  ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/" +
                  std::string(p.UaMajorVersion()) + ".0.0.0 Safari/537.36");
  }
  if (auto v = GetFlag(cmd, "kuromium-ua-string")) {
    CopyField(p.ua_string, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-hw-concurrency", "uxr-hw-concurrency")) {
    unsigned n = 0;
    if (base::StringToUint(*v, &n) && n >= 2 && n <= 64) {
      p.hardware_concurrency = n;
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-device-memory", "uxr-device-memory")) {
    double mem = 0;
    if (base::StringToDouble(*v, &mem) && mem >= 0.5 && mem <= 64.0) {
      p.device_memory = static_cast<float>(std::min(mem, 8.0));
      p.js_heap_size_limit = DeriveJsHeapLimitForMemory(p.device_memory);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-gpu-profile")) {
    unsigned id = 0;
    if (base::StringToUint(*v, &id)) {
      ApplyGpuProfileToPersona(&p, id);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-webgl-vendor", "uxr-webgl-vendor")) {
    CopyField(p.webgl_vendor, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-webgl-renderer", "uxr-webgl-renderer")) {
    CopyField(p.webgl_renderer, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-webgpu-vendor", "uxr-webgpu-vendor")) {
    CopyField(p.webgpu_vendor, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-webgpu-architecture", "uxr-webgpu-architecture")) {
    CopyField(p.webgpu_architecture, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-webgpu-description", "uxr-webgpu-description")) {
    CopyField(p.webgpu_description, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-canvas-seed", "uxr-canvas-seed")) {
    uint64_t s = 0;
    if (base::StringToUint64(*v, &s)) p.canvas_seed = s;
  }
  if (auto v = GetFlag(cmd, "kuromium-audio-seed", "uxr-audio-seed")) {
    uint64_t s = 0;
    if (base::StringToUint64(*v, &s)) {
      p.audio_seed = s;
      p.audio_noise_enabled = (s != 0) ? 1 : 0;
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-audio-noise")) {
    std::string lower = base::ToLowerASCII(*v);
    p.audio_noise_enabled = (lower == "on" || lower == "1" || lower == "true") ? 1 : 0;
    p.audio_seed = p.audio_noise_enabled ? Mix64(p.seed ^ 0x41554449ULL) : 0ULL;
  }
  if (auto v = GetFlag(cmd, "kuromium-rects-noise")) {
    std::string lower = base::ToLowerASCII(*v);
    p.rects_noise_enabled = (lower == "on" || lower == "1" || lower == "true") ? 1 : 0;
    p.rects_seed = p.rects_noise_enabled ? Mix64(p.seed ^ 0x52454354ULL) : 0ULL;
  }
  if (auto v = GetFlag(cmd, "kuromium-timezone", "uxr-timezone")) {
    CopyField(p.timezone, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-languages", "uxr-languages")) {
    CopyField(p.languages, *v);
    CopyField(p.accept_language, BuildAcceptLanguageHeader(*v));
    CopyField(p.keyboard_layout, DeriveKeyboardLayoutFromLanguages(*v));
  }
  if (auto v = GetFlag(cmd, "kuromium-keyboard-layout")) {
    CopyField(p.keyboard_layout, base::ToLowerASCII(*v));
  }
  if (auto v = GetFlag(cmd, "kuromium-color-scheme", "uxr-color-scheme")) {
    std::string lower = base::ToLowerASCII(*v);
    p.prefers_dark_mode = (lower == "dark") ? 1 : 0;
  }
  if (auto v = GetFlag(cmd, "kuromium-screen-width", "uxr-screen-width")) {
    int w = 0;
    if (base::StringToInt(*v, &w) && w >= 640 && w <= 7680) {
      p.screen_width = w;
      p.avail_width = w;
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-screen-height", "uxr-screen-height")) {
    int h = 0;
    if (base::StringToInt(*v, &h) && h >= 480 && h <= 4320) {
      p.screen_height = h;
      p.avail_height = (p.OsFamily() == "macOS") ? (h - 82) : (h - 40);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-dpr")) {
    double dpr = 0;
    if (base::StringToDouble(*v, &dpr) && dpr >= 0.5 && dpr <= 4.0) {
      p.device_pixel_ratio = static_cast<float>(dpr);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-network-rtt")) {
    unsigned rtt = 0;
    if (base::StringToUint(*v, &rtt) && rtt <= 2000) p.network_rtt_ms = rtt;
  }
  if (auto v = GetFlag(cmd, "kuromium-network-downlink")) {
    double dl = 0;
    if (base::StringToDouble(*v, &dl) && dl > 0.0 && dl <= 100.0) {
      p.network_downlink_mbps = static_cast<float>(dl);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-webrtc-policy", "uxr-webrtc-policy")) {
    CopyField(p.webrtc_policy, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-webrtc-ip", "fingerprint-webrtc-ip")) {
    CopyField(p.webrtc_public_ip, *v);
  }
  if (cmd.HasSwitch("kuromium-ipv4-only")) {
    p.ipv4_only = 1;
  }
  if (cmd.HasSwitch("kuromium-socks5-udp")) {
    p.socks5_udp = 1;
  }
  if (auto v = GetFlag(cmd, "kuromium-noise-mode")) {
    std::string mode = base::ToLowerASCII(*v);
    if (mode == "off" || mode == "none" || mode == "stock" || mode == "stock-parity") {
      p.noise_enabled = 0;
      p.canvas_seed = 0;
      p.audio_seed = 0;
      p.webgl_seed = 0;
      p.rects_seed = 0;
    } else if (mode == "deterministic") {
      p.noise_enabled = 1;
      p.canvas_seed = Mix64(p.seed ^ 0x43414E56ULL);
      p.webgl_seed = Mix64(p.seed ^ 0x57474C32ULL);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-geo")) {
    size_t c1 = v->find(',');
    if (c1 != std::string::npos) {
      size_t c2 = v->find(',', c1 + 1);
      double lat = 0.0, lon = 0.0, acc = 50.0;
      std::string s_lat = v->substr(0, c1);
      std::string s_lon = (c2 == std::string::npos) ? v->substr(c1 + 1)
                                                    : v->substr(c1 + 1, c2 - c1 - 1);
      if (base::StringToDouble(s_lat, &lat) && base::StringToDouble(s_lon, &lon) &&
          lat >= -90.0 && lat <= 90.0 && lon >= -180.0 && lon <= 180.0) {
        if (c2 != std::string::npos) {
          double parsed_acc = 50.0;
          if (base::StringToDouble(v->substr(c2 + 1), &parsed_acc) && parsed_acc > 0.0) {
            acc = parsed_acc;
          }
        }
        p.geo_enabled = 1;
        p.geo_latitude = lat;
        p.geo_longitude = lon;
        p.geo_accuracy = acc;
      }
    }
  }

  return p;
}

bool ParsePersonaJsonOverrides(std::string_view json_str,
                               KuromiumPersona* persona) {
  auto parsed = base::JSONReader::ReadDict(
      json_str, base::JSON_PARSE_CHROMIUM_EXTENSIONS);
  if (!parsed.has_value()) {
    return false;
  }
  const auto& d = *parsed;

  if (auto seed_val = d.FindDouble("seed")) {
    ReseedPersona(persona, static_cast<uint64_t>(*seed_val));
  }
  if (const std::string* os = d.FindString("os")) {
    ApplyOsPresetToPersona(persona, *os, persona->seed);
  }
  if (const std::string* ua = d.FindString("uaString")) {
    CopyField(persona->ua_string, *ua);
  }
  if (const std::string* plat = d.FindString("navigatorPlatform")) {
    CopyField(persona->navigator_platform, *plat);
  }
  if (const std::string* ua_plat = d.FindString("uaPlatform")) {
    CopyField(persona->ua_platform, *ua_plat);
  }
  if (const std::string* ua_pv = d.FindString("uaPlatformVersion")) {
    CopyField(persona->ua_platform_version, *ua_pv);
  }
  if (const std::string* ua_arch = d.FindString("uaArchitecture")) {
    // Enforce host-architecture consistency (GAP-D06).
    const bool is_arm_host = (HostArchString() == "arm64");
    if ((is_arm_host && *ua_arch == "arm") || (!is_arm_host && *ua_arch == "x86")) {
      CopyField(persona->ua_architecture, *ua_arch);
    }
  }
  if (auto cores = d.FindInt("hardwareConcurrency")) {
    if (*cores >= 2 && *cores <= 64) {
      persona->hardware_concurrency = static_cast<uint32_t>(*cores);
    }
  }
  if (auto mem = d.FindDouble("deviceMemory")) {
    if (*mem >= 0.5 && *mem <= 64.0) {
      persona->device_memory = static_cast<float>(std::min(*mem, 8.0));
      persona->js_heap_size_limit = DeriveJsHeapLimitForMemory(persona->device_memory);
    }
  }
  if (auto heap = d.FindDouble("jsHeapSizeLimit")) {
    if (*heap >= 256e6 && *heap <= 8589934592.0) {
      persona->js_heap_size_limit = static_cast<uint64_t>(*heap);
    }
  }
  if (auto gpu_id = d.FindInt("gpuProfileId")) {
    ApplyGpuProfileToPersona(persona, static_cast<uint32_t>(*gpu_id));
  }
  if (const std::string* v = d.FindString("webglVendor")) {
    CopyField(persona->webgl_vendor, *v);
  }
  if (const std::string* v = d.FindString("webglRenderer")) {
    CopyField(persona->webgl_renderer, *v);
  }
  if (const std::string* v = d.FindString("webgpuVendor")) {
    CopyField(persona->webgpu_vendor, *v);
  }
  if (const std::string* v = d.FindString("webgpuArchitecture")) {
    CopyField(persona->webgpu_architecture, *v);
  }
  if (const std::string* v = d.FindString("webgpuDevice")) {
    CopyField(persona->webgpu_device, *v);
  }
  if (const std::string* v = d.FindString("webgpuDescription")) {
    CopyField(persona->webgpu_description, *v);
  }
  if (auto v = d.FindInt("webgpuSubgroupMinSize")) {
    if (*v >= 4 && *v <= 64) persona->webgpu_subgroup_min_size = static_cast<uint32_t>(*v);
  }
  if (auto v = d.FindInt("webgpuSubgroupMaxSize")) {
    if (*v >= 4 && *v <= 128) persona->webgpu_subgroup_max_size = static_cast<uint32_t>(*v);
  }
  if (const std::string* v = d.FindString("timezone")) {
    CopyField(persona->timezone, *v);
  }
  if (const std::string* v = d.FindString("languages")) {
    CopyField(persona->languages, *v);
    CopyField(persona->accept_language, BuildAcceptLanguageHeader(*v));
    CopyField(persona->keyboard_layout, DeriveKeyboardLayoutFromLanguages(*v));
  }
  if (const std::string* v = d.FindString("keyboardLayout")) {
    CopyField(persona->keyboard_layout, base::ToLowerASCII(*v));
  }
  if (auto w = d.FindInt("screenWidth")) {
    if (*w >= 640 && *w <= 7680) {
      persona->screen_width = *w;
      persona->avail_width = *w;
    }
  }
  if (auto h = d.FindInt("screenHeight")) {
    if (*h >= 480 && *h <= 4320) {
      persona->screen_height = *h;
      persona->avail_height =
          (persona->OsFamily() == "macOS") ? (*h - 82) : (*h - 40);
    }
  }
  if (auto aw = d.FindInt("availWidth")) {
    if (*aw >= 640 && *aw <= persona->screen_width) persona->avail_width = *aw;
  }
  if (auto ah = d.FindInt("availHeight")) {
    if (*ah >= 400 && *ah <= persona->screen_height) persona->avail_height = *ah;
  }
  if (auto at = d.FindInt("availTop")) {
    if (*at >= 0 && *at <= 120) persona->avail_top = *at;
  }
  if (auto dpr = d.FindDouble("devicePixelRatio")) {
    if (*dpr >= 0.5 && *dpr <= 4.0) {
      persona->device_pixel_ratio = static_cast<float>(*dpr);
    }
  }
  if (auto owd = d.FindInt("outerWidthDelta")) {
    if (*owd >= 0 && *owd <= 64) persona->outer_width_delta = *owd;
  }
  if (auto ohd = d.FindInt("outerHeightDelta")) {
    if (*ohd >= 40 && *ohd <= 200) persona->outer_height_delta = *ohd;
  }
  if (auto sx = d.FindInt("windowScreenX")) {
    if (*sx >= 0 && *sx <= 4096) persona->window_screen_x = *sx;
  }
  if (auto sy = d.FindInt("windowScreenY")) {
    if (*sy >= 0 && *sy <= 2160) persona->window_screen_y = *sy;
  }
  if (auto sb = d.FindInt("scrollbarWidth")) {
    if (*sb >= 0 && *sb <= 24) persona->scrollbar_width = *sb;
  }
  if (const std::string* cg = d.FindString("colorGamut")) {
    CopyField(persona->color_gamut, base::ToLowerASCII(*cg));
  }
  if (auto dark = d.FindBool("prefersDarkMode")) {
    persona->prefers_dark_mode = *dark ? 1 : 0;
  }
  if (const std::string* v = d.FindString("webrtcPolicy")) {
    CopyField(persona->webrtc_policy, *v);
  }
  if (const std::string* v = d.FindString("webrtcPublicIp")) {
    CopyField(persona->webrtc_public_ip, *v);
  }
  if (auto v = d.FindBool("ipv4Only")) {
    persona->ipv4_only = *v ? 1 : 0;
  }
  if (auto v = d.FindBool("hardwareGpuMode")) {
    persona->hardware_gpu_mode = *v ? 1 : 0;
    if (persona->hardware_gpu_mode) {
      persona->canvas_seed = 0;
      persona->webgl_seed = 0;
    }
  }
  if (auto v = d.FindBool("audioNoiseEnabled")) {
    persona->audio_noise_enabled = *v ? 1 : 0;
    persona->audio_seed = *v ? Mix64(persona->seed ^ 0x41554449ULL) : 0ULL;
  }
  if (auto v = d.FindBool("rectsNoiseEnabled")) {
    persona->rects_noise_enabled = *v ? 1 : 0;
    persona->rects_seed = *v ? Mix64(persona->seed ^ 0x52454354ULL) : 0ULL;
  }
  if (const std::string* mode = d.FindString("noiseMode")) {
    std::string lower = base::ToLowerASCII(*mode);
    if (lower == "off" || lower == "none" || lower == "stock" || lower == "stock-parity") {
      persona->noise_enabled = 0;
      persona->canvas_seed = 0;
      persona->audio_seed = 0;
      persona->webgl_seed = 0;
      persona->rects_seed = 0;
    } else {
      persona->noise_enabled = 1;
      persona->canvas_seed = Mix64(persona->seed ^ 0x43414E56ULL);
      persona->webgl_seed = Mix64(persona->seed ^ 0x57474C32ULL);
    }
  }
  if (auto rtt = d.FindInt("networkRttMs")) {
    if (*rtt >= 0 && *rtt <= 2000) persona->network_rtt_ms = static_cast<uint32_t>(*rtt);
  }
  if (auto dl = d.FindDouble("networkDownlinkMbps")) {
    if (*dl > 0.0 && *dl <= 100.0) persona->network_downlink_mbps = static_cast<float>(*dl);
  }
  if (const std::string* ect = d.FindString("networkEffectiveType")) {
    CopyField(persona->network_effective_type, *ect);
  }
  if (auto ch = d.FindBool("batteryCharging")) {
    persona->battery_charging = *ch ? 1 : 0;
  }
  if (auto lvl = d.FindDouble("batteryLevel")) {
    if (*lvl >= 0.0 && *lvl <= 1.0) persona->battery_level = static_cast<float>(*lvl);
  }
  if (auto lat = d.FindDouble("geoLatitude")) {
    persona->geo_latitude = *lat;
    persona->geo_enabled = 1;
  }
  if (auto lon = d.FindDouble("geoLongitude")) {
    persona->geo_longitude = *lon;
    persona->geo_enabled = 1;
  }
  if (auto acc = d.FindDouble("geoAccuracy")) {
    if (*acc > 0.0) persona->geo_accuracy = *acc;
  }
  if (auto geo_en = d.FindBool("geoEnabled")) {
    persona->geo_enabled = *geo_en ? 1 : 0;
  }
  if (auto lat = d.FindDouble("audioOutputLatency")) {
    if (*lat >= 0.0) persona->audio_output_latency = *lat;
  }
  if (auto ch = d.FindInt("audioMaxChannelCount")) {
    if (*ch >= 1 && *ch <= 8) persona->audio_max_channel_count = static_cast<uint32_t>(*ch);
  }
  return true;
}

}  // namespace kuromium
