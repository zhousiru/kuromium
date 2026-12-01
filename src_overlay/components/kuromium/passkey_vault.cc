// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/passkey_vault.h"

#include <algorithm>
#include <utility>

#include "base/base64url.h"
#include "base/functional/bind.h"
#include "base/json/json_writer.h"
#include "base/no_destructor.h"
#include "base/rand_util.h"
#include "base/strings/string_number_conversions.h"
#include "base/task/sequenced_task_runner.h"
#include "components/kuromium/hello_authenticator.h"
#include "components/kuromium/persona.h"
#include "components/kuromium/shared_state.h"
#include "components/kuromium/tab_lifecycle.h"
#include "crypto/hash.h"
#include "third_party/inspector_protocol/crdtp/json.h"
#include "third_party/inspector_protocol/crdtp/span.h"

namespace kuromium::passkeys {

namespace {

std::map<const void*, std::unique_ptr<Vault>>& Vaults() {
  static base::NoDestructor<std::map<const void*, std::unique_ptr<Vault>>>
      vaults;
  return *vaults;
}

}  // namespace

std::string B64(base::span<const uint8_t> bytes) {
  std::string out;
  base::Base64UrlEncode(bytes, base::Base64UrlEncodePolicy::OMIT_PADDING,
                        &out);
  return out;
}

std::optional<std::vector<uint8_t>> FromB64(std::string_view text) {
  return base::Base64UrlDecode(text,
                               base::Base64UrlDecodePolicy::IGNORE_PADDING);
}

base::TimeDelta SampleDelay(const Policy& policy,
                            double min_seconds,
                            double max_seconds) {
  if (policy.fast) {
    return base::TimeDelta();
  }
  return base::Seconds(min_seconds +
                       base::RandDouble() * (max_seconds - min_seconds));
}

StoredCredential::StoredCredential() = default;
StoredCredential::~StoredCredential() = default;

Vault::PendingAck::PendingAck() = default;
Vault::PendingAck::~PendingAck() = default;

Vault::Vault(const void* context_key) : context_key_(context_key) {}
Vault::~Vault() = default;

// static
Vault* Vault::Get(const void* context_key) {
  auto it = Vaults().find(context_key);
  return it == Vaults().end() ? nullptr : it->second.get();
}

// static
Vault* Vault::GetOrCreate(const void* context_key) {
  auto& slot = Vaults()[context_key];
  if (!slot) {
    slot = std::make_unique<Vault>(context_key);
  }
  return slot.get();
}

// static
void Vault::Remove(const void* context_key) {
  Vaults().erase(context_key);
}

bool Vault::hello_available() const {
  const KuromiumPersona p = GetContextPersona(context_key_);
  return p.enabled && p.OsFamily() == "Windows" && p.windows_hello != 0;
}

std::string Vault::aaguid() const {
  return std::string(GetContextPersona(context_key_).WebAuthnAaguid());
}

std::string Vault::key_protection() const {
  return std::string(GetContextPersona(context_key_).HelloKeyProtection());
}

std::string Vault::device_binding() const {
  // A Windows Hello passkey belongs to one device: the persona's seed, device
  // catalog entry, Windows build and Hello key protection. Records from another
  // device are refused.
  const KuromiumPersona p = GetContextPersona(context_key_);
  const std::string material =
      "kuromium-passkey-device/v1|" + base::NumberToString(p.seed) + "|" +
      base::NumberToString(p.catalog_index) + "|" + std::string(p.OsBuild()) +
      "|" + std::string(p.HelloKeyProtection());
  const auto digest = crypto::hash::Sha256(material);
  return base::HexEncodeLower(base::span(digest).first(16u));
}

StoredCredential* Vault::Find(std::string_view rp_id,
                              base::span<const uint8_t> credential_id) {
  for (auto& c : credentials_) {
    if (c->rp_id == rp_id && std::ranges::equal(c->id, credential_id)) {
      return c.get();
    }
  }
  return nullptr;
}

void Vault::Erase(base::span<const uint8_t> credential_id) {
  std::erase_if(credentials_, [&](const auto& c) {
    return std::ranges::equal(c->id, credential_id);
  });
}

std::string Vault::NewRequestId() {
  return "passkey-" + base::NumberToString(next_request_++);
}

void Vault::RegisterPending(const std::string& request_id,
                            base::WeakPtr<HelloAuthenticator> authenticator) {
  pending_[request_id] = std::move(authenticator);
}

void Vault::UnregisterPending(const std::string& request_id) {
  pending_.erase(request_id);
}

HelloAuthenticator* Vault::FindPending(const std::string& request_id) {
  auto it = pending_.find(request_id);
  return it == pending_.end() ? nullptr : it->second.get();
}

HelloAuthenticator* Vault::FindPendingConditional() {
  for (auto& [id, authenticator] : pending_) {
    if (authenticator && authenticator->is_conditional_get()) {
      return authenticator.get();
    }
  }
  return nullptr;
}

void Vault::AddSink(const void* session_key, EventSink sink) {
  for (auto& s : sinks_) {
    if (s.session_key == session_key) {
      s.callback = std::move(sink);
      return;
    }
  }
  sinks_.push_back({session_key, std::move(sink)});
}

bool Vault::HasSinks() {
  std::erase_if(sinks_, [](const Sink& s) { return s.callback.IsCancelled(); });
  return !sinks_.empty();
}

void Vault::Emit(std::string_view method, base::DictValue params) {
  if (!HasSinks()) {
    return;
  }
  base::DictValue message;
  message.Set("method", method);
  message.Set("params", std::move(params));
  std::string json;
  base::JSONWriter::Write(message, &json);
  std::vector<uint8_t> cbor;
  if (!crdtp::json::ConvertJSONToCBOR(crdtp::SpanFrom(json), &cbor).ok()) {
    return;
  }
  for (const Sink& s : sinks_) {
    s.callback.Run(cbor);
  }
}

void Vault::Persist(const std::string& request_id,
                    std::string_view op,
                    base::DictValue record,
                    base::OnceCallback<void(bool)> done) {
  if (!policy_.persist || !HasSinks()) {
    base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
        FROM_HERE, base::BindOnce(std::move(done), true));
    return;
  }
  auto ack = std::make_unique<PendingAck>();
  ack->done = std::move(done);
  ack->timer.Start(FROM_HERE, policy_.ack_timeout,
                   base::BindOnce(&Vault::OnAckTimeout,
                                  weak_factory_.GetWeakPtr(), request_id));
  acks_[request_id] = std::move(ack);
  base::DictValue params;
  params.Set("requestId", request_id);
  params.Set("op", op);
  params.Set("record", std::move(record));
  Emit("Kuromium.passkeyPersist", std::move(params));
}

