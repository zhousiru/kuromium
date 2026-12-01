// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/persona.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <optional>
#include <string>
#include <vector>

#include "base/command_line.h"
#include "base/files/file_path.h"
#include "base/files/file_util.h"
#include "base/json/json_reader.h"
#include "base/json/json_writer.h"
#include "base/logging.h"
#include "base/rand_util.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_util.h"
#include "base/values.h"
#include "components/kuromium/gpu_profiles.h"
#include "components/kuromium/noise.h"
#include "components/kuromium/windows_catalog.h"

namespace kuromium {

namespace {

// Must equal CHROMIUM_VERSION.
constexpr char kDefaultMajorVersion[] = "158";
constexpr char kDefaultFullVersion[] = "158.0.8127.88";
constexpr char kWindowsBuild[] = "26100";  // 24H2/25H2 share UA-CH 19.0.0
constexpr char kPersonaRootsFile[] = ".kuromium-persona.json";

#include "components/kuromium/device_catalog.inc"

// Minimal non-Windows presets (out of scope, kept functional).
struct OtherOsEntry {
  const char* os;
  const char* webgl_vendor;
  const char* webgl_renderer;
  const char* webgpu_vendor;
  const char* webgpu_arch;
  GpuVendor vendor;
  int32_t sw, sh, avail_top, avail_h;
  float dpr;
  uint32_t cores;
  float mem;
};
constexpr OtherOsEntry kOtherOs[] = {
    {"macOS", "Google Inc. (Apple)",
     "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)",
     "apple", "metal-3", GpuVendor::kApple, 1440, 900, 38, 818, 2.0f, 8u, 8.0f},
    {"macOS", "Google Inc. (Apple)",
     "ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)",
     "apple", "metal-3", GpuVendor::kApple, 1512, 982, 38, 900, 2.0f, 8u, 16.0f},
    {"Linux", "Google Inc. (Intel)",
     "ANGLE (Intel, Mesa Intel(R) Iris(R) Xe Graphics (ADL GT2), OpenGL 4.6)",
     "intel", "gen-12lp", GpuVendor::kIntel, 1920, 1080, 32, 1048, 1.0f, 8u, 16.0f},
};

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

bool ParseBoolish(std::string_view v) {
  std::string lower = base::ToLowerASCII(v);
  return lower == "1" || lower == "on" || lower == "true" || lower == "yes";
}

// Every macOS catalog entry is Apple Silicon, whose UA-CH architecture is
// "arm"; the CPU architecture stays locked to the host, so macOS personas need
// an arm64 host.
bool OsSupportedOnHost(std::string_view canonical_os) {
  return canonical_os != "macOS" || HostArchString() == "arm64";
}

std::string CanonicalOs(std::string_view os_name) {
  std::string lower = base::ToLowerASCII(os_name);
  if (lower == "macos" || lower == "mac" || lower == "darwin") return "macOS";
  if (lower == "linux") return "Linux";
  return "Windows";
}

uint64_t LoadOrCreateProfileSeed(const base::CommandLine& cmd) {
  if (auto seed_str = GetFlag(cmd, "kuromium-seed", "fingerprint")) {
    uint64_t parsed = 0;
    if (base::StringToUint64(*seed_str, &parsed) && parsed != 0) {
      return parsed;
    }
    return HashOrigin(*seed_str);
  }
  // Persistent profile seed.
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

void ApplyNoiseSeeds(KuromiumPersona* p) {
  const bool canvas_noise = p->noise_enabled && !p->hardware_gpu_mode;
  p->canvas_seed = canvas_noise ? Mix64(p->seed ^ 0x43414E56ULL) : 0ULL;
  p->webgl_seed = canvas_noise ? Mix64(p->seed ^ 0x57474C32ULL) : 0ULL;
  p->audio_seed = p->audio_noise_enabled ? Mix64(p->seed ^ 0x41554449ULL) : 0ULL;
  p->rects_seed = p->rects_noise_enabled ? Mix64(p->seed ^ 0x52454354ULL) : 0ULL;
}

// Deterministic per-root draw in [0, 100).
uint32_t Draw(uint64_t seed, uint64_t salt) {
  return static_cast<uint32_t>(Mix64(seed ^ salt) % 100ULL);
}

bool EntryAllowedInSwiftShader(const DeviceCatalogEntry& e) {
  return e.vendor == GpuVendor::kIntel && e.integrated;
}

int SelectWindowsEntry(const KuromiumPersona& p, const SampleConstraints& c) {
  const int n = static_cast<int>(std::size(kWindowsDeviceCatalog));
  // CPU-rendered personas only claim low-end Intel iGPUs, whatever else is
  // asked for (an explicit index or relaxed constraints never bypass it).
  auto allowed = [&](int i) {
    return p.hardware_gpu_mode || EntryAllowedInSwiftShader(kWindowsDeviceCatalog[i]);
  };
  if (c.catalog_index >= 0 && c.catalog_index < n && allowed(c.catalog_index)) {
    return c.catalog_index;
  }
  // Relax DPR first, then device class.
  for (int relax = 0; relax < 3; ++relax) {
    std::vector<int> candidates;
    for (int i = 0; i < n; ++i) {
      const auto& e = kWindowsDeviceCatalog[i];
      if (!allowed(i)) {
        continue;
      }
      if (relax < 1 &&
          std::fabs(e.device_pixel_ratio - c.device_pixel_ratio) > 0.01f) {
        continue;
      }
      if (relax < 2 && c.device_class >= 0 &&
          static_cast<int>(e.laptop) != c.device_class) {
        continue;
      }
      candidates.push_back(i);
    }
    if (!candidates.empty()) {
      return candidates[Mix64(p.seed ^ 0xCA7A1060ULL) % candidates.size()];
    }
  }
  return 0;
}

void SetUserAgent(KuromiumPersona* p, std::string_view ua_os) {
  CopyField(p->ua_brand, "Google Chrome");
  CopyField(p->ua_major_version, kDefaultMajorVersion);
  CopyField(p->ua_full_version, kDefaultFullVersion);
  CopyField(p->ua_model, "");
  p->ua_mobile = 0;
  CopyField(p->ua_string, std::string("Mozilla/5.0 (") + std::string(ua_os) +
                              ") AppleWebKit/537.36 (KHTML, like Gecko) Chrome/" +
                              kDefaultMajorVersion + ".0.0.0 Safari/537.36");
}

void DeriveSoftwareRoots(KuromiumPersona* p) {
  const bool laptop = p->device_class == 1;
  // BrowserForge real traffic: ~82% webcams, Office fonts ~0.7-0.8 (Agency FB /
  // Monotype Corsiva / Haettenschweiler presence), Windows Hello on nearly all
  // Microsoft-account sign-ins.
  p->has_webcam = laptop ? 1 : (Draw(p->seed, 0x57454243ULL) < 60 ? 1 : 0);
  p->bluetooth_available =
      laptop ? 1 : (Draw(p->seed, 0x42544C45ULL) < 50 ? 1 : 0);
  p->office_fonts = Draw(p->seed, 0x4F464649ULL) < 75 ? 1 : 0;
  p->windows_hello = Draw(p->seed, 0x48454C4FULL) < 90 ? 1 : 0;
  // Windows Hello key protection (passkey AAGUID). Microsoft lists three
  // Windows Hello authenticators: VBS hardware (9ddd1817-...), TPM hardware
  // (08987058-...) and software (6028b017-...). No install-base split is
  // published, so this follows the defaults: Windows 11 requires TPM 2.0 and
  // turns VBS / memory integrity on by default, Windows 10 keeps TPM keys
  // without VBS.
  {
    int build = 0;
    base::StringToInt(p->OsBuild(), &build);
    p->hello_key_protection = build >= 22000 ? 0 : 1;
  }
  p->prefers_dark_mode = Draw(p->seed, 0x4441524BULL) < 33 ? 1 : 0;
  // Battery: desktops report AC/full; laptops follow BrowserForge's mix
  // (~45% full on AC, 25% charging, 30% discharging).
  p->battery_charging = 1;
  p->battery_level = 1.0f;
  p->battery_discharging_time = 0.0;
  if (laptop) {
    const uint32_t r = Draw(p->seed, 0x42415454ULL);
    const uint32_t lvl =
        20 + static_cast<uint32_t>(Mix64(p->seed ^ 0x4C564CULL) % 79ULL);
    if (r >= 45 && r < 70) {
      p->battery_charging = 1;
      p->battery_level = static_cast<float>(lvl) / 100.0f;
    } else if (r >= 70) {
      p->battery_charging = 0;
      p->battery_level = static_cast<float>(lvl) / 100.0f;
      p->battery_discharging_time = 180.0 * lvl + 600.0;
    }
  }
}

struct RootFlags {
  std::optional<bool> dark;
  std::optional<bool> office;
  std::optional<bool> hello;
  std::optional<bool> webcam;
  std::optional<bool> bluetooth;
};

void ApplyRootFlags(KuromiumPersona* p, const RootFlags& f) {
  if (f.dark) p->prefers_dark_mode = *f.dark ? 1 : 0;
  if (f.office) p->office_fonts = *f.office ? 1 : 0;
  if (f.hello) p->windows_hello = *f.hello ? 1 : 0;
  if (f.webcam) p->has_webcam = *f.webcam ? 1 : 0;
  if (f.bluetooth) p->bluetooth_available = *f.bluetooth ? 1 : 0;
}

void DeriveWebrtcPolicy(KuromiumPersona* p, bool explicit_policy) {
  if (explicit_policy) return;
  // the only root for WebRTC routing is the egress. Without a
  // proxy Chrome's default policy (mDNS host + real srflx) is the population
  // norm; behind a proxy that cannot carry UDP, non-proxied UDP is disabled.
  CopyField(p->webrtc_policy,
            p->proxied ? "disable_non_proxied_udp" : "default");
}

}  // namespace

std::string_view HostArchString() {
#if defined(__aarch64__) || defined(_M_ARM64)
  return "arm64";
#else
  return "x86_64";
#endif
}

std::string DeriveUiLocaleFromLanguages(std::string_view languages) {
  size_t comma = languages.find(',');
  std::string primary((comma == std::string_view::npos)
                          ? languages
                          : languages.substr(0, comma));
  base::TrimWhitespaceASCII(primary, base::TRIM_ALL, &primary);
  if (primary.empty()) return "en-US";
  if (primary.find('-') == std::string::npos) {
    // Windows display languages are always region-qualified.
    static constexpr std::pair<std::string_view, std::string_view> kDefaults[] = {
        {"en", "en-US"}, {"zh", "zh-CN"}, {"ja", "ja-JP"}, {"ko", "ko-KR"},
        {"de", "de-DE"}, {"fr", "fr-FR"}, {"es", "es-ES"}, {"it", "it-IT"},
        {"pt", "pt-BR"}, {"ru", "ru-RU"}, {"nl", "nl-NL"}, {"pl", "pl-PL"},
    };
    for (const auto& [lang, loc] : kDefaults) {
      if (base::EqualsCaseInsensitiveASCII(primary, lang)) {
        return std::string(loc);
      }
    }
  }
  return primary;
}

std::string DeriveKeyboardLayoutFromLanguages(std::string_view languages) {
  std::string primary =
      base::ToLowerASCII(DeriveUiLocaleFromLanguages(languages));
  if (base::StartsWith(primary, "ja")) return "jp";
  if (base::StartsWith(primary, "de")) return "de";
  if (base::StartsWith(primary, "fr")) return "fr";
  if (base::StartsWith(primary, "es")) return "es";
  if (base::StartsWith(primary, "ko")) return "kr";
  if (primary == "en-gb") return "uk";
  return "us";
}

float NormalizeDeviceMemory(double gib) {
  // ApproximatedDeviceMemory: power of two in [2, 32] on desktop.
  static constexpr float kBuckets[] = {2.0f, 4.0f, 8.0f, 16.0f, 32.0f};
  float best = 8.0f;
  double best_d = 1e9;
  for (float b : kBuckets) {
    double d = std::fabs(std::log2(std::max(gib, 0.25)) - std::log2(b));
    if (d < best_d) {
      best_d = d;
      best = b;
    }
  }
  return best;
}

uint64_t DeriveJsHeapLimitForMemory(float device_memory) {
  // V8 Heap::HeapSizeFromPhysicalMemory: old generation = RAM / 4, capped at
  // 4 GiB (pointer-compression cage), plus young generation. Real Chrome 158 on
  // >=16 GiB reports 4395630592 (= 4 GiB + 96 MiB).
  const uint64_t gib = 1024ULL * 1024ULL * 1024ULL;
  const uint64_t mib = 1024ULL * 1024ULL;
  uint64_t old_gen = std::min<uint64_t>(
      static_cast<uint64_t>(static_cast<double>(device_memory) *
                            static_cast<double>(gib)) /
          4,
      4 * gib);
  uint64_t young = old_gen >= 4 * gib   ? 96 * mib
                   : old_gen >= 2 * gib ? 48 * mib
                                        : 24 * mib;
  return old_gen + young;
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

std::string_view KuromiumPersona::OsFamily() const { return FieldView(os_family); }
std::string_view KuromiumPersona::OsBuild() const { return FieldView(os_build); }
std::string_view KuromiumPersona::UiLocale() const { return FieldView(ui_locale); }
std::string_view KuromiumPersona::HelloKeyProtection() const {
  switch (hello_key_protection) {
    case 1:
      return "tpm";
    case 2:
      return "software";
    default:
      return "vbs";
  }
}
std::string_view KuromiumPersona::WebAuthnAaguid() const {
  switch (hello_key_protection) {
    case 1:
      return "08987058-cadc-4b81-b6e1-30de50dcbe96";  // Windows Hello Hardware
    case 2:
      return "6028b017-b1d4-4c02-b4b3-afcdafc96bb2";  // Windows Hello Software
    default:
      return "9ddd1817-af5a-4672-a2b9-3e3dd95000a9";  // Windows Hello VBS Hardware
  }
}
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
std::string_view KuromiumPersona::Timezone() const { return FieldView(timezone); }
std::string_view KuromiumPersona::ColorGamut() const { return FieldView(color_gamut); }
std::string_view KuromiumPersona::KeyboardLayout() const { return FieldView(keyboard_layout); }
std::string_view KuromiumPersona::WebrtcPolicy() const { return FieldView(webrtc_policy); }
std::string_view KuromiumPersona::WebrtcPublicIp() const { return FieldView(webrtc_public_ip); }

void DeriveLocaleFields(KuromiumPersona* p) {
  if (p->Languages().empty()) {
    CopyField(p->languages, "en-US,en");
  }
  std::string langs(p->Languages());
  if (p->UiLocale().empty()) {
    CopyField(p->ui_locale, DeriveUiLocaleFromLanguages(langs));
  }
  CopyField(p->accept_language, BuildAcceptLanguageHeader(langs));
  if (p->KeyboardLayout().empty()) {
    CopyField(p->keyboard_layout, DeriveKeyboardLayoutFromLanguages(langs));
  }
}

void SamplePersona(KuromiumPersona* p, const SampleConstraints& c) {
  const std::string os = CanonicalOs(c.os);
  const bool is_arm_host = (HostArchString() == "arm64");
  CopyField(p->os_family, os);
  CopyField(p->ua_architecture, is_arm_host ? "arm" : "x86");
  CopyField(p->ua_bitness, "64");
  CopyField(p->color_gamut, "srgb");
  p->color_depth = 24;
  p->avail_left = 0;
  p->max_touch_points = 0;
  p->audio_sample_rate = 48000;
  p->audio_max_channel_count = 2;
  p->window_maximized = 1;
  p->window_screen_x = 0;
  p->window_screen_y = 0;

  if (os == "Windows") {
    const int idx = SelectWindowsEntry(*p, c);
    const DeviceCatalogEntry& e = kWindowsDeviceCatalog[idx];
    p->catalog_version = kDeviceCatalogVersion;
    p->catalog_index = idx;
    CopyField(p->os_build, kWindowsBuild);
    CopyField(p->ua_platform, "Windows");
    CopyField(p->ua_platform_version,
              WindowsPlatformVersionForBuild(kWindowsBuild));
    CopyField(p->navigator_platform, "Win32");
    SetUserAgent(p, "Windows NT 10.0; Win64; x64");
    CopyField(p->webgl_vendor, e.webgl_vendor);
    CopyField(p->webgl_renderer, e.webgl_renderer);
    p->gpu_vendor = static_cast<uint8_t>(e.vendor);
    p->gpu_integrated = e.integrated ? 1 : 0;
    CopyField(p->webgpu_vendor, e.vendor == GpuVendor::kNvidia ? "nvidia"
                                : e.vendor == GpuVendor::kAmd  ? "amd"
                                                               : "intel");
    CopyField(p->webgpu_architecture, e.webgpu_architecture);
    p->device_class = e.laptop ? 1 : 0;
    p->screen_width = e.screen_width;
    p->screen_height = e.screen_height;
    p->avail_width = e.screen_width;
    p->avail_height = e.screen_height - e.taskbar_height;
    p->avail_top = 0;
    p->device_pixel_ratio = e.device_pixel_ratio;
    p->hardware_concurrency = e.hardware_concurrency;
    p->device_memory = NormalizeDeviceMemory(e.device_memory);
    // Maximized Windows Chrome: outer == avail; tab strip + toolbar = 87 DIP.
    p->outer_width_delta = 0;
    p->outer_height_delta = 87;
    p->scrollbar_width = 15;  // Fluent scrollbars on Windows 10/11 (IS_WIN).
    p->audio_output_latency = 0.04;
  } else {
    const bool mac = os == "macOS";
    std::vector<const OtherOsEntry*> pool;
    for (const auto& e : kOtherOs) {
      if (os == e.os) pool.push_back(&e);
    }
    const OtherOsEntry& e =
        *pool[Mix64(p->seed ^ 0xCA7A1061ULL) % pool.size()];
    p->catalog_version = 0;
    p->catalog_index = -1;
    CopyField(p->os_build, "");
    CopyField(p->ua_platform, mac ? "macOS" : "Linux");
    CopyField(p->ua_platform_version, mac ? "14.6.1" : "6.8.0");
    CopyField(p->navigator_platform,
              mac ? "MacIntel"
                  : (is_arm_host ? "Linux aarch64" : "Linux x86_64"));
    SetUserAgent(p, mac ? "Macintosh; Intel Mac OS X 10_15_7"
                        : "X11; Linux x86_64");
    CopyField(p->webgl_vendor, e.webgl_vendor);
    CopyField(p->webgl_renderer, e.webgl_renderer);
    p->gpu_vendor = static_cast<uint8_t>(e.vendor);
    p->gpu_integrated = 1;
    CopyField(p->webgpu_vendor, e.webgpu_vendor);
    CopyField(p->webgpu_architecture, e.webgpu_arch);
    p->device_class = mac ? 1 : 0;
    p->screen_width = e.sw;
    p->screen_height = e.sh;
    p->avail_width = e.sw;
    p->avail_height = e.avail_h;
    p->avail_top = e.avail_top;
    p->device_pixel_ratio = e.dpr;
    p->hardware_concurrency = e.cores;
    p->device_memory = e.mem;
    p->outer_width_delta = 0;
    p->outer_height_delta = mac ? 88 : 85;
    p->scrollbar_width = mac ? 0 : 15;
    if (mac) CopyField(p->color_gamut, "p3");
    p->audio_output_latency = mac ? 0.005333 : 0.02;
  }
  p->js_heap_size_limit = DeriveJsHeapLimitForMemory(p->device_memory);
  const GpuProfile gpu = GetGpuProfile(*p);
  p->webgpu_subgroup_min_size = gpu.webgpu_subgroup_min_size;
  p->webgpu_subgroup_max_size = gpu.webgpu_subgroup_max_size;
  DeriveSoftwareRoots(p);
  ApplyNoiseSeeds(p);
  DeriveLocaleFields(p);
}

KuromiumPersona BuildDefaultPersona(uint64_t seed) {
  KuromiumPersona p;
  p.seed = seed != 0 ? seed : 77889911ULL;
  CopyField(p.languages, "en-US,en");
  CopyField(p.timezone, "America/New_York");
  CopyField(p.webrtc_policy, "default");
  SamplePersona(&p, SampleConstraints());
  return p;
}

KuromiumPersona BuildPersonaFromCommandLine(const base::CommandLine& cmd) {
  KuromiumPersona p;
  p.seed = LoadOrCreateProfileSeed(cmd);
  CopyField(p.languages, "en-US,en");
  CopyField(p.timezone, "America/New_York");

  if (cmd.HasSwitch("kuromium-disable")) {
    SamplePersona(&p, SampleConstraints());
    p.enabled = 0;
    return p;
  }

  SampleConstraints constraints;
  RootFlags root_flags;
  if (auto gm = GetFlag(cmd, "kuromium-gpu-mode")) {
    std::string lower = base::ToLowerASCII(*gm);
    p.hardware_gpu_mode = (lower == "hardware" || lower == "hw") ? 1 : 0;
  }
  if (auto os_flag = GetFlag(cmd, "kuromium-os", "fingerprint-platform")) {
    const std::string os = CanonicalOs(*os_flag);
    if (OsSupportedOnHost(os)) {
      constraints.os = os;
    } else {
      LOG(ERROR) << "kuromium: os=" << os
                 << " needs an arm64 host; using a Windows persona";
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-dpr")) {
    double dpr = 0;
    if (base::StringToDouble(*v, &dpr) && dpr >= 1.0 && dpr <= 2.0) {
      constraints.device_pixel_ratio = static_cast<float>(dpr);
    }
  }
  if (auto v = GetFlag(cmd, "kuromium-device-class")) {
    constraints.device_class =
        (*v == "laptop") ? 1 : (*v == "desktop" ? 0 : -1);
  }
  if (auto v = GetFlag(cmd, "kuromium-catalog-index")) {
    int idx = -1;
    if (base::StringToInt(*v, &idx)) constraints.catalog_index = idx;
  }
  if (auto v = GetFlag(cmd, "kuromium-languages", "uxr-languages")) {
    CopyField(p.languages, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-ui-locale")) {
    CopyField(p.ui_locale, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-keyboard-layout")) {
    CopyField(p.keyboard_layout, base::ToLowerASCII(*v));
  }
  if (auto v = GetFlag(cmd, "kuromium-timezone", "uxr-timezone")) {
    CopyField(p.timezone, *v);
  }
  if (auto v = GetFlag(cmd, "kuromium-color-scheme", "uxr-color-scheme")) {
    root_flags.dark = base::ToLowerASCII(*v) == "dark";
  }
  if (auto v = GetFlag(cmd, "kuromium-office-fonts")) root_flags.office = ParseBoolish(*v);
  if (auto v = GetFlag(cmd, "kuromium-windows-hello")) root_flags.hello = ParseBoolish(*v);
  if (auto v = GetFlag(cmd, "kuromium-webcam")) root_flags.webcam = ParseBoolish(*v);
  if (auto v = GetFlag(cmd, "kuromium-bluetooth")) root_flags.bluetooth = ParseBoolish(*v);
  if (auto v = GetFlag(cmd, "kuromium-noise-mode")) {
    std::string mode = base::ToLowerASCII(*v);
    p.noise_enabled = (mode == "off" || mode == "none" || mode == "stock" ||
                       mode == "stock-parity")
                          ? 0
                          : 1;
  }
  if (auto v = GetFlag(cmd, "kuromium-audio-noise")) p.audio_noise_enabled = ParseBoolish(*v);
  if (auto v = GetFlag(cmd, "kuromium-rects-noise")) p.rects_noise_enabled = ParseBoolish(*v);
  if (cmd.HasSwitch("kuromium-ipv4-only")) p.ipv4_only = 1;
  // Egress root: a browser-wide proxy is visible on the command line.
  p.proxied = (cmd.HasSwitch("proxy-server") || cmd.HasSwitch("proxy-pac-url") ||
               cmd.HasSwitch("kuromium-proxied"))
                  ? 1
                  : 0;
  // SOCKS5 UDP ASSOCIATE is not implemented; the former
  // --kuromium-socks5-udp switch is ignored so UDP can never bypass the proxy.
  if (cmd.HasSwitch("kuromium-socks5-udp")) {
    LOG(ERROR) << "kuromium: --kuromium-socks5-udp is not supported; ignored";
  }
  const char* font_mode = std::getenv("KUROMIUM_FONT_MODE");
  p.font_mode_real =
      (font_mode && std::string_view(font_mode) == "real") ? 1 : 0;

  // Persisted identity: keep the same catalog entry across
  // restarts and catalog updates.
  base::FilePath roots_file;
  if (cmd.HasSwitch("user-data-dir")) {
    base::FilePath dir = cmd.GetSwitchValuePath("user-data-dir");
    if (!dir.empty()) {
      roots_file = dir.AppendASCII(kPersonaRootsFile);
      std::string content;
      if (constraints.catalog_index < 0 &&
          base::ReadFileToString(roots_file, &content)) {
        if (auto d = base::JSONReader::ReadDict(
                content, base::JSON_PARSE_CHROMIUM_EXTENSIONS)) {
          const std::string* renderer = d->FindString("webglRenderer");
          std::optional<int> index = d->FindInt("catalogIndex");
          std::optional<double> dpr = d->FindDouble("devicePixelRatio");
          std::optional<int> cores = d->FindInt("hardwareConcurrency");
          std::optional<int> sw = d->FindInt("screenWidth");
          const int n = static_cast<int>(std::size(kWindowsDeviceCatalog));
          auto matches = [&](int i) {
            const auto& e = kWindowsDeviceCatalog[i];
            return renderer && *renderer == e.webgl_renderer &&
                   (!dpr || std::fabs(*dpr - e.device_pixel_ratio) < 0.01) &&
                   (!cores ||
                    static_cast<uint32_t>(*cores) == e.hardware_concurrency) &&
                   (!sw || *sw == e.screen_width);
          };
          if (index && *index >= 0 && *index < n && matches(*index)) {
            constraints.catalog_index = *index;
          } else {
            for (int i = 0; i < n; ++i) {
              if (matches(i)) {
                constraints.catalog_index = i;
                break;
              }
            }
          }
          if (const std::string* os = d->FindString("os")) {
            if (!cmd.HasSwitch("kuromium-os") &&
                OsSupportedOnHost(CanonicalOs(*os))) {
              constraints.os = CanonicalOs(*os);
            }
          }
        }
      }
    }
  }

  SamplePersona(&p, constraints);
  ApplyRootFlags(&p, root_flags);

  // Root-only JSON persona file (SDK `persona=` overrides).
  if (auto pfile = GetFlag(cmd, "kuromium-persona-file")) {
    base::FilePath fp = base::FilePath::FromUTF8Unsafe(*pfile);
    std::string content;
    if (base::ReadFileToString(fp, &content)) {
      std::vector<std::string> rejected;
      if (!ParsePersonaJsonOverrides(content, &p, &rejected)) {
        LOG(ERROR) << "kuromium: persona file rejected (derived/unknown keys: "
                   << base::JoinString(rejected, ",") << ")";
      }
      if (base::EndsWith(*pfile, ".kuromium-tmp.json")) {
        base::DeleteFile(fp);
      }
    }
  }

  if (auto v = GetFlag(cmd, "kuromium-webrtc-ip", "fingerprint-webrtc-ip")) {
    CopyField(p.webrtc_public_ip, *v);
  }
  const auto policy_flag =
      GetFlag(cmd, "kuromium-webrtc-policy", "uxr-webrtc-policy");
  if (policy_flag) {
    CopyField(p.webrtc_policy, *policy_flag);
  }
  DeriveWebrtcPolicy(&p, policy_flag.has_value());
  if (auto v = GetFlag(cmd, "kuromium-geo")) {
    std::vector<std::string> parts;
    size_t start = 0;
    while (start <= v->size()) {
      size_t c = v->find(',', start);
      parts.push_back(v->substr(
          start, c == std::string::npos ? std::string::npos : c - start));
      if (c == std::string::npos) break;
      start = c + 1;
    }
    double lat = 0, lon = 0, acc = 50.0;
    if (parts.size() >= 2 && base::StringToDouble(parts[0], &lat) &&
        base::StringToDouble(parts[1], &lon) && std::fabs(lat) <= 90 &&
        std::fabs(lon) <= 180) {
      if (parts.size() >= 3) base::StringToDouble(parts[2], &acc);
      p.geo_enabled = 1;
      p.geo_latitude = lat;
      p.geo_longitude = lon;
      p.geo_accuracy = acc > 0 ? acc : 50.0;
    }
  }

  // Rewrite when missing or stale (schema/catalog version change, index
  // re-resolved after a catalog update, explicit root overrides).
  if (!roots_file.empty()) {
    const std::string roots = SerializePersonaRoots(p);
    std::string current;
    if (!base::ReadFileToString(roots_file, &current) || current != roots) {
      base::WriteFile(roots_file, roots);
    }
  }
  return p;
}

std::string SerializePersonaRoots(const KuromiumPersona& p) {
  base::DictValue d;
  d.Set("schemaVersion", static_cast<int>(KuromiumPersona::kSchemaVersion));
  d.Set("catalogVersion", static_cast<int>(p.catalog_version));
  d.Set("seed", base::NumberToString(p.seed));
  d.Set("os", std::string(p.OsFamily()));
  d.Set("catalogIndex", p.catalog_index);
  d.Set("webglRenderer", std::string(p.WebglRenderer()));
  d.Set("devicePixelRatio", static_cast<double>(p.device_pixel_ratio));
  d.Set("hardwareConcurrency", static_cast<int>(p.hardware_concurrency));
  d.Set("screenWidth", p.screen_width);
  std::string out;
  base::JSONWriter::WriteWithOptions(d, base::JSONWriter::OPTIONS_PRETTY_PRINT,
                                     &out);
  return out;
}

bool ParsePersonaJsonOverrides(std::string_view json_str,
                               KuromiumPersona* persona,
                               std::vector<std::string>* rejected_keys) {
  auto parsed = base::JSONReader::ReadDict(json_str,
                                           base::JSON_PARSE_CHROMIUM_EXTENSIONS);
  if (!parsed.has_value()) {
    return false;
  }
  const auto& d = *parsed;
  // Root variables only. Everything else is derived and must
  // come from SamplePersona(); trying to set it is an error, not a no-op.
  static constexpr std::string_view kRootKeys[] = {
      "scope", "seed", "os", "languages", "uiLocale", "timezone",
      "keyboardLayout", "prefersDarkMode", "colorScheme", "geoLatitude",
      "geoLongitude", "geoAccuracy", "geoEnabled", "webrtcPolicy",
      "webrtcPublicIp", "ipv4Only", "proxied", "noiseMode",
      "audioNoiseEnabled", "rectsNoiseEnabled", "hardwareGpuMode",
      "devicePixelRatio", "deviceClass", "catalogIndex", "officeFonts",
      "windowsHello", "hasWebcam", "bluetoothAvailable",
  };
  std::vector<std::string> bad;
  for (const auto kv : d) {
    if (std::find(std::begin(kRootKeys), std::end(kRootKeys), kv.first) ==
        std::end(kRootKeys)) {
      bad.push_back(kv.first);
    }
  }
  if (const std::string* os = d.FindString("os");
      os && !OsSupportedOnHost(CanonicalOs(*os))) {
    bad.push_back("os=macOS (needs an arm64 host)");
  }
  if (auto idx = d.FindInt("catalogIndex")) {
    const int n = static_cast<int>(std::size(kWindowsDeviceCatalog));
    const bool hw = d.FindBool("hardwareGpuMode").value_or(
        persona->hardware_gpu_mode != 0);
    if (*idx < 0 || *idx >= n) {
      bad.push_back("catalogIndex (out of range)");
    } else if (!hw && !EntryAllowedInSwiftShader(kWindowsDeviceCatalog[*idx])) {
      bad.push_back(
          "catalogIndex (CPU rendering only allows Intel iGPU entries)");
    }
  }
  if (!bad.empty()) {
    if (rejected_keys) *rejected_keys = bad;
    return false;
  }

  KuromiumPersona p = *persona;
  bool resample = false;
  SampleConstraints c;
  c.os = std::string(p.OsFamily());
  c.device_pixel_ratio = p.device_pixel_ratio;
  c.catalog_index = p.catalog_index;
  if (const std::string* s = d.FindString("seed")) {
    uint64_t v = 0;
    if (base::StringToUint64(*s, &v) && v) {
      p.seed = v;
      resample = true;
      c.catalog_index = -1;
    }
  } else if (auto v = d.FindDouble("seed")) {
    p.seed = static_cast<uint64_t>(*v);
    resample = true;
    c.catalog_index = -1;
  }
  if (const std::string* os = d.FindString("os")) {
    c.os = CanonicalOs(*os);
    c.catalog_index = -1;
    resample = true;
  }
  if (auto v = d.FindBool("hardwareGpuMode")) {
    p.hardware_gpu_mode = *v ? 1 : 0;
    c.catalog_index = -1;
    resample = true;
  }
  if (auto v = d.FindDouble("devicePixelRatio")) {
    c.device_pixel_ratio = static_cast<float>(*v);
    c.catalog_index = -1;
    resample = true;
  }
  if (const std::string* v = d.FindString("deviceClass")) {
    c.device_class = (*v == "laptop") ? 1 : 0;
    c.catalog_index = -1;
    resample = true;
  }
  if (auto v = d.FindInt("catalogIndex")) {
    c.catalog_index = *v;
    resample = true;
  }
  if (const std::string* v = d.FindString("noiseMode")) {
    std::string lower = base::ToLowerASCII(*v);
    p.noise_enabled = (lower == "off" || lower == "none" || lower == "stock" ||
                       lower == "stock-parity")
                          ? 0
                          : 1;
  }
  if (auto v = d.FindBool("audioNoiseEnabled")) p.audio_noise_enabled = *v;
  if (auto v = d.FindBool("rectsNoiseEnabled")) p.rects_noise_enabled = *v;
  if (const std::string* v = d.FindString("languages")) {
    CopyField(p.languages, *v);
    CopyField(p.ui_locale, "");
    CopyField(p.keyboard_layout, "");
  }
  if (const std::string* v = d.FindString("uiLocale")) CopyField(p.ui_locale, *v);
  if (const std::string* v = d.FindString("keyboardLayout")) {
    CopyField(p.keyboard_layout, base::ToLowerASCII(*v));
  }
  if (const std::string* v = d.FindString("timezone")) CopyField(p.timezone, *v);

  // Software roots must survive a resample when given explicitly.
  RootFlags flags;
  if (auto v = d.FindBool("prefersDarkMode")) flags.dark = *v;
  if (const std::string* v = d.FindString("colorScheme")) flags.dark = (*v == "dark");
  if (auto v = d.FindBool("officeFonts")) flags.office = *v;
  if (auto v = d.FindBool("windowsHello")) flags.hello = *v;
  if (auto v = d.FindBool("hasWebcam")) flags.webcam = *v;
  if (auto v = d.FindBool("bluetoothAvailable")) flags.bluetooth = *v;

  if (resample) {
    SamplePersona(&p, c);
  } else {
    ApplyNoiseSeeds(&p);
    DeriveLocaleFields(&p);
  }
  ApplyRootFlags(&p, flags);

  if (auto v = d.FindDouble("geoLatitude")) {
    p.geo_latitude = *v;
    p.geo_enabled = 1;
  }
  if (auto v = d.FindDouble("geoLongitude")) {
    p.geo_longitude = *v;
    p.geo_enabled = 1;
  }
  if (auto v = d.FindDouble("geoAccuracy")) {
    if (*v > 0.0) p.geo_accuracy = *v;
  }
  if (auto v = d.FindBool("geoEnabled")) p.geo_enabled = *v ? 1 : 0;
  if (auto v = d.FindBool("ipv4Only")) p.ipv4_only = *v ? 1 : 0;
  if (const std::string* v = d.FindString("webrtcPublicIp")) {
    CopyField(p.webrtc_public_ip, *v);
  }
  bool explicit_policy = false;
  if (const std::string* v = d.FindString("webrtcPolicy")) {
    CopyField(p.webrtc_policy, *v);
    explicit_policy = true;
  }
  if (auto v = d.FindBool("proxied")) {
    p.proxied = *v ? 1 : 0;
    DeriveWebrtcPolicy(&p, explicit_policy);
  }
  *persona = p;
  return true;
}

}  // namespace kuromium
