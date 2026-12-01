// Copyright 2026 Kuromium Authors. All rights reserved.

#include "components/kuromium/hello_authenticator.h"

#include <algorithm>
#include <array>
#include <utility>

#include "base/containers/span.h"
#include "base/functional/bind.h"
#include "base/no_destructor.h"
#include "base/rand_util.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_util.h"
#include "base/task/sequenced_task_runner.h"
#include "base/time/time.h"
#include "base/values.h"
#include "components/kuromium/passkey_vault.h"
#include "crypto/hash.h"
#include "crypto/random.h"
#include "device/fido/attestation_object.h"
#include "device/fido/attestation_statement.h"
#include "device/fido/attested_credential_data.h"
#include "device/fido/authenticator_data.h"
#include "device/fido/authenticator_get_assertion_response.h"
#include "device/fido/authenticator_make_credential_response.h"
#include "device/fido/discoverable_credential_metadata.h"
#include "device/fido/public_key.h"
#include "device/fido/public/fido_constants.h"
#include "device/fido/public/public_key_credential_descriptor.h"
#include "device/fido/public/public_key_credential_params.h"
#include "device/fido/public/public_key_credential_user_entity.h"
#include "device/fido/virtual_fido_device.h"

namespace kuromium::passkeys {

namespace {

// Windows Hello creates ES256 or RS256 keys, in the RP's order of preference.
constexpr int32_t kAlgorithms[] = {
    static_cast<int32_t>(device::CoseAlgorithmIdentifier::kEs256),
    static_cast<int32_t>(device::CoseAlgorithmIdentifier::kRs256),
};

bool IsSupportedAlgorithm(int32_t algorithm) {
  return std::ranges::find(kAlgorithms, algorithm) != std::end(kAlgorithms);
}

std::optional<int32_t> PickAlgorithm(
    const device::PublicKeyCredentialParams& params) {
  for (const auto& info : params.public_key_credential_params()) {
    if (info.type == device::CredentialType::kPublicKey &&
        IsSupportedAlgorithm(info.algorithm)) {
      return info.algorithm;
    }
  }
  return std::nullopt;
}

std::array<uint8_t, device::kAaguidLength> AaguidBytes(std::string aaguid) {
  std::array<uint8_t, device::kAaguidLength> out{};
  std::erase(aaguid, '-');
  if (!base::HexStringToSpan(aaguid, out)) {
    out.fill(0);
  }
  return out;
}

std::string_view KindName(int kind) {
  switch (kind) {
    case 0:
      return "create";
    case 1:
      return "get";
    case 2:
      return "conditionalGet";
    case 3:
      return "excluded";
    case 4:
      return "unavailable";
    case 5:
      return "conditionalCreate";
    default:
      return "busy";
  }
}

std::string_view UvName(device::UserVerificationRequirement uv) {
  switch (uv) {
    case device::UserVerificationRequirement::kRequired:
      return "required";
    case device::UserVerificationRequirement::kPreferred:
      return "preferred";
    case device::UserVerificationRequirement::kDiscouraged:
      return "discouraged";
  }
  return "preferred";
}

std::string_view AttestationName(device::AttestationConveyancePreference a) {
  switch (a) {
    case device::AttestationConveyancePreference::kNone:
      return "none";
    case device::AttestationConveyancePreference::kIndirect:
      return "indirect";
    case device::AttestationConveyancePreference::kDirect:
      return "direct";
    default:
      return "enterprise";
  }
}

std::string_view AttachmentName(device::AuthenticatorAttachment a) {
  switch (a) {
    case device::AuthenticatorAttachment::kPlatform:
      return "platform";
    case device::AuthenticatorAttachment::kCrossPlatform:
      return "cross-platform";
    case device::AuthenticatorAttachment::kAny:
      return "any";
  }
  return "any";
}

// Measured on Windows 11 25H2 with Chrome: the dialog takes the foreground
// 1.3-2.4 s after the call; once the user closes it, the page gets `focus` and
// the promise settles ~2 ms later.
constexpr double kDialogOpensMin = 1.1;
constexpr double kDialogOpensMax = 2.5;
constexpr base::TimeDelta kSettleAfterFocus = base::Milliseconds(8);

}  // namespace

HelloAuthenticator::HelloAuthenticator(const void* context_key,
                                       FrameId frame,
                                       bool conditional)
    : context_key_(context_key), frame_(frame), conditional_(conditional) {}

HelloAuthenticator::~HelloAuthenticator() {
  if (op_ != Op::kNone && Vault::Get(context_key_)) {
    timer_.Stop();
    if (dialog_shown_) {
      vault()->Linger(request_id_, frame_);
      Finish("aborted", /*dialog_open=*/true);
    } else {
      Finish("aborted");
    }
  }
}

Vault* HelloAuthenticator::vault() const {
  return Vault::GetOrCreate(context_key_);
}

void HelloAuthenticator::InitializeAuthenticator(base::OnceClosure callback) {
  base::SequencedTaskRunner::GetCurrentDefault()->PostTask(FROM_HERE,
                                                           std::move(callback));
}

void HelloAuthenticator::MakeCredential(device::CtapMakeCredentialRequest request,
                                        device::MakeCredentialOptions options,
                                        MakeCredentialCallback callback) {
  if (op_ != Op::kNone) {
    base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
        FROM_HERE,
        base::BindOnce(std::move(callback),
                       device::MakeCredentialStatus::kAuthenticatorResponseInvalid,
                       std::nullopt));
    return;
  }
  op_ = Op::kCreate;
  make_request_ = std::move(request);
  make_callback_ = std::move(callback);

