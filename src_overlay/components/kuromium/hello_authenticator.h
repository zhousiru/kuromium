// Copyright 2026 Kuromium Authors. All rights reserved.

#ifndef COMPONENTS_KUROMIUM_HELLO_AUTHENTICATOR_H_
#define COMPONENTS_KUROMIUM_HELLO_AUTHENTICATOR_H_

#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "base/memory/raw_ptr_exclusion.h"
#include "base/memory/weak_ptr.h"
#include "base/timer/timer.h"
#include "base/values.h"
#include "device/fido/authenticator_supported_options.h"
#include "device/fido/ctap_get_assertion_request.h"
#include "device/fido/ctap_make_credential_request.h"
#include "device/fido/fido_authenticator.h"
#include "device/fido/fido_discovery_base.h"

namespace kuromium::passkeys {

struct StoredCredential;
class Vault;

// The frame a request comes from (content::GlobalRenderFrameHostId). Resolved
// again whenever it is used, so a closed tab is simply gone.
struct FrameId {
  int child_id = 0;
  int frame_routing_id = 0;
};

// A Windows Hello-shaped platform authenticator: transport "internal",
// discoverable ES256/RS256 credentials, "none" attestation with the persona's
// Windows Hello AAGUID, UV on every operation, BE=BS=0 (device-bound), and a
// signature counter that starts at 0 and increments on each assertion.
//
// The Windows Hello dialog is simulated as on Windows 11 with Chrome: it opens
// 1-2.5 s after the call and takes the foreground (the page gets `blur`, stays
// visible), the user answers it, it closes (the page gets `focus`) and only then
// does the promise settle. A page abort settles the promise at once but leaves
// the dialog open until the user dismisses it; meanwhile further requests fail
// immediately. Each request is announced with Kuromium.passkeyRequest and then
// answered by the vault policy (human-timed) or by Kuromium.passkeyResolve /
// Kuromium.passkeySelectAutofill.
class HelloAuthenticator : public device::FidoAuthenticator {
 public:
  HelloAuthenticator(const void* context_key, FrameId frame, bool conditional);
  ~HelloAuthenticator() override;
  HelloAuthenticator(const HelloAuthenticator&) = delete;
  HelloAuthenticator& operator=(const HelloAuthenticator&) = delete;

  // device::FidoAuthenticator:
  void InitializeAuthenticator(base::OnceClosure callback) override;
  void MakeCredential(device::CtapMakeCredentialRequest request,
                      device::MakeCredentialOptions options,
                      MakeCredentialCallback callback) override;
  void GetAssertion(device::CtapGetAssertionRequest request,
                    device::CtapGetAssertionOptions options,
                    GetAssertionCallback callback) override;
  void GetPlatformCredentialInfoForRequest(
      const device::CtapGetAssertionRequest& request,
      const device::CtapGetAssertionOptions& options,
      GetPlatformCredentialInfoForRequestCallback callback) override;
  PINUVDisposition PINUVDispositionForMakeCredential(
      const device::CtapMakeCredentialRequest& request,
      const device::FidoRequestHandlerBase::Observer* observer) override;
  PINUVDisposition PINUVDispositionForGetAssertion(
      const device::CtapGetAssertionRequest& request,
      const device::FidoRequestHandlerBase::Observer* observer) override;
  std::optional<base::span<const int32_t>> GetAlgorithms() override;
  void Cancel() override;
  device::AuthenticatorType GetType() const override;
  std::string GetId() const override;
  std::string GetDisplayName() const override;
  const device::AuthenticatorSupportedOptions& Options() const override;
  std::optional<device::FidoTransportProtocol> AuthenticatorTransport()
      const override;
  base::WeakPtr<device::FidoAuthenticator> GetWeakPtr() override;

  // Answers from the caller (Kuromium.passkeyResolve).
  bool Resolve(bool approve, std::optional<std::vector<uint8_t>> credential_id);
  // The user picked a passkey from the autofill list of a conditional request.
  bool SelectAutofill(std::optional<std::vector<uint8_t>> credential_id);
  bool is_conditional_get() const;
  const std::string& request_id() const { return request_id_; }

 private:
  enum class Op { kNone, kCreate, kGet };
  // What the simulated Windows dialog shows. Order matches the event names in
  // hello_authenticator.cc.
  enum class Kind {
    kCreate,
    kGet,
    kConditionalGet,
    kExcluded,
    kUnavailable,
    kConditionalCreate,
    kBusy,
  };

  void Begin(Kind kind, std::vector<const StoredCredential*> candidates);
  void OpenDialog();
  void ShowDialog();
  void OnAutofillPicked();
  void AnswerAutomatically();
  void Decide(bool approve, std::optional<std::vector<uint8_t>> credential_id);
  void AfterUserVerification();
  void CompleteCreate();
  void CompleteGet();
  void OnPersisted(bool ok);
  void Fail();
  // Closes the dialog (focus returns to the page) and settles the request a
  // moment later, as Windows does.
  void CloseDialogAndSettle(base::OnceClosure settle);
  void Finish(std::string_view outcome, bool dialog_open = false);
  std::vector<const StoredCredential*> Candidates(
      const device::CtapGetAssertionRequest& request);
  base::TimeDelta Sample(double min_seconds, double max_seconds) const;
  Vault* vault() const;

  // Opaque BrowserContext key, never dereferenced.
  RAW_PTR_EXCLUSION const void* const context_key_;
  const FrameId frame_;
  const bool conditional_;
  Op op_ = Op::kNone;
  Kind kind_ = Kind::kGet;
  bool dialog_shown_ = false;
  std::string request_id_;
  std::optional<device::CtapMakeCredentialRequest> make_request_;
  std::optional<device::CtapGetAssertionRequest> get_request_;
  // What the RP asked for (attestation, UV, extensions...), for the events.
  base::DictValue request_options_;
  MakeCredentialCallback make_callback_;
  GetAssertionCallback get_callback_;
  std::optional<std::vector<uint8_t>> chosen_credential_;
  std::optional<device::AuthenticatorMakeCredentialResponse> make_response_;
  std::optional<device::AuthenticatorGetAssertionResponse> get_response_;
  std::vector<uint8_t> created_credential_id_;
  uint32_t previous_sign_count_ = 0;
  base::OneShotTimer timer_;
  base::WeakPtrFactory<HelloAuthenticator> weak_factory_{this};
};

// Hands one HelloAuthenticator to the request handler.
class HelloDiscovery : public device::FidoDiscoveryBase {
 public:
  HelloDiscovery(const void* context_key, FrameId frame, bool conditional);
  ~HelloDiscovery() override;

  // device::FidoDiscoveryBase:
  void Start() override;

 private:
  void NotifyStarted();

  std::unique_ptr<HelloAuthenticator> authenticator_;
  base::WeakPtrFactory<HelloDiscovery> weak_factory_{this};
};

}  // namespace kuromium::passkeys

#endif  // COMPONENTS_KUROMIUM_HELLO_AUTHENTICATOR_H_
