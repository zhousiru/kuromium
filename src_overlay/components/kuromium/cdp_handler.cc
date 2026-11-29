// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/cdp_handler.h"

#include <string>

#include "base/json/json_reader.h"
#include "base/json/json_writer.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_util.h"
#include "base/values.h"
#include "components/kuromium/humanize.h"
#include "components/kuromium/persona.h"
#include "components/kuromium/shared_state.h"

namespace kuromium {

namespace {

base::DictValue PersonaToDict(const KuromiumPersona& p) {
  base::DictValue d;
  d.Set("enabled", p.enabled != 0);
  d.Set("seed", base::NumberToString(p.seed));
  d.Set("os", std::string(p.OsFamily()));
  d.Set("uaString", std::string(p.UaString()));
  d.Set("uaPlatform", std::string(p.UaPlatform()));
  d.Set("uaPlatformVersion", std::string(p.UaPlatformVersion()));
  d.Set("uaArchitecture", std::string(p.UaArchitecture()));
  d.Set("uaBitness", std::string(p.UaBitness()));
  d.Set("navigatorPlatform", std::string(p.NavigatorPlatform()));
  d.Set("languages", std::string(p.Languages()));
  d.Set("hardwareConcurrency", static_cast<int>(p.hardware_concurrency));
  d.Set("deviceMemory", static_cast<double>(p.device_memory));
  d.Set("gpuProfileId", static_cast<int>(p.gpu_profile_id));
  d.Set("webglVendor", std::string(p.WebglVendor()));
  d.Set("webglRenderer", std::string(p.WebglRenderer()));
  d.Set("webgpuVendor", std::string(p.WebgpuVendor()));
  d.Set("webgpuArchitecture", std::string(p.WebgpuArchitecture()));
  d.Set("webgpuDescription", std::string(p.WebgpuDescription()));
  d.Set("screenWidth", p.screen_width);
  d.Set("screenHeight", p.screen_height);
  d.Set("availHeight", p.avail_height);
  d.Set("devicePixelRatio", static_cast<double>(p.device_pixel_ratio));
  d.Set("timezone", std::string(p.Timezone()));
  d.Set("webrtcPolicy", std::string(p.WebrtcPolicy()));
  d.Set("webrtcPublicIp", std::string(p.WebrtcPublicIp()));
  d.Set("noiseMode", p.noise_enabled ? "deterministic" : "off");
  d.Set("geoEnabled", p.geo_enabled != 0);
  d.Set("geoLatitude", p.geo_latitude);
  d.Set("geoLongitude", p.geo_longitude);
  d.Set("geoAccuracy", p.geo_accuracy);
  d.Set("audioSampleRate", p.audio_sample_rate);
  d.Set("audioOutputLatency", p.audio_output_latency);
  d.Set("audioMaxChannelCount", static_cast<int>(p.audio_max_channel_count));
  d.Set("audioNoiseEnabled", p.audio_noise_enabled != 0);
  d.Set("rectsNoiseEnabled", p.rects_noise_enabled != 0);
  d.Set("hardwareGpuMode", p.hardware_gpu_mode != 0);
  d.Set("ipv4Only", p.ipv4_only != 0);
  d.Set("prefersDarkMode", p.prefers_dark_mode != 0);
  d.Set("colorGamut", std::string(p.ColorGamut()));
  d.Set("keyboardLayout", std::string(p.KeyboardLayout()));
  d.Set("scrollbarWidth", p.scrollbar_width);
  d.Set("windowScreenX", p.window_screen_x);
  d.Set("windowScreenY", p.window_screen_y);
  d.Set("networkRttMs", static_cast<int>(p.network_rtt_ms));
  d.Set("networkDownlinkMbps", static_cast<double>(p.network_downlink_mbps));
  d.Set("networkEffectiveType", std::string(p.NetworkEffectiveType()));
  d.Set("jsHeapSizeLimit", static_cast<double>(p.js_heap_size_limit));
  return d;
}

std::string MakeSuccessResponse(int id,
                                const std::string* session_id,
                                base::DictValue result) {
  base::DictValue resp;
  resp.Set("id", id);
  if (session_id && !session_id->empty()) {
    resp.Set("sessionId", *session_id);
  }
  resp.Set("result", std::move(result));
  std::string out;
  base::JSONWriter::Write(resp, &out);
  return out;
}

}  // namespace

bool MaybeHandleCdpJsonCommand(std::string_view json_message,
                               const void* browser_context_key,
                               std::string* json_response) {
  // Fast pre-check so standard CDP messages pay zero JSON parsing overhead.
  if (json_message.find("\"Kuromium.") == std::string_view::npos) {
    return false;
  }

  auto parsed = base::JSONReader::ReadDict(
      json_message, base::JSON_PARSE_CHROMIUM_EXTENSIONS);
  if (!parsed.has_value()) {
    return false;
  }
  const auto& msg = *parsed;
  const std::string* method = msg.FindString("method");
  std::optional<int> id = msg.FindInt("id");
  if (!method || !id.has_value() || !base::StartsWith(*method, "Kuromium.")) {
    return false;
  }
  const std::string* session_id = msg.FindString("sessionId");
  const auto* params = msg.FindDict("params");

  // Target scope: by default update the specific BrowserContext if isolated or
  // explicitly requested via scope:"context", otherwise update default slot
  // (so already-spawned renderers on the default memfd see live updates too!).
  const void* target_ctx = browser_context_key;
  if (params) {
    if (const std::string* scope = params->FindString("scope")) {
      if (*scope == "browser" || *scope == "default") {
        target_ctx = nullptr;
      }
    }
  }

  if (*method == "Kuromium.getPersona") {
    KuromiumPersona p = GetContextPersona(target_ctx);
    *json_response = MakeSuccessResponse(*id, session_id, PersonaToDict(p));
    return true;
  }

  if (*method == "Kuromium.setPersona") {
    KuromiumPersona p = GetContextPersona(target_ctx);
    if (params) {
      std::string params_json;
      base::JSONWriter::Write(*params, &params_json);
      ParsePersonaJsonOverrides(params_json, &p);
    }
    SetContextPersona(target_ctx, p);
    *json_response = MakeSuccessResponse(*id, session_id, PersonaToDict(p));
    return true;
  }

  if (*method == "Kuromium.onRestore") {
    uint64_t new_seed = 0;
    if (params) {
      if (auto s = params->FindDouble("seed")) {
        new_seed = static_cast<uint64_t>(*s);
      } else if (const std::string* ss = params->FindString("seed")) {
        base::StringToUint64(*ss, &new_seed);
      }
    }
    KuromiumPersona p = ReseedContextPersona(target_ctx, new_seed);
    if (params) {
      std::string params_json;
      base::JSONWriter::Write(*params, &params_json);
      ParsePersonaJsonOverrides(params_json, &p);
      SetContextPersona(target_ctx, p);
    }
    *json_response = MakeSuccessResponse(*id, session_id, PersonaToDict(p));
    return true;
  }

  if (*method == "Kuromium.humanTrajectory") {
    double from_x = params ? params->FindDouble("fromX").value_or(0.0) : 0.0;
    double from_y = params ? params->FindDouble("fromY").value_or(0.0) : 0.0;
    double to_x = params ? params->FindDouble("toX").value_or(0.0) : 0.0;
    double to_y = params ? params->FindDouble("toY").value_or(0.0) : 0.0;
    uint64_t seed = params && params->FindDouble("seed")
                        ? static_cast<uint64_t>(*params->FindDouble("seed"))
                        : GetContextPersona(target_ctx).seed;
    auto pts = GenerateMouseTrajectory(from_x, from_y, to_x, to_y, seed);
    base::ListValue list;
    for (const auto& pt : pts) {
      base::DictValue item;
      item.Set("x", pt.x);
      item.Set("y", pt.y);
      item.Set("dtMs", pt.dt_ms);
      list.Append(std::move(item));
    }
    base::DictValue res;
    res.Set("points", std::move(list));
    *json_response = MakeSuccessResponse(*id, session_id, std::move(res));
    return true;
  }

  if (*method == "Kuromium.humanTypePlan") {
    std::string text;
    if (params) {
      if (const std::string* t = params->FindString("text")) {
        text = *t;
      }
    }
    uint64_t seed = params && params->FindDouble("seed")
                        ? static_cast<uint64_t>(*params->FindDouble("seed"))
                        : GetContextPersona(target_ctx).seed;
    auto steps = GenerateTypingPlan(text, seed);
    base::ListValue list;
    for (const auto& st : steps) {
      base::DictValue item;
      item.Set("delayMs", st.delay_ms);
      item.Set("holdMs", st.hold_ms);
      list.Append(std::move(item));
    }
    base::DictValue res;
    res.Set("steps", std::move(list));
    *json_response = MakeSuccessResponse(*id, session_id, std::move(res));
    return true;
  }

  if (*method == "Kuromium.humanScrollPlan") {
    double dy = params ? params->FindDouble("deltaY").value_or(300.0) : 300.0;
    uint64_t seed = params && params->FindDouble("seed")
                        ? static_cast<uint64_t>(*params->FindDouble("seed"))
                        : GetContextPersona(target_ctx).seed;
    auto steps = GenerateScrollPlan(dy, seed);
    base::ListValue list;
    for (const auto& st : steps) {
      base::DictValue item;
      item.Set("deltaY", st.delta_y);
      item.Set("dtMs", st.dt_ms);
      list.Append(std::move(item));
    }
    base::DictValue res;
    res.Set("steps", std::move(list));
    *json_response = MakeSuccessResponse(*id, session_id, std::move(res));
    return true;
  }

  return false;
}

}  // namespace kuromium