  const device::CtapMakeCredentialRequest& r = *make_request_;
  request_options_ = base::DictValue();
  request_options_.Set("attestation", AttestationName(r.attestation_preference));
  request_options_.Set("userVerification", UvName(r.user_verification));
  request_options_.Set("residentKey", r.resident_key_required ? "required" : "notRequired");
  request_options_.Set("authenticatorAttachment", AttachmentName(r.authenticator_attachment));
  base::ListValue algorithms;
  for (const auto& p : r.public_key_credential_params.public_key_credential_params()) {
    algorithms.Append(p.algorithm);
  }
  request_options_.Set("algorithms", std::move(algorithms));
  request_options_.Set("excludeCredentials", static_cast<int>(r.exclude_list.size()));
  base::ListValue extensions;
  if (r.hmac_secret) extensions.Append("hmacCreateSecret");
  if (r.prf) extensions.Append("prf");
  if (r.large_blob_support != device::LargeBlobSupport::kNotRequested) extensions.Append("largeBlob");
  if (r.cred_protect) extensions.Append("credentialProtectionPolicy");
  request_options_.Set("extensions", std::move(extensions));

  Vault* v = vault();
  if (v->dialog_busy()) {
    // Windows runs one WebAuthn dialog at a time; the call fails at once.
    Begin(Kind::kBusy, {});
    return;
  }
  if (!v->hello_available()) {
    Begin(Kind::kUnavailable, {});
    return;
  }
  if (!PickAlgorithm(r.public_key_credential_params)) {
    op_ = Op::kNone;
    base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
        FROM_HERE, base::BindOnce(std::move(make_callback_),
                                  device::MakeCredentialStatus::kNoCommonAlgorithms,
                                  std::nullopt));
    return;
  }
  for (const auto& excluded : r.exclude_list) {
    if (v->Find(r.rp.id, excluded.id)) {
      // Windows: "this device is already registered", dismissed by the user.
      Begin(Kind::kExcluded, {});
      return;
    }
  }
  if (conditional_) {
    // Automatic passkey upgrade is a password-manager feature; Windows Hello
    // shows nothing and the request ends with the page's timeout.
    Begin(Kind::kConditionalCreate, {});
    return;
  }
  Begin(Kind::kCreate, {});
}

