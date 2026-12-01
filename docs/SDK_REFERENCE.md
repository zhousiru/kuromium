# Kuromium SDK, CLI Flags & CDP Protocol Reference

## 1. Python SDK (`sdk/python/kuromium`)

### Launch Entrypoints

| Function | Description |
|---|---|
| `kuromium.launch(playwright, **kwargs)` | Sync Playwright `chromium.launch(...)` drop-in |
| `kuromium.launch_async(playwright, **kwargs)` | Async Playwright `chromium.launch(...)` drop-in |
| `kuromium.launch_context(playwright, **kwargs)` | Launches browser + returns a configured `BrowserContext` (intercepts `locale`/`timezone_id` into C++ flags) |
| `kuromium.launch_context_async(playwright, **kwargs)` | Async counterpart of `launch_context` |
| `kuromium.launch_persistent_context(playwright, user_data_dir, **kwargs)` | Persistent profile with atomic `.kuromium-seed` creation and Linux Widevine hint pre-seeding |
| `kuromium.launch_persistent_context_async(playwright, user_data_dir, **kwargs)` | Async counterpart of `launch_persistent_context` |
| `kuromium.build_launch_options(**kwargs)` | Returns raw kwargs dict (`executable_path`, `headless`, `ignore_default_args`, `args`, `proxy`) for custom Playwright / Patchright integration |
| `kuromium.KuromiumServer` | Context manager launching a raw CDP WebSocket server (`srv.cdp_url`) for `connect_over_cdp` |

### Key Launch Options

| Parameter | Type | Default | Description |
|---|---|---|---|
| `executable_path` | `str \| None` | auto | Explicit path to `kuromium` wrapper (falls back to `KUROMIUM_BINARY` and standard locations) |
| `headless` | `bool` | `True` | Uses `--headless=new` when `True` |
| `seed` | `int \| str \| None` | random | Deterministic persona + Canvas noise seed |
| `os_name` | `str \| None` | `"windows"` | Target OS family (`"windows"`, `"macos"`, `"linux"`); CPU architecture stays locked to host, so `"macos"` (Apple Silicon only) raises `ValueError` on x86_64 hosts |
| `browserforge` | `bool` | `False` | Deprecated and ignored: hardware is always sampled by the browser's single C++ sampler from the BrowserForge-derived catalog (`device_catalog.inc`) |
| `persona` | `PersonaProfile \| dict \| None` | `None` | **Root variables only** (`seed`, `os`, `languages`, `uiLocale`, `timezone`, `devicePixelRatio`, `deviceClass`, `catalogIndex`, `officeFonts`, `windowsHello`, `hasWebcam`, `bluetoothAvailable`, …). Derived keys (`webglRenderer`, `hardwareConcurrency`, `screenWidth`, …) raise `ValueError` |
| `timezone` | `str \| None` | `"America/New_York"` | IANA timezone synced across process `TZ`, Blink `TimeZoneController`, `Intl`, and Workers |
| `languages` | `str \| None` | `"en-US,en"` | Comma-separated language list synced across `navigator.languages`, HTTP `Accept-Language`, and the default `KeyboardLayoutMap`; also the default for `ui_locale` |
| `webrtc_ip` | `str \| None` | `None` | Public exit IP substituted **only** on real STUN `srflx` candidates (never fabricates `srflx` without STUN) |
| `geo` | `(lat, lon[, acc])` | `None` | Native C++ Geolocation override |
| `geoip` | `bool` | `False` | Auto-resolve exit IP via proxy to populate `timezone`, `languages`, `webrtc_ip`, and `geo` |
| `proxy` | `str \| dict \| None` | `None` | HTTP/HTTPS/SOCKS5 proxy config |
| `remote_dns` | `bool` | `True` | Adds `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1` for SOCKS proxies |
| `ipv4_only` | `bool` | `False` | Enables unified IPv4-only DNS (`net::DnsQueryType::A`), IPv6 literal suppression, and WebRTC IPv6 drop |
| `socks5_udp` | `bool` | `False` | **Rejected** (`ValueError`): SOCKS5 UDP ASSOCIATE is not implemented, so WebRTC UDP would bypass the proxy. With a proxy the WebRTC policy is always `disable_non_proxied_udp`; without one Chrome's default policy applies |
| `device_pixel_ratio` | `float \| None` | `1.0` | Persona DPR; values > 1 also force the real device scale factor so layout snaps like Windows Chrome |
| `device_class` | `"desktop" \| "laptop" \| None` | sampled | Constrains the catalog entry (battery, Bluetooth, webcam follow it) |
| `catalog_index` | `int \| None` | sampled | Pin an exact `device_catalog.inc` entry |
| `ui_locale` | `str \| None` | from `languages` | Windows display language: the application locale (browser UI strings such as the `<input type=file>` button, default `Intl`/ICU locale), system-ui font, Narrator voices, FOD fonts |
| `office_fonts` / `windows_hello` / `webcam` / `bluetooth` | `bool \| None` | sampled | Software/hardware roots (Office font pack, Windows Hello, camera, Bluetooth adapter) |
| `font_dir` | `str \| None` | `KUROMIUM_FONT_DIR` | Real Windows fonts directory → font mode `real` (no aliases); otherwise `compat` with bundled open fonts (approximate Latin metrics, no non-Latin scripts; a warning is emitted). Applied by the `kuromium` launcher wrapper: `ValueError` if `executable_path` is a bare `chrome` |
| `sandbox` | `bool \| None` | auto | Chromium sandbox; auto-enabled when user namespaces work (`unshare -Ur`), otherwise `--no-sandbox` |
| `strip_automation_lifecycle` | `bool` | `False` | Real-Chrome tab lifecycle: removes Playwright's bfcache/background-throttling switches, ignores its per-page focus emulation, and gives each identity one foreground window, so background tabs are hidden, throttled and frozen by Chrome itself (off by default: automation reliability depends on them) |
| `gpu_mode` | `"swiftshader" \| "hardware" \| "auto"` | `"swiftshader"` | Controls software SwiftShader vs real hardware GPU pass-through (see [HARDWARE_GPU.md](HARDWARE_GPU.md)) |
| `gpu_pci` | `str \| None` | `None` | Pin a specific PCI BusID (e.g. `"0000:01:00.0"`) |
| `humanize` | `bool` | `False` | Transparently patches Playwright `page`/`context`/`locator` methods to route through CDP `Page.createIsolatedWorld` |
| `human_preset` | `"default" \| "careful" \| "fast"` | `"default"` | Kinematics timing preset for `humanize=True` |
| `audio_noise` | `bool \| None` | `None` (`False`) | Opt-in `OfflineAudioContext` micro-noise (default OFF to match stock Chrome) |
| `rects_noise` | `bool \| None` | `None` (`False`) | Opt-in `DOMRect` micro-noise (default OFF to preserve `getBoundingClientRect == getClientRects[0]`) |
| `color_scheme` | `"light" \| "dark" \| None` | `None` | Override `prefers-color-scheme` |
| `keyboard_layout` | `str \| None` | auto | Override `KeyboardLayoutMap` (`"US"`, `"UK"`, `"DE"`, `"FR"`, `"JP"`) |

