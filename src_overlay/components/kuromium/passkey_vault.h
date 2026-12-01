// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_PASSKEY_VAULT_H_
#define COMPONENTS_KUROMIUM_PASSKEY_VAULT_H_

#include <map>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "base/functional/callback.h"
#include "base/memory/raw_ptr_exclusion.h"
#include "base/memory/weak_ptr.h"
#include "base/time/time.h"
#include "base/timer/timer.h"
#include "base/values.h"
#include "components/kuromium/hello_authenticator.h"
#include "components/kuromium/passkeys.h"
#include "device/fido/virtual_fido_device.h"

namespace kuromium::passkeys {

class HelloAuthenticator;

// One Windows Hello credential. The private key never leaves the process
// except through Kuromium.passkeyPersist (to the caller's store).
struct StoredCredential {
  StoredCredential();
  ~StoredCredential();

  std::string rp_id;
  std::vector<uint8_t> id;
  std::vector<uint8_t> user_handle;
  std::string user_name;
  std::string user_display_name;
  std::unique_ptr<device::VirtualFidoDevice::PrivateKey> key;
  uint32_t sign_count = 0;
  std::string aaguid;  // AAGUID at creation (audit only).
  base::Time created;
  base::Time last_used;
};

// How the simulated Windows Hello prompt is answered. The page only observes
// the outcome (UV=1, timing, NotAllowedError on cancel), never who answered.
struct Policy {
  // Every request waits for Kuromium.passkeyResolve (a person decides).
  bool intercept = false;
  // Without interception: auto-approve create(). get() is auto-approved when a
  // matching credential exists; conditional get always waits for a selection.
  bool allow_create = false;
  // New credentials and counter updates wait for Kuromium.passkeyAck, so the
  // page only sees a result the caller has stored.
  bool persist = false;
  base::TimeDelta ack_timeout = base::Seconds(5);
  // No simulated human timing (tests only).
  bool fast = false;
};

// Per-BrowserContext passkey state. UI thread only.
class Vault {
 public:
  explicit Vault(const void* context_key);
  ~Vault();
  Vault(const Vault&) = delete;
  Vault& operator=(const Vault&) = delete;

  static Vault* Get(const void* context_key);
  static Vault* GetOrCreate(const void* context_key);
  static void Remove(const void* context_key);

  // Persona-derived device facts.
  bool hello_available() const;
  std::string aaguid() const;
  std::string key_protection() const;
  std::string device_binding() const;

  const Policy& policy() const { return policy_; }
  void set_policy(const Policy& policy) { policy_ = policy; }

  std::vector<std::unique_ptr<StoredCredential>>& credentials() {
    return credentials_;
  }
  StoredCredential* Find(std::string_view rp_id,
                         base::span<const uint8_t> credential_id);
  void Erase(base::span<const uint8_t> credential_id);

  // Requests in flight, addressable by Kuromium.passkeyResolve /
  // Kuromium.passkeySelectAutofill.
  std::string NewRequestId();
  void RegisterPending(const std::string& request_id,
                       base::WeakPtr<HelloAuthenticator> authenticator);
  void UnregisterPending(const std::string& request_id);
  HelloAuthenticator* FindPending(const std::string& request_id);
  HelloAuthenticator* FindPendingConditional();

  // Event sinks (DevTools sessions that called Kuromium.passkeyConfigure).
  void AddSink(const void* session_key, EventSink sink);
  bool HasSinks();
  void Emit(std::string_view method, base::DictValue params);

  // Asks the caller to store |record| before the page sees the result. |done|
  // runs with true once acknowledged, or immediately when nothing persists.
  void Persist(const std::string& request_id,
               std::string_view op,
               base::DictValue record,
               base::OnceCallback<void(bool)> done);
  bool Acknowledge(const std::string& request_id, bool ok);

  base::DictValue Serialize(const StoredCredential& credential,
                            bool with_private_key) const;

  // The simulated Windows Hello dialog. Windows shows one at a time: while one
  // is open (or left open after the page aborted), new requests fail at once.
  // Opening takes the foreground from the frame's window; closing returns it.
  bool dialog_busy() const;
  void DialogOpened(const std::string& request_id, FrameId frame);
  void DialogClosed(const std::string& request_id, FrameId frame);
  // The request ended while its dialog was open (page abort, navigation,
  // timeout): the dialog stays until the user dismisses it (after a human
  // pause, or Kuromium.passkeyResolve on its request id when intercepting).
  void Linger(const std::string& request_id, FrameId frame);
  bool CloseLingering(const std::string& request_id);

 private:
  struct Sink {
    // Opaque DevTools session key, never dereferenced.
    RAW_PTR_EXCLUSION const void* session_key;
    EventSink callback;
  };
  struct PendingAck {
    PendingAck();
    ~PendingAck();
    base::OnceCallback<void(bool)> done;
    base::OneShotTimer timer;
  };
  void OnAckTimeout(const std::string& request_id);

  struct Lingering {
    std::string request_id;
    FrameId frame;
    base::OneShotTimer timer;
  };
  std::vector<std::string> open_dialogs_;
  std::unique_ptr<Lingering> lingering_;

  // Opaque BrowserContext key, never dereferenced.
  RAW_PTR_EXCLUSION const void* const context_key_;
  Policy policy_;
  std::vector<std::unique_ptr<StoredCredential>> credentials_;
  std::vector<Sink> sinks_;
  std::map<std::string, base::WeakPtr<HelloAuthenticator>> pending_;
  std::map<std::string, std::unique_ptr<PendingAck>> acks_;
  uint64_t next_request_ = 1;
  base::WeakPtrFactory<Vault> weak_factory_{this};
};

// A human-timed delay in [min, max] seconds (zero with the "fast" policy).
base::TimeDelta SampleDelay(const Policy& policy,
                            double min_seconds,
                            double max_seconds);

// Base64url without padding.
std::string B64(base::span<const uint8_t> bytes);
std::optional<std::vector<uint8_t>> FromB64(std::string_view text);

}  // namespace kuromium::passkeys

#endif  // COMPONENTS_KUROMIUM_PASSKEY_VAULT_H_