void HelloAuthenticator::GetAssertion(device::CtapGetAssertionRequest request,
                                      device::CtapGetAssertionOptions options,
                                      GetAssertionCallback callback) {
  if (op_ != Op::kNone) {
    base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
        FROM_HERE,
        base::BindOnce(std::move(callback),
                       device::GetAssertionStatus::kAuthenticatorResponseInvalid,
                       std::vector<device::AuthenticatorGetAssertionResponse>()));
    return;
  }
  op_ = Op::kGet;
  get_request_ = std::move(request);
  get_callback_ = std::move(callback);

  request_options_ = base::DictValue();
  request_options_.Set("userVerification", UvName(get_request_->user_verification));
  request_options_.Set("allowCredentials", static_cast<int>(get_request_->allow_list.size()));
  base::ListValue extensions;
  if (!options.prf_inputs.empty()) extensions.Append("prf");
  if (options.large_blob_read || options.large_blob_write) extensions.Append("largeBlob");
  if (get_request_->get_cred_blob) extensions.Append("getCredBlob");
  if (get_request_->hmac_secret) extensions.Append("hmacGetSecret");
  request_options_.Set("extensions", std::move(extensions));

  Vault* v = vault();
  if (v->dialog_busy()) {
    Begin(Kind::kBusy, {});
    return;
  }
  if (!v->hello_available()) {
    Begin(conditional_ ? Kind::kConditionalGet : Kind::kUnavailable, {});
    return;
  }
  std::vector<const StoredCredential*> candidates = Candidates(*get_request_);
  if (conditional_) {
    Begin(Kind::kConditionalGet, std::move(candidates));
    return;
  }
  if (candidates.empty()) {
    // Windows offers a phone or a security key instead; the user cancels.
    Begin(Kind::kUnavailable, {});
    return;
  }
  Begin(Kind::kGet, std::move(candidates));
}

void HelloAuthenticator::GetPlatformCredentialInfoForRequest(
    const device::CtapGetAssertionRequest& request,
    const device::CtapGetAssertionOptions& options,
    GetPlatformCredentialInfoForRequestCallback callback) {
  std::vector<device::DiscoverableCredentialMetadata> result;
  Vault* v = vault();
  if (v->hello_available()) {
    for (const StoredCredential* c : Candidates(request)) {
      result.emplace_back(
          device::AuthenticatorType::kOther, c->rp_id, c->id,
          device::PublicKeyCredentialUserEntity(c->user_handle, c->user_name,
                                                c->user_display_name),
          /*provider_name=*/std::nullopt, c->last_used);
    }
  }
  const auto status =
      result.empty() ? device::FidoRequestHandlerBase::RecognizedCredential::
                           kNoRecognizedCredential
                     : device::FidoRequestHandlerBase::RecognizedCredential::
                           kHasRecognizedCredential;
  base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
      FROM_HERE, base::BindOnce(std::move(callback), std::move(result), status));
}

device::FidoAuthenticator::PINUVDisposition
HelloAuthenticator::PINUVDispositionForMakeCredential(
    const device::CtapMakeCredentialRequest& request,
    const device::FidoRequestHandlerBase::Observer* observer) {
  return PINUVDisposition::kNoTokenInternalUV;
}

device::FidoAuthenticator::PINUVDisposition
HelloAuthenticator::PINUVDispositionForGetAssertion(
    const device::CtapGetAssertionRequest& request,
    const device::FidoRequestHandlerBase::Observer* observer) {
  return PINUVDisposition::kNoTokenInternalUV;
}

std::optional<base::span<const int32_t>> HelloAuthenticator::GetAlgorithms() {
  return base::span<const int32_t>(kAlgorithms);
}

void HelloAuthenticator::Cancel() {
  // Chrome ended the request (page abort, navigation, timeout): the promise
  // settles now, but an open Windows dialog stays until the user closes it.
  if (op_ == Op::kNone) {
    return;
  }
  timer_.Stop();
  make_callback_.Reset();
  get_callback_.Reset();
  if (dialog_shown_) {
    dialog_shown_ = false;
    vault()->Linger(request_id_, frame_);
    Finish("aborted", /*dialog_open=*/true);
  } else {
    Finish("aborted");
  }
}

device::AuthenticatorType HelloAuthenticator::GetType() const {
  return device::AuthenticatorType::kOther;
}

std::string HelloAuthenticator::GetId() const {
  return "kuromium-windows-hello";
}

std::string HelloAuthenticator::GetDisplayName() const {
  return "Windows Hello";
}

