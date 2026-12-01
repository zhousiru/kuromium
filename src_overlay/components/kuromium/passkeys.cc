// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/passkeys.h"

#include <algorithm>
#include <utility>

#include "base/json/json_reader.h"
#include "base/json/json_writer.h"
#include "base/strings/string_util.h"
#include "base/time/time.h"
#include "base/values.h"
#include "components/kuromium/hello_authenticator.h"
#include "components/kuromium/passkey_vault.h"
#include "components/kuromium/persona.h"
#include "components/kuromium/shared_state.h"
#include "device/fido/public/fido_constants.h"
#include "device/fido/virtual_fido_device.h"

namespace kuromium::passkeys {

namespace {

std::string Response(int id, base::DictValue result) {
  base::DictValue resp;
  resp.Set("id", id);
  resp.Set("result", std::move(result));
  std::string out;
  base::JSONWriter::Write(resp, &out);
  return out;
}

std::string Error(int id, std::string_view message) {
  base::DictValue error;
  error.Set("code", -32000);
  error.Set("message", message);
  base::DictValue resp;
  resp.Set("id", id);
  resp.Set("error", std::move(error));
  std::string out;
  base::JSONWriter::Write(resp, &out);
  return out;
}

base::DictValue Info(Vault* v) {
  base::DictValue d;
  d.Set("available", v->hello_available());
  d.Set("aaguid", v->aaguid());
  d.Set("keyProtection", v->key_protection());
  d.Set("deviceBinding", v->device_binding());
  d.Set("credentials", static_cast<int>(v->credentials().size()));
  const Policy& p = v->policy();
  base::DictValue policy;
  policy.Set("intercept", p.intercept);
  policy.Set("allowCreate", p.allow_create);
  policy.Set("persist", p.persist);
  policy.Set("ackTimeoutMs", static_cast<int>(p.ack_timeout.InMilliseconds()));
  policy.Set("timing", p.fast ? "fast" : "human");
  d.Set("policy", std::move(policy));
  return d;
}

// Parses one PasskeyRecord; returns the reason on rejection.
std::string AddRecord(Vault* v, const base::DictValue& r) {
  if (!v->hello_available()) {
    return "unavailable";
  }
  const std::string* binding = r.FindString("deviceBinding");
  if (!binding || *binding != v->device_binding()) {
    return "bindingMismatch";
  }
  const std::string* rp_id = r.FindString("rpId");
  const std::string* id_b64 = r.FindString("credentialId");
  const std::string* key_b64 = r.FindString("privateKey");
  if (!rp_id || rp_id->empty() || !id_b64 || !key_b64) {
    return "invalid";
  }
  std::optional<std::vector<uint8_t>> id = FromB64(*id_b64);
  std::optional<std::vector<uint8_t>> pkcs8 = FromB64(*key_b64);
  if (!id || id->empty() || !pkcs8) {
    return "invalid";
  }
  auto key = device::VirtualFidoDevice::PrivateKey::FromPKCS8(*pkcs8);
  if (!key || !*key) {
    return "invalidKey";
  }
  const int32_t algorithm = static_cast<int32_t>((*key)->algorithm());
  if (algorithm !=
          static_cast<int32_t>(device::CoseAlgorithmIdentifier::kEs256) &&
      algorithm !=
          static_cast<int32_t>(device::CoseAlgorithmIdentifier::kRs256)) {
    return "unsupportedAlgorithm";
  }
  auto c = std::make_unique<StoredCredential>();
  c->rp_id = *rp_id;
  c->id = std::move(*id);
  if (const std::string* h = r.FindString("userHandle")) {
    c->user_handle = FromB64(*h).value_or(std::vector<uint8_t>());
  }
  if (const std::string* s = r.FindString("userName")) {
    c->user_name = *s;
  }
  if (const std::string* s = r.FindString("userDisplayName")) {
    c->user_display_name = *s;
  }
  c->key = std::move(*key);
  c->sign_count =
      static_cast<uint32_t>(r.FindDouble("signCount").value_or(0.0));
  if (const std::string* s = r.FindString("aaguid")) {
    c->aaguid = *s;
  } else {
    c->aaguid = v->aaguid();
  }
  if (std::optional<double> t = r.FindDouble("createdAt")) {
    c->created = base::Time::FromMillisecondsSinceUnixEpoch(*t);
  }
  if (std::optional<double> t = r.FindDouble("lastUsedAt")) {
    c->last_used = base::Time::FromMillisecondsSinceUnixEpoch(*t);
  }
  if (StoredCredential* existing = v->Find(c->rp_id, c->id)) {
    // Re-adding a known credential keeps the higher counter: the counter never
    // goes backwards.
    c->sign_count = std::max(c->sign_count, existing->sign_count);
    v->Erase(existing->id);
  }
  v->credentials().push_back(std::move(c));
  return std::string();
}

std::optional<std::vector<uint8_t>> OptionalId(const base::DictValue* params) {
  if (!params) {
    return std::nullopt;
  }
  const std::string* s = params->FindString("credentialId");
  if (!s) {
    return std::nullopt;
  }
  return FromB64(*s);
}

}  // namespace

bool IsActiveForContext(const void* context_key) {
  const KuromiumPersona p = GetContextPersona(context_key);
  return p.enabled && p.OsFamily() == "Windows";
}

void MaybeAddPlatformDiscovery(
    const void* context_key,
    int child_id,
    int frame_routing_id,
    bool conditional,
    std::vector<std::unique_ptr<device::FidoDiscoveryBase>>* discoveries) {
  if (!IsActiveForContext(context_key)) {
    return;
  }
  discoveries->push_back(
      std::make_unique<HelloDiscovery>(
          context_key, FrameId{child_id, frame_routing_id}, conditional));
}

void RemoveContext(const void* context_key) {
  Vault::Remove(context_key);
}

bool MaybeHandleCdpCommand(std::string_view json_message,
                           const void* context_key,
                           const void* session_key,
                           EventSink sink,
                           std::string* json_response) {
  if (json_message.find("\"Kuromium.passkey") == std::string_view::npos) {
    return false;
  }
  auto parsed = base::JSONReader::ReadDict(json_message,
                                           base::JSON_PARSE_CHROMIUM_EXTENSIONS);
  if (!parsed) {
    return false;
  }
  const std::string* method = parsed->FindString("method");
  std::optional<int> id = parsed->FindInt("id");
  if (!method || !id || !base::StartsWith(*method, "Kuromium.passkey")) {
    return false;
  }
  const base::DictValue* params = parsed->FindDict("params");
  Vault* v = Vault::GetOrCreate(context_key);

  if (*method == "Kuromium.passkeyConfigure") {
    Policy policy = v->policy();
    if (params) {
      if (auto b = params->FindBool("intercept")) policy.intercept = *b;
      if (auto b = params->FindBool("allowCreate")) policy.allow_create = *b;
      if (auto b = params->FindBool("persist")) policy.persist = *b;
      if (auto ms = params->FindInt("ackTimeoutMs")) {
        policy.ack_timeout = base::Milliseconds(std::clamp(*ms, 100, 600000));
      }
      if (const std::string* t = params->FindString("timing")) {
        policy.fast = *t == "fast";
      }
    }
    v->set_policy(policy);
    if (!params || params->FindBool("events").value_or(true)) {
      v->AddSink(session_key, std::move(sink));
    }
    *json_response = Response(*id, Info(v));
    return true;
  }
  if (*method == "Kuromium.passkeyInfo") {
    *json_response = Response(*id, Info(v));
    return true;
  }
  if (*method == "Kuromium.passkeyAdd") {
    const base::ListValue* records = params ? params->FindList("records") : nullptr;
    if (!records) {
      *json_response = Error(*id, "records: list expected");
      return true;
    }
    base::ListValue added;
    base::ListValue rejected;
    for (const base::Value& item : *records) {
      const base::DictValue* r = item.GetIfDict();
      std::string reason = r ? AddRecord(v, *r) : "invalid";
      const std::string* cid = r ? r->FindString("credentialId") : nullptr;
      if (reason.empty()) {
        added.Append(cid ? *cid : std::string());
      } else {
        base::DictValue rej;
        rej.Set("credentialId", cid ? *cid : std::string());
        rej.Set("reason", reason);
        rejected.Append(std::move(rej));
      }
    }
    base::DictValue result;
    result.Set("added", std::move(added));
    result.Set("rejected", std::move(rejected));
    *json_response = Response(*id, std::move(result));
    return true;
  }
  if (*method == "Kuromium.passkeyList") {
    const std::string* rp_id = params ? params->FindString("rpId") : nullptr;
    base::ListValue records;
    for (const auto& c : v->credentials()) {
      if (!rp_id || c->rp_id == *rp_id) {
        records.Append(v->Serialize(*c, /*with_private_key=*/false));
      }
    }
    base::DictValue result;
    result.Set("records", std::move(records));
    *json_response = Response(*id, std::move(result));
    return true;
  }
  if (*method == "Kuromium.passkeyRemove") {
    const base::ListValue* ids =
        params ? params->FindList("credentialIds") : nullptr;
    if (!ids) {
      *json_response = Error(*id, "credentialIds: list expected");
      return true;
    }
    int removed = 0;
    for (const base::Value& item : *ids) {
      if (!item.is_string()) {
        continue;
      }
      std::optional<std::vector<uint8_t>> cid = FromB64(item.GetString());
      if (!cid) {
        continue;
      }
      const size_t before = v->credentials().size();
      v->Erase(*cid);
      removed += static_cast<int>(before - v->credentials().size());
    }
    base::DictValue result;
    result.Set("removed", removed);
    *json_response = Response(*id, std::move(result));
    return true;
  }
  if (*method == "Kuromium.passkeyResolve") {
    const std::string* request_id =
        params ? params->FindString("requestId") : nullptr;
    const std::string* action = params ? params->FindString("action") : nullptr;
    if (!action || (*action != "approve" && *action != "cancel")) {
      *json_response = Error(*id, "action must be approve or cancel");
      return true;
    }
    HelloAuthenticator* a = request_id ? v->FindPending(*request_id) : nullptr;
    // A dialog left open after its request ended can only be dismissed.
    if (!a && !(request_id && v->CloseLingering(*request_id))) {
      *json_response = Error(*id, "no such pending request or open dialog");
      return true;
    }
    if (a) {
      a->Resolve(*action == "approve", OptionalId(params));
    }
    *json_response = Response(*id, base::DictValue());
    return true;
  }
  if (*method == "Kuromium.passkeySelectAutofill") {
    const std::string* request_id =
        params ? params->FindString("requestId") : nullptr;
    HelloAuthenticator* a = request_id ? v->FindPending(*request_id)
                                       : v->FindPendingConditional();
    if (!a || !a->is_conditional_get()) {
      *json_response = Error(*id, "no conditional request is pending");
      return true;
    }
    const std::string rid = a->request_id();
    a->SelectAutofill(OptionalId(params));
    base::DictValue result;
    result.Set("requestId", rid);
    *json_response = Response(*id, std::move(result));
    return true;
  }
  if (*method == "Kuromium.passkeyAck") {
    const std::string* request_id =
        params ? params->FindString("requestId") : nullptr;
    const bool ok = params && params->FindBool("ok").value_or(false);
    if (!request_id || !v->Acknowledge(*request_id, ok)) {
      *json_response = Error(*id, "no persist request is pending");
      return true;
    }
    *json_response = Response(*id, base::DictValue());
    return true;
  }
  *json_response = Error(*id, "unknown Kuromium.passkey method");
  return true;
}

}  // namespace kuromium::passkeys
