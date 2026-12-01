// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/tab_lifecycle.h"

#include <atomic>
#include <optional>
#include <utility>

#include "base/json/json_reader.h"
#include "base/json/json_writer.h"

namespace kuromium {

namespace {

std::atomic<bool> g_native_tab_lifecycle{false};
TabLifecycleDelegate* g_delegate = nullptr;

std::string Respond(int id,
                    const std::string* session_id,
                    std::optional<base::DictValue> result,
                    const std::string& error) {
  base::DictValue resp;
  resp.Set("id", id);
  if (session_id && !session_id->empty()) {
    resp.Set("sessionId", *session_id);
  }
  if (result) {
    resp.Set("result", std::move(*result));
  } else {
    base::DictValue err;
    err.Set("code", -32000);
    err.Set("message", error);
    resp.Set("error", std::move(err));
  }
  std::string out;
  base::JSONWriter::Write(resp, &out);
  return out;
}

std::optional<WindowState> ParseWindowState(const std::string& s) {
  if (s == "active") return WindowState::kActive;
  if (s == "inactive") return WindowState::kInactive;
  if (s == "occluded") return WindowState::kOccluded;
  if (s == "minimized") return WindowState::kMinimized;
  return std::nullopt;
}

}  // namespace

bool NativeTabLifecycleEnabled() {
  return g_native_tab_lifecycle.load(std::memory_order_relaxed);
}

void SetNativeTabLifecycleEnabled(bool enabled) {
  g_native_tab_lifecycle.store(enabled, std::memory_order_relaxed);
}

bool ShouldSwallowCdpMethod(std::string_view method) {
  return NativeTabLifecycleEnabled() &&
         method == "Emulation.setFocusEmulationEnabled";
}

void NotifySystemDialog(int child_id, int frame_routing_id, bool shown) {
  if (g_delegate && NativeTabLifecycleEnabled()) {
    g_delegate->SetSystemDialog(child_id, frame_routing_id, shown);
  }
}

void SetTabLifecycleDelegate(TabLifecycleDelegate* delegate) {
  g_delegate = delegate;
}

bool MaybeHandleTabLifecycleCommand(std::string_view json_message,
                                    WebContentsResolver resolve_web_contents,
                                    std::string* json_response) {
  if (json_message.find("\"Kuromium.setWindowState\"") ==
          std::string_view::npos &&
      json_message.find("\"Kuromium.setFreezingVote\"") ==
          std::string_view::npos &&
      json_message.find("\"Kuromium.getTabLifecycle\"") ==
          std::string_view::npos) {
    return false;
  }
  auto parsed = base::JSONReader::ReadDict(
      json_message, base::JSON_PARSE_CHROMIUM_EXTENSIONS);
  if (!parsed) {
    return false;
  }
  const std::string* method = parsed->FindString("method");
  std::optional<int> id = parsed->FindInt("id");
  if (!method || !id ||
      (*method != "Kuromium.setWindowState" &&
       *method != "Kuromium.setFreezingVote" &&
       *method != "Kuromium.getTabLifecycle")) {
    return false;
  }
  const std::string* session_id = parsed->FindString("sessionId");
  const base::DictValue* params = parsed->FindDict("params");
  auto fail = [&](const std::string& message) {
    *json_response = Respond(*id, session_id, std::nullopt, message);
    return true;
  };

  if (!g_delegate) {
    return fail("Kuromium: tab lifecycle control is unavailable");
  }
  const std::string* target_id =
      params ? params->FindString("targetId") : nullptr;
  void* web_contents =
      resolve_web_contents(target_id ? std::string_view(*target_id) : "");
  if (!web_contents) {
    return fail(target_id ? "Kuromium: no page target " + *target_id +
                                " in this session's browser context"
                          : "Kuromium: pass targetId, or send the command "
                            "on a page session");
  }

  std::string error;
  if (*method == "Kuromium.setWindowState") {
    const std::string* state = params ? params->FindString("state") : nullptr;
    std::optional<WindowState> ws =
        state ? ParseWindowState(*state) : std::nullopt;
    if (!ws) {
      return fail(
          "Kuromium.setWindowState: state must be one of active, inactive, "
          "occluded, minimized");
    }
    error = g_delegate->SetWindowState(web_contents, *ws);
  } else if (*method == "Kuromium.setFreezingVote") {
    std::optional<bool> vote = params ? params->FindBool("vote") : std::nullopt;
    if (!vote) {
      return fail("Kuromium.setFreezingVote: vote (boolean) is required");
    }
    error = g_delegate->SetFreezingVote(web_contents, *vote);
  }
  if (!error.empty()) {
    return fail(error);
  }
  base::DictValue result;
  g_delegate->Describe(web_contents, &result);
  *json_response = Respond(*id, session_id, std::move(result), "");
  return true;
}

}  // namespace kuromium