const device::AuthenticatorSupportedOptions& HelloAuthenticator::Options()
    const {
  static const base::NoDestructor<device::AuthenticatorSupportedOptions>
      options([] {
        device::AuthenticatorSupportedOptions o;
        o.is_platform_device =
            device::AuthenticatorSupportedOptions::PlatformDevice::kYes;
        o.supports_resident_key = true;
        o.user_verification_availability = device::
            AuthenticatorSupportedOptions::UserVerificationAvailability::
                kSupportedAndConfigured;
        return o;
      }());
  return *options;
}

std::optional<device::FidoTransportProtocol>
HelloAuthenticator::AuthenticatorTransport() const {
  return device::FidoTransportProtocol::kInternal;
}

base::WeakPtr<device::FidoAuthenticator> HelloAuthenticator::GetWeakPtr() {
  return weak_factory_.GetWeakPtr();
}

bool HelloAuthenticator::is_conditional_get() const {
  return op_ == Op::kGet && kind_ == Kind::kConditionalGet;
}

std::vector<const StoredCredential*> HelloAuthenticator::Candidates(
    const device::CtapGetAssertionRequest& request) {
  std::vector<const StoredCredential*> out;
  for (const auto& c : vault()->credentials()) {
    if (c->rp_id != request.rp_id) {
      continue;
    }
    if (!request.allow_list.empty() &&
        std::ranges::none_of(request.allow_list, [&](const auto& d) {
          return d.id == c->id;
        })) {
      continue;
    }
    out.push_back(c.get());
  }
  // Windows lists the most recently used passkey first.
  std::ranges::stable_sort(out, [](const StoredCredential* a,
                                   const StoredCredential* b) {
    const base::Time ta = a->last_used.is_null() ? a->created : a->last_used;
    const base::Time tb = b->last_used.is_null() ? b->created : b->last_used;
    return ta > tb;
  });
  return out;
}

base::TimeDelta HelloAuthenticator::Sample(double min_seconds,
                                           double max_seconds) const {
  return SampleDelay(vault()->policy(), min_seconds, max_seconds);
}

void HelloAuthenticator::Begin(Kind kind,
                               std::vector<const StoredCredential*> candidates) {
  Vault* v = vault();
  kind_ = kind;
  request_id_ = v->NewRequestId();
  v->RegisterPending(request_id_, weak_factory_.GetWeakPtr());

  const bool silent = kind == Kind::kBusy || kind == Kind::kConditionalGet ||
                      kind == Kind::kConditionalCreate;
  base::DictValue params;
  params.Set("requestId", request_id_);
  params.Set("kind", KindName(static_cast<int>(kind)));
  params.Set("rpId", op_ == Op::kCreate ? make_request_->rp.id
                                        : get_request_->rp_id);
  if (op_ == Op::kCreate) {
    base::DictValue user;
    user.Set("name", make_request_->user.name.value_or(""));
    user.Set("displayName", make_request_->user.display_name.value_or(""));
    params.Set("user", std::move(user));
  }
  base::ListValue list;
  for (const StoredCredential* c : candidates) {
    base::DictValue entry;
    entry.Set("credentialId", B64(c->id));
    entry.Set("userName", c->user_name);
    entry.Set("userDisplayName", c->user_display_name);
    list.Append(std::move(entry));
  }
  params.Set("candidates", std::move(list));
  params.Set("options", request_options_.Clone());
  params.Set("awaiting", kind != Kind::kBusy &&
                             (v->policy().intercept || silent));
  v->Emit("Kuromium.passkeyRequest", std::move(params));

  if (kind == Kind::kBusy) {
    Fail();
    return;
  }
  if (silent) {
    // Nothing is on screen until the user picks a passkey from the autofill
    // list (conditional get); a conditional create never shows anything.
    return;
  }
  timer_.Start(FROM_HERE, Sample(kDialogOpensMin, kDialogOpensMax),
               base::BindOnce(&HelloAuthenticator::ShowDialog,
                              weak_factory_.GetWeakPtr()));
}

void HelloAuthenticator::OpenDialog() {
  if (!dialog_shown_) {
    dialog_shown_ = true;
    vault()->DialogOpened(request_id_, frame_);
  }
}