bool Vault::Acknowledge(const std::string& request_id, bool ok) {
  auto it = acks_.find(request_id);
  if (it == acks_.end()) {
    return false;
  }
  base::OnceCallback<void(bool)> done = std::move(it->second->done);
  acks_.erase(it);
  std::move(done).Run(ok);
  return true;
}

void Vault::OnAckTimeout(const std::string& request_id) {
  Acknowledge(request_id, false);
}

base::DictValue Vault::Serialize(const StoredCredential& c,
                                 bool with_private_key) const {
  base::DictValue d;
  d.Set("version", 1);
  d.Set("rpId", c.rp_id);
  d.Set("credentialId", B64(c.id));
  d.Set("userHandle", B64(c.user_handle));
  d.Set("userName", c.user_name);
  d.Set("userDisplayName", c.user_display_name);
  d.Set("algorithm", static_cast<int>(c.key->algorithm()));
  d.Set("signCount", static_cast<double>(c.sign_count));
  d.Set("aaguid", c.aaguid);
  d.Set("deviceBinding", device_binding());
  d.Set("createdAt", c.created.InMillisecondsFSinceUnixEpoch());
  if (!c.last_used.is_null()) {
    d.Set("lastUsedAt", c.last_used.InMillisecondsFSinceUnixEpoch());
  }
  if (with_private_key) {
    d.Set("privateKey", B64(c.key->GetPKCS8PrivateKey()));
  }
  return d;
}

bool Vault::dialog_busy() const {
  return !open_dialogs_.empty() || lingering_;
}

void Vault::DialogOpened(const std::string& request_id, FrameId frame) {
  open_dialogs_.push_back(request_id);
  NotifySystemDialog(frame.child_id, frame.frame_routing_id, /*shown=*/true);
}

void Vault::DialogClosed(const std::string& request_id, FrameId frame) {
  std::erase(open_dialogs_, request_id);
  NotifySystemDialog(frame.child_id, frame.frame_routing_id, /*shown=*/false);
}

void Vault::Linger(const std::string& request_id, FrameId frame) {
  std::erase(open_dialogs_, request_id);
  if (lingering_) {
    CloseLingering(lingering_->request_id);
  }
  lingering_ = std::make_unique<Lingering>();
  lingering_->request_id = request_id;
  lingering_->frame = frame;
  if (!policy_.intercept) {
    lingering_->timer.Start(
        FROM_HERE, SampleDelay(policy_, 2.0, 6.0),
        base::BindOnce(base::IgnoreResult(&Vault::CloseLingering),
                       weak_factory_.GetWeakPtr(), request_id));
  }
}

bool Vault::CloseLingering(const std::string& request_id) {
  if (!lingering_ || lingering_->request_id != request_id) {
    return false;
  }
  const FrameId frame = lingering_->frame;
  lingering_.reset();
  NotifySystemDialog(frame.child_id, frame.frame_routing_id, /*shown=*/false);
  base::DictValue params;
  params.Set("requestId", request_id);
  Emit("Kuromium.passkeyDialogClosed", std::move(params));
  return true;
}

}  // namespace kuromium::passkeys