---

## 2. Engine CLI Flags (`--kuromium-*`)

All `--kuromium-*` switches are consumed during browser startup into the `memfd` shared-memory struct and immediately scrubbed from `base::CommandLine` so child processes and `/proc/cmdline` inspection never observe them.

| Flag | Example | Purpose |
|---|---|---|
| `--kuromium-seed=<u64>` | `--kuromium-seed=123456789` | Deterministic persona & noise seed |
| `--kuromium-os=<name>` | `--kuromium-os=windows` | OS family (`windows`, `macos`, `linux`) |
| `--kuromium-persona-file=<path>` | `--kuromium-persona-file=/tmp/p.kuromium-tmp.json` | Tick-0 JSON persona loader (auto-deletes files ending in `.kuromium-tmp.json`) |
| `--kuromium-timezone=<iana>` | `--kuromium-timezone=Asia/Tokyo` | Process + Blink + Worker timezone |
| `--kuromium-languages=<csv>` | `--kuromium-languages=ja-JP,ja,en` | Navigator + ICU + HTTP `Accept-Language` + TTS voices |
| `--kuromium-webrtc-ip=<ip>` | `--kuromium-webrtc-ip=203.0.113.42` | Real STUN `srflx` exit IP override |
| `--kuromium-geo=<lat,lon[,acc]>` | `--kuromium-geo=35.6762,139.6503,30` | Native Geolocation override |
| `--kuromium-audio-noise=<on\|off>` | `--kuromium-audio-noise=off` | Toggle `OfflineAudioContext` noise (default `off`) |
| `--kuromium-rects-noise=<on\|off>` | `--kuromium-rects-noise=off` | Toggle `DOMRect` noise (default `off`) |
| `--kuromium-noise-mode=<mode>` | `--kuromium-noise-mode=standard` | Canvas noise mode (`standard`, `off`) |
| `--kuromium-gpu-mode=<mode>` | `--kuromium-gpu-mode=hardware` | `swiftshader` or `hardware` (scrubs `--enable-unsafe-swiftshader`) |
| `--kuromium-ipv4-only` | `--kuromium-ipv4-only` | Unified IPv4-only DNS + IPv6 literal & WebRTC suppression |
| `--kuromium-socks5-udp` | — | Ignored (logged): SOCKS5 UDP is not implemented |
| `--kuromium-dpr=<f>` | `--kuromium-dpr=1.25` | Persona DPR (also forces the device scale factor) |
| `--kuromium-device-class=<c>` | `--kuromium-device-class=laptop` | Catalog constraint |
| `--kuromium-catalog-index=<n>` | `--kuromium-catalog-index=12` | Exact catalog entry |
| `--kuromium-ui-locale=<loc>` | `--kuromium-ui-locale=ja-JP` | Windows display language (application locale: UI strings, default `Intl` locale) |
| `--kuromium-office-fonts` / `--kuromium-windows-hello` / `--kuromium-webcam` / `--kuromium-bluetooth` `=<on\|off>` | `--kuromium-webcam=off` | Software/hardware roots |
| `--kuromium-strip-automation-lifecycle` | — | Remove Playwright bfcache/throttling switches; acknowledge `Emulation.setFocusEmulationEnabled` without applying it |
| `--kuromium-color-scheme=<mode>` | `--kuromium-color-scheme=dark` | `light` or `dark` |
| `--kuromium-keyboard-layout=<id>` | `--kuromium-keyboard-layout=DE` | `US`, `UK`, `DE`, `FR`, `JP` |