void HelloAuthenticator::ShowDialog() {
  OpenDialog();
  if (!vault()->policy().intercept) {
    AnswerAutomatically();
  }
}

void HelloAuthenticator::AnswerAutomatically() {
  // The persona's user answers the dialog: a get asks for the PIN at once; a
  // create first shows "Save passkey ... Continue", then the PIN; a dialog that
  // cannot succeed is read and dismissed.
  const bool approve =
      kind_ == Kind::kGet ||
      (kind_ == Kind::kCreate && vault()->policy().allow_create);
  base::TimeDelta delay;
  if (!approve) {
    delay = Sample(2.0, 6.0);
  } else if (kind_ == Kind::kCreate) {
    delay = Sample(2.5, 6.0);
  } else {
    delay = Sample(1.5, 3.5);
  }
  timer_.Start(FROM_HERE, delay,
               base::BindOnce(&HelloAuthenticator::Decide,
                              weak_factory_.GetWeakPtr(), approve,
                              std::nullopt));
}

bool HelloAuthenticator::Resolve(
    bool approve,
    std::optional<std::vector<uint8_t>> credential_id) {
  if (op_ == Op::kNone || request_id_.empty()) {
    return false;
  }
  if (approve && is_conditional_get() && !dialog_shown_) {
    return SelectAutofill(std::move(credential_id));
  }
  timer_.Stop();
  OpenDialog();
  const bool can_succeed = kind_ == Kind::kCreate || kind_ == Kind::kGet ||
                           kind_ == Kind::kConditionalGet;
  if (!approve || !can_succeed) {
    Fail();
    return true;
  }
  // The person confirmed the dialog; Windows Hello now takes the PIN.
  chosen_credential_ = std::move(credential_id);
  timer_.Start(FROM_HERE, Sample(1.5, 3.5),
               base::BindOnce(&HelloAuthenticator::AfterUserVerification,
                              weak_factory_.GetWeakPtr()));
  return true;
}

bool HelloAuthenticator::SelectAutofill(
    std::optional<std::vector<uint8_t>> credential_id) {
  if (!is_conditional_get() || dialog_shown_) {
    return false;
  }
  timer_.Stop();
  chosen_credential_ = std::move(credential_id);
  // Picking the passkey opens the Windows Hello PIN dialog.
  timer_.Start(FROM_HERE, Sample(0.6, 1.5),
               base::BindOnce(&HelloAuthenticator::OnAutofillPicked,
                              weak_factory_.GetWeakPtr()));
  return true;
}

void HelloAuthenticator::OnAutofillPicked() {
  OpenDialog();
  timer_.Start(FROM_HERE, Sample(1.5, 3.5),
               base::BindOnce(&HelloAuthenticator::AfterUserVerification,
                              weak_factory_.GetWeakPtr()));
}

void HelloAuthenticator::Decide(
    bool approve,
    std::optional<std::vector<uint8_t>> credential_id) {
  const bool can_succeed = kind_ == Kind::kCreate || kind_ == Kind::kGet ||
                           kind_ == Kind::kConditionalGet;
  if (!approve || !can_succeed) {
    Fail();
    return;
  }
  chosen_credential_ = std::move(credential_id);
  AfterUserVerification();
}

void HelloAuthenticator::AfterUserVerification() {
  if (op_ == Op::kCreate) {
    CompleteCreate();
  } else if (op_ == Op::kGet) {
    CompleteGet();
  }
}

void HelloAuthenticator::CompleteCreate() {
  Vault* v = vault();
  const device::CtapMakeCredentialRequest& req = *make_request_;
  const std::optional<int32_t> algorithm =
      PickAlgorithm(req.public_key_credential_params);
  if (!algorithm) {
    Fail();
    return;
  }
  auto key = std::make_unique<device::VirtualFidoDevice::PrivateKey>(
      static_cast<device::CoseAlgorithmIdentifier>(*algorithm));
  std::vector<uint8_t> credential_id = crypto::RandBytesAsVector(32);
  const std::string aaguid = v->aaguid();
  const auto aaguid_bytes = AaguidBytes(aaguid);
  const auto rp_id_hash = crypto::hash::Sha256(req.rp.id);

  device::AttestedCredentialData attested(aaguid_bytes, credential_id,
                                          key->GetPublicKey());
  device::AuthenticatorData authenticator_data(
      rp_id_hash, /*user_present=*/true, /*user_verified=*/true,
      /*backup_eligible=*/false, /*backup_state=*/false, /*sign_counter=*/0,
      std::move(attested), /*extensions=*/std::nullopt);
  device::AuthenticatorMakeCredentialResponse response(
      device::FidoTransportProtocol::kInternal,
      device::AttestationObject(
          std::move(authenticator_data),
          std::make_unique<device::NoneAttestationStatement>()));
  // Windows Hello credentials are always discoverable.
  response.is_resident_key = true;
  response.transports.emplace();
  response.transports->insert(device::FidoTransportProtocol::kInternal);

  auto stored = std::make_unique<StoredCredential>();
  stored->rp_id = req.rp.id;
  stored->id = credential_id;
  stored->user_handle = req.user.id;
  stored->user_name = req.user.name.value_or("");
  stored->user_display_name = req.user.display_name.value_or("");
  stored->key = std::move(key);
  stored->sign_count = 0;
  stored->aaguid = aaguid;
  stored->created = base::Time::Now();
  base::DictValue record = v->Serialize(*stored, /*with_private_key=*/true);
  v->credentials().push_back(std::move(stored));

  created_credential_id_ = credential_id;
  chosen_credential_ = credential_id;
  make_response_ = std::move(response);
  v->Persist(request_id_, "create", std::move(record),
             base::BindOnce(&HelloAuthenticator::OnPersisted,
                            weak_factory_.GetWeakPtr()));
}

void HelloAuthenticator::CompleteGet() {
  Vault* v = vault();
  const device::CtapGetAssertionRequest& req = *get_request_;
  std::vector<const StoredCredential*> candidates = Candidates(req);
  if (candidates.empty()) {
    Fail();
    return;
  }
  const StoredCredential* pick = candidates.front();
  if (chosen_credential_) {
    for (const StoredCredential* c : candidates) {
      if (c->id == *chosen_credential_) {
        pick = c;
      }
    }
  }
  StoredCredential* credential = v->Find(pick->rp_id, pick->id);
  previous_sign_count_ = credential->sign_count;
  credential->sign_count++;
  credential->last_used = base::Time::Now();

  const auto rp_id_hash = crypto::hash::Sha256(req.rp_id);
  device::AuthenticatorData authenticator_data(
      rp_id_hash, /*user_present=*/true, /*user_verified=*/true,
      /*backup_eligible=*/false, /*backup_state=*/false,
      credential->sign_count, /*attested_credential_data=*/std::nullopt,
      /*extensions=*/std::nullopt);
  std::vector<uint8_t> signed_data = authenticator_data.SerializeToByteArray();
  signed_data.insert(signed_data.end(), req.client_data_hash.begin(),
                     req.client_data_hash.end());
  std::vector<uint8_t> signature = credential->key->Sign(signed_data);

  device::AuthenticatorGetAssertionResponse response(
      std::move(authenticator_data), std::move(signature),
      device::FidoTransportProtocol::kInternal);
  response.credential = device::PublicKeyCredentialDescriptor(
      device::CredentialType::kPublicKey, credential->id);
  response.user_entity = device::PublicKeyCredentialUserEntity(
      credential->user_handle, credential->user_name,
      credential->user_display_name);

  chosen_credential_ = credential->id;
  get_response_ = std::move(response);
  v->Persist(request_id_, "assert",
             v->Serialize(*credential, /*with_private_key=*/false),
             base::BindOnce(&HelloAuthenticator::OnPersisted,
                            weak_factory_.GetWeakPtr()));
}