---

## 3. Custom CDP Protocol Domain (`Kuromium.*`)

Every command operates strictly on the caller's `BrowserContext` shared-memory slot (`DevToolsSession` isolation) so multiple contexts in one Chromium process never bleed into each other.

| Method | Parameters | Returns |
|---|---|---|
| `Kuromium.getPersona` | `{}` | Current persona snapshot (`seed`, `os`, `timezone`, `languages`, `hardwareConcurrency`, `deviceMemory`, `webglVendor`, `webglRenderer`, `screenWidth`, `screenHeight`, `ipv4Only`, etc.) |
| `Kuromium.setPersona` | Root variables only (see `persona` above) | Updated persona snapshot. **Only before the context's first navigation** (an http(s)/file/data/blob main-frame commit; the flag is sticky: closing the tab or going back to `about:blank` does not clear it). Afterwards, with derived keys, or with values the host cannot deliver (`os: "macos"` on x86_64, a non-Intel-iGPU `catalogIndex` in CPU rendering) the command returns a CDP error. Create a new context to switch identity. `Kuromium.onRestore` was removed for the same reason |
| `Kuromium.humanTrajectory` | `{ fromX, fromY, toX, toY, seed? }` | `{ points: [{ x, y, dtMs }, ...] }` generated by C++ Fitts's-law / Bézier kinematics |
| `Kuromium.humanTypePlan` | `{ text, seed? }` | `{ steps: [{ delayMs, holdMs }, ...] }` generated by C++ typing cadence planner |
| `Kuromium.setWindowState` | `{ state: "active" \| "inactive" \| "occluded" \| "minimized", targetId? }` | Tab lifecycle snapshot. Acts on the window holding the tab (`targetId`: any tab of it; default: the page session's tab); only the window's front tab changes visibility/focus, nothing is frozen. Native paths: widget activation, native window occlusion, minimize. Activating a window any other way (`Page.bringToFront`, `Target.activateTarget`) also uncovers and restores it. Use `Browser.getWindowForTarget` for window ids |
| `Kuromium.setFreezingVote` | `{ vote: boolean, targetId? }` | Tab lifecycle snapshot. Performance-manager freezing vote (as for a collapsed tab group); Chrome's freezing policy decides |
| `Kuromium.getTabLifecycle` | `{ targetId? }` | `{ visibility, windowState, freezingVote, frozen, cannotFreezeReasons }` |
| `Kuromium.humanScrollPlan` | `{ deltaY, seed? }` | `{ steps: [{ deltaY, dtMs }, ...] }`: one-notch (±100 px) wheel steps, `deltaY` rounded to whole notches |
| `Kuromium.passkeyConfigure` | `{ allowCreate?, intercept?, persist?, ackTimeoutMs?, timing?: "human" \| "fast", events? }` | `{ available, aaguid, keyProtection, deviceBinding, credentials, policy }`. Sets the context's Windows Hello policy (only the given keys change) and subscribes this session to the passkey events |
| `Kuromium.passkeyInfo` | `{}` | Same shape as `passkeyConfigure` |
| `Kuromium.passkeyAdd` | `{ records: PasskeyRecord[] }` | `{ added, rejected: [{ credentialId, reason }] }`; `reason`: `bindingMismatch`, `unavailable`, `invalid`, `invalidKey`, `unsupportedAlgorithm`. A known credential keeps the higher `signCount` |
| `Kuromium.passkeyList` | `{ rpId? }` | `{ records }` without private keys |
| `Kuromium.passkeyRemove` | `{ credentialIds }` | `{ removed }` |
| `Kuromium.passkeyResolve` | `{ requestId, action: "approve" \| "cancel", credentialId? }` | Answers a simulated Windows Hello dialog, or dismisses one left open after its request ended |
| `Kuromium.passkeySelectAutofill` | `{ credentialId?, requestId? }` | `{ requestId }`: the user picks a passkey from the autofill list of a pending conditional `get()` |
| `Kuromium.passkeyAck` | `{ requestId, ok }` | Confirms (or refuses) a `passkeyPersist`; the page sees the result only after `ok: true` |

Passkey events (sessions that called `passkeyConfigure`): `Kuromium.passkeyRequest`
`{ requestId, kind, rpId, user?, candidates, options, awaiting }` (`kind`: `create`, `get`, `conditionalGet`,
`excluded`, `unavailable`, `conditionalCreate`, `busy`; `options`: what the RP asked for — `attestation`,
`userVerification`, `residentKey`, `authenticatorAttachment`, `algorithms`, `excludeCredentials` /
`allowCredentials` counts, `extensions`), `Kuromium.passkeyPersist` `{ requestId, op: "create" \| "assert", record }`,
`Kuromium.passkeyRequestEnded` `{ requestId, outcome: "success" \| "cancelled" \| "excluded" \| "aborted", dialogOpen, credentialId? }`,
`Kuromium.passkeyDialogClosed` `{ requestId }` (a dialog left open after its request ended was dismissed).

`PasskeyRecord`: `{ version: 1, rpId, credentialId, userHandle, userName, userDisplayName, algorithm, privateKey?,
signCount, aaguid, deviceBinding, createdAt, lastUsedAt? }` (binary fields base64url, times in ms since the Unix epoch).

Python wrapper:

```python
from kuromium import KuromiumCDP, AsyncKuromiumCDP

cdp = KuromiumCDP(page)
print(cdp.get_persona())
# Fresh context, before its first navigation:
cdp.set_persona(timezone="Asia/Tokyo", languages="ja-JP,ja")
# A new identity is a new context: browser.new_context() + set_persona(seed=...)

# Tab lifecycle (with strip_automation_lifecycle=True):
cdp.set_window_state("inactive")          # another app in front: blur only
cdp.set_freezing_vote(True, target_id=bg) # freeze bg once Chrome's policy allows
print(cdp.get_tab_lifecycle(target_id=bg))

# Async counterpart:
# cdp = AsyncKuromiumCDP(page)
# await cdp.set_persona(timezone="Asia/Tokyo")
```

---

## 4. TypeScript / Node.js SDK (`sdk/js/src/index.ts`)

Exports mirror the Python SDK:
- `buildLaunchOptions(opts)`
- `launch(chromium, opts)` / `launchContext(chromium, opts)` / `launchPersistentContext(chromium, userDataDir, opts)` (supports `humanize`, `humanPreset`, `humanConfig`)
- `ensurePersistentSeed(userDataDir, explicitSeed)` / `seedWidevineHint(userDataDir, binaryPath)`
- `getPersona(cdp)` / `setPersona(cdp, overrides)`
- `setWindowState(cdp, state, targetId?)` / `setFreezingVote(cdp, vote, targetId?)` / `getTabLifecycle(cdp, targetId?)`
- `IsolatedWorld` / `HumanEngine` / `HUMAN_PRESETS` / `resolveHumanConfig`
- `patchBrowser(browser, opts)` / `patchContext(context, opts)` / `patchPage(page, opts)`
- `inspectInIsolatedWorld(cdp, selector, page?, frame?)` / `humanMove` / `humanClick` / `humanScroll` / `humanFill` / `humanType`
- `humanScrollPlan(cdp, deltaY, seed?)` / `humanTypePlan(cdp, text, seed?)`
- `stealthScreenshot(page, opts)` / `verifyEd25519Manifest(manifestPath, sigPath, publicKeyPem)`
- `attachPasskeys(context, { store?, allowCreate?, intercept?, ackTimeoutMs?, timing? })` → `Passkeys` (`on("request" | "ended")`, `approve`, `cancel`, `selectAutofill`, `list`, `add`, `remove`, `configure`); see §5

---

## 5. Windows Hello passkeys

Windows personas answer WebAuthn with a Windows Hello platform authenticator (as Chrome on Windows
hands requests to `webauthn.dll`), so `isUserVerifyingPlatformAuthenticatorAvailable()` /
`getClientCapabilities()` and the actual `create()` / `get()` agree. Chrome's own WebAuthn UI is off
for these contexts, as on Windows, where the OS draws the dialog.

| Surface | Value |
|---|---|
| Attachment / transports | `"platform"` / `["internal"]` |
| Attestation | `fmt: "none"`, empty `attStmt`; AAGUID kept (Chrome keeps it for platform authenticators) |
| AAGUID | Windows Hello authenticator of the persona's key protection (`helloKeyProtection`, from the Windows version: Windows 11 → `vbs`, Windows 10 → `tpm`; no install-base split is published, so the defaults are used): `vbs` → `9ddd1817-af5a-4672-a2b9-3e3dd95000a9`, `tpm` → `08987058-cadc-4b81-b6e1-30de50dcbe96`, `software` → `6028b017-b1d4-4c02-b4b3-afcdafc96bb2`) |
| Flags | create `UP|UV|AT` (0x45), get `UP|UV` (0x05); `BE = BS = 0` (device-bound) |
| Keys | ES256 or RS256, first supported in the RP's `pubKeyCredParams`; 32-byte credential ID; always discoverable (`credProps.rk = true`) |
| Counter | 0 at creation, +1 per assertion, never decreases |
| Prompt | Simulated Windows Hello dialog: opens 1.1–2.5 s after the call, then the user answers (PIN ≈ 1.5–3.5 s; create shows "Save passkey ‥ Continue" first, ≈ 2.5–6 s); `timing: "fast"` for tests |
| Foreground (real-lifecycle mode) | The dialog takes the foreground: the page gets `blur` (stays visible, no `visibilitychange`); when it closes the page gets `focus`, then the promise settles (measured on Windows 11 25H2: focus ≈ 40 ms after the user's click, settle ≈ 2 ms later). In the default mode Playwright's focus emulation keeps pages focused, as for any other blur source |
| Page abort / navigation / timeout while the dialog is up | The promise settles at once; the dialog stays until dismissed (human pause, or `cancel()` on its request id with `intercept`); meanwhile new requests fail at once with `NotAllowedError` (`kind: "busy"`) |
| No Windows Hello (`windowsHello: false`), no matching passkey | The dialog is dismissed after a pause: `NotAllowedError` |
| `excludeCredentials` hit | `InvalidStateError` |
| Conditional `get()` (autofill), and any other non-modal mediation (e.g. ambient) | Pending until `selectAutofill()` |
| `mediation: "immediate"` | Chrome's immediate timeout ends it with `NotAllowedError` (as when no local passkey is found): Chrome's own UI, which would cancel that timeout, is off |
| Conditional `create()` (passkey upgrade) | Nothing is shown; ends with the page's timeout |

Default answers: `get()` with a matching passkey is approved; `create()` is declined unless
`allowCreate`; with `intercept` every request waits for `approve()` / `cancel()`.

Persistence: credentials live in browser memory only. With a store, a new passkey (including its
PKCS#8 private key) and every counter change go to `store.save()` before the page sees the result; a
failed save ends the request with `NotAllowedError` and nothing is kept. On attach the store's
records are loaded back. A record is bound to the persona's device (`deviceBinding`: seed, device
catalog entry, Windows build, key protection) and is refused on another device, as a Windows Hello
key cannot leave its PC. Keep the store as secret as a password.

```python
from kuromium import attach_passkeys, MemoryPasskeyStore   # async: attach_passkeys_async

store = MemoryPasskeyStore()            # or your own load()/save(record, op)/remove(id)
pk = attach_passkeys(context, store=store, allow_create=True)
pk.on("request", print)                 # every simulated Windows Hello dialog
# conditional (autofill) sign-in: click the username field, then
pk.select_autofill()
```

```ts
import { attachPasskeys } from "kuromium";
const pk = await attachPasskeys(context, { store, intercept: true });
pk.on("request", (r) => askPerson(r).then((yes) => (yes ? pk.approve(r.requestId) : pk.cancel(r.requestId))));
```

Boundaries: `attestation: "direct"` still returns `"none"` (Windows Hello would return a TPM-signed
statement that cannot be produced off-device); WebAuthn extensions beyond `credProps` (PRF,
largeBlob, credBlob) are not offered by this authenticator.