void HelloAuthenticator::OnPersisted(bool ok) {
  Vault* v = vault();
  if (!ok) {
    // The caller could not store the result: the page must not see a passkey
    // (or a counter) that is not saved anywhere.
    if (op_ == Op::kCreate) {
      v->Erase(created_credential_id_);
      make_response_.reset();
    } else if (op_ == Op::kGet && chosen_credential_) {
      if (StoredCredential* c =
              v->Find(get_request_->rp_id, *chosen_credential_)) {
        c->sign_count = previous_sign_count_;
      }
      get_response_.reset();
    }
    Fail();
    return;
  }
  if (op_ == Op::kCreate && make_callback_) {
    base::OnceClosure settle =
        base::BindOnce(std::move(make_callback_),
                       device::MakeCredentialStatus::kSuccess,
                       std::move(make_response_));
    CloseDialogAndSettle(std::move(settle));
    Finish("success");
  } else if (op_ == Op::kGet && get_callback_) {
    std::vector<device::AuthenticatorGetAssertionResponse> responses;
    responses.push_back(std::move(*get_response_));
    get_response_.reset();
    base::OnceClosure settle = base::BindOnce(
        std::move(get_callback_), device::GetAssertionStatus::kSuccess,
        std::move(responses));
    CloseDialogAndSettle(std::move(settle));
    Finish("success");
  }
}

void HelloAuthenticator::Fail() {
  timer_.Stop();
  if (op_ == Op::kCreate && make_callback_) {
    const auto status =
        kind_ == Kind::kExcluded
            ? device::MakeCredentialStatus::kWinInvalidStateError
            : device::MakeCredentialStatus::kUserConsentDenied;
    CloseDialogAndSettle(
        base::BindOnce(std::move(make_callback_), status, std::nullopt));
    Finish(kind_ == Kind::kExcluded ? "excluded" : "cancelled");
  } else if (op_ == Op::kGet && get_callback_) {
    CloseDialogAndSettle(base::BindOnce(
        std::move(get_callback_), device::GetAssertionStatus::kUserConsentDenied,
        std::vector<device::AuthenticatorGetAssertionResponse>()));
    Finish("cancelled");
  } else {
    Finish("cancelled");
  }
}

void HelloAuthenticator::CloseDialogAndSettle(base::OnceClosure settle) {
  timer_.Stop();
  base::TimeDelta delay;
  if (dialog_shown_) {
    // The dialog closes and the window gets the foreground back before the
    // promise settles (Chrome also re-checks page focus on success).
    dialog_shown_ = false;
    vault()->DialogClosed(request_id_, frame_);
    delay = kSettleAfterFocus;
  }
  base::SequencedTaskRunner::GetCurrentDefault()->PostDelayedTask(
      FROM_HERE, std::move(settle), delay);
}

void HelloAuthenticator::Finish(std::string_view outcome, bool dialog_open) {
  Vault* v = Vault::Get(context_key_);
  if (v && !request_id_.empty()) {
    if (op_ == Op::kCreate && outcome != "success" &&
        !created_credential_id_.empty()) {
      // Created but never delivered to the page: forget it.
      v->Erase(created_credential_id_);
    }
    base::DictValue params;
    params.Set("requestId", request_id_);
    params.Set("outcome", outcome);
    params.Set("dialogOpen", dialog_open);
    if (chosen_credential_) {
      params.Set("credentialId", B64(*chosen_credential_));
    }
    v->UnregisterPending(request_id_);
    v->Emit("Kuromium.passkeyRequestEnded", std::move(params));
  }
  op_ = Op::kNone;
  request_id_.clear();
}

HelloDiscovery::HelloDiscovery(const void* context_key,
                               FrameId frame,
                               bool conditional)
    : FidoDiscoveryBase(device::FidoTransportProtocol::kInternal),
      authenticator_(std::make_unique<HelloAuthenticator>(context_key, frame,
                                                          conditional)) {}

HelloDiscovery::~HelloDiscovery() = default;

void HelloDiscovery::Start() {
  base::SequencedTaskRunner::GetCurrentDefault()->PostTask(
      FROM_HERE, base::BindOnce(&HelloDiscovery::NotifyStarted,
                                weak_factory_.GetWeakPtr()));
}

void HelloDiscovery::NotifyStarted() {
  if (observer()) {
    observer()->DiscoveryStarted(this, /*success=*/true,
                                 {authenticator_.get()});
  }
}

}  // namespace kuromium::passkeys
