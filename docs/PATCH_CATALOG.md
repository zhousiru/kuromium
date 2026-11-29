# Kuromium Patch Series & Overlay Catalog (Chromium 158.0.8127.88)

Kuromium keeps upstream diffs intentionally minimal: **17 atomic patches** in [`patches/series`](../patches/series) (16 in `chromium/src`, 1 in `v8`) backed by standalone C++ modules in [`src_overlay/components/kuromium/`](../src_overlay/components/kuromium/).

All 17 patches apply cleanly via `git am` from upstream tag `158.0.8127.88` with zero conflicts (`./scripts/kuromium.py patch`).

---

## 1. Out-of-Tree Core Component (`src_overlay/components/kuromium/`)

| File | Responsibility |
|---|---|
| `persona.h` / `persona.cc` | `KuromiumPersona` POD schema v2, host-arch lock (`HostArchString()`), BrowserForge `kDeviceCorpus` sampling, `--kuromium-persona-file` tick-0 JSON loader (auto-unlinks `.kuromium-tmp.json`), CLI flags (`--kuromium-audio-noise`, `--kuromium-rects-noise`, `--kuromium-ipv4-only`, `--kuromium-socks5-udp`, `--kuromium-gpu-mode`, `--kuromium-color-scheme`, `--kuromium-keyboard-layout`) |
| `device_corpus.inc` | 128 real-world desktop Chrome records generated from **BrowserForge** (`scripts/gen_browserforge_corpus.py`): 80 Windows x64, 24 macOS arm64, 12 macOS x64, 12 Linux x64; filtered under the Four Self-Consistency Axioms (zero SwiftShader/VM GPUs, Chrome spec `deviceMemory ∈ {2,4,8}`) |
| `shared_state.h` / `shared_state.cc` | `memfd_create` + seqlock lock-free IPC (`GetPersona()`, `GetPersonaGeneration()`), per-`BrowserContext` isolated memfd slots, CLI switch scrubber (removes `--enable-automation`, `--user-agent`, `--disable-ipc-flooding-protection`, `--disable-popup-blocking`, `--hide-scrollbars`, `--enable-unsafe-swiftshader` under hardware GPU mode, and `--kuromium-*`) |
| `gpu_profiles.h` / `gpu_profiles.cc` | Full WebGL1/2 D3D11/Metal/OpenGL parameter profiles & extension allowlists |
| `noise.h` / `noise.cc` | Per-origin deterministic SipHash/SHA-256 Canvas 2D & opt-in Audio/ClientRects perturbation with solid-fill canary preservation |
| `font_policy.h` / `font_policy.cc` | OS-authentic font allowlist & Linux host font isolation |
| `speech_voices.h` / `speech_voices.cc` | Locale-matched Windows & macOS `speechSynthesis` voice registry (13 locales: `en-US`, `en-GB`, `ja-JP`, `zh-CN`, `zh-TW`, `de-DE`, `fr-FR`, `es-ES`, `ko-KR`, `pt-BR`, `ru-RU`, `it-IT`, `nl-NL`) |
| `webrtc_policy.h` / `webrtc_policy.cc` | Honest STUN `srflx` IP substitution (never fabricates `srflx` from `host`/`.local`), IPv6 suppression under `ipv4_only`, `SanitizeRtcStatsIp()` for `pc.getStats()` |
| `humanize.h` / `humanize.cc` | C++ Fitts's-law / Bézier trajectory & timing generator |
| `cdp_handler.h` / `cdp_handler.cc` | Custom CDP domain `Kuromium.getPersona`, `Kuromium.setPersona`, `Kuromium.onRestore`, `Kuromium.humanTrajectory` |

---

## 2. Ordered Upstream Hook Patches (`patches/series`, 17 Patches)

| # | Patch File | Target Repo | Summary |
|---:|---|---|---|
| 1 | `01-core/0001-wire-kuromium-component-and-ipc.patch` | `chromium/src` | Wire `//components/kuromium` GN deps, `memfd_create` descriptor inheritance to Renderer/Worker/GPU/Network children, browser startup `InitBrowserPersona()` |
| 2 | `02-cdp-stealth/0001-hide-navigator-webdriver.patch` | `chromium/src` | Return `false` for `navigator.webdriver` when persona is enabled |
| 3 | `02-cdp-stealth/0002-v8-inspector-runtime-stealth.patch` | `v8` | Prevent side-effectful `Error.prepareStackTrace` & own/prototype getter traps during V8 Inspector `Runtime.enable` / `consoleAPICalled` |
| 4 | `03-navigator-ua/0001-unified-ua-and-client-hints.patch` | `chromium/src` | Unified User-Agent & UA Client Hints (`Sec-CH-UA*`, `navigator.userAgentData` low & high entropy) across HTTP navigation and Blink |
| 5 | `03-navigator-ua/0002-navigator-hardware-platform-lang.patch` | `chromium/src` | `navigator.platform`, `hardwareConcurrency`, `deviceMemory`, `languages`, and standard 5-plugin list across Window & Workers |
| 6 | `04-gpu-webgl-webgpu/0001-webgl-webgpu-full-coherence.patch` | `chromium/src` | WebGL1/2 vendor/renderer/params/extensions/`readPixels` (including `OffscreenCanvas`) and WebGPU `GPUAdapterInfo` / non-fallback adapter |
| 7 | `05-canvas-rects/0001-canvas-and-client-rects-noise.patch` | `chromium/src` | Per-origin deterministic Canvas 2D noise (with solid-fill canary protection) and opt-in `ClientRects` micro-noise |
| 8 | `06-fonts/0001-font-isolation-and-allowlist.patch` | `chromium/src` | Gate Linux host font enumeration in Blink `FontCache` against persona OS font allowlist |
| 9 | `07-audio-media/0001-audio-speech-mediadevices.patch` | `chromium/src` | Opt-in `OfflineAudioContext` noise (`audio_noise_enabled` default OFF), OS-authentic `speechSynthesis.getVoices()`, desktop `mediaDevices.enumerateDevices()` |
| 10 | `08-screen-window/0001-screen-window-media-permissions.patch` | `chromium/src` | Screen dimensions & OS taskbar/menu insets, `outerWidth`/`outerHeight` Chrome UI chrome delta, DPR, CSS `pointer: fine`/`hover: hover`, `Notification.permission` |
| 11 | `08-screen-window/0002-css-activetext-device-query-and-icu-locale.patch` | `chromium/src` | CSS `ActiveText` system color, `(device-width/height)` media queries, renderer ICU default locale, and `FontFace local()` lookup gating |
| 12 | `09-host-parity/0001-webshare-sysfonts-lineending-speech-audio-geo-input.patch` | `chromium/src` | `navigator.share`/`canShare`, CSS2 system fonts (`Segoe UI` / `-apple-system`), `Blob({endings:'native'})` CRLF/LF parity, silent `speechSynthesis.speak()`, `AudioContext` hardware latency, native C++ Geolocation, Windows 15.625ms input ticks |
| 13 | `09-host-parity/0002-accept-language-webgl-coherence-and-storage-quota.patch` | `chromium/src` | HTTP `Accept-Language` alignment, WebGL1/2 D3D11/Metal parameter coherence (`MAX_VIEWPORT_DIMS`, `ALIASED_POINT_SIZE_RANGE`, `MAX_TEXTURE_LOD_BIAS`, `MAX_VERTEX_UNIFORM_BLOCKS`, `MAX_ELEMENT_INDEX`), non-incognito `storage.estimate()` & `webkitTemporaryStorage` quota |
| 14 | `09-host-parity/0003-invariants-input-permissions-media-canvas-webrtc.patch` | `chromium/src` | **Wave 4–5 Invariants (23 files)**: C++ `PeerConnectionDependencyFactory` `disable_non_proxied_udp`, `RTCStatsReport` IP sanitization, `CanvasAsyncBlobCreator` `toBlob`/`convertToBlob` parity, `permissions.query('notifications')` `DENIED→ASK`, `MediaValues` (`resolution`, `any-pointer`, `any-hover`, `color-gamut`, `prefers-color-scheme`), `window.screenX/Y`, `ScreenOrientation`, `PointerEvent.getCoalescedEvents()`, CDP `InputHandler` Chrome `screenX/Y` chrome offset + 500ms/4px OS `clickCount` 1→2→3 + Windows discrete wheel ticks, reactive `TimeZoneController` + `NavigatorLanguage` + locale-matched `SpeechSynthesis` on live `onRestore`/`setPersona`, `KeyboardLayoutMap` (US/UK/DE/FR/JP), `NetworkInformation`, `BatteryManager`, `WebGL2` normalized `GL_VERSION`/`GLSL` + `getShaderPrecisionFormat`, `WebGPU` 27 full limits, `MediaCapabilities` `smooth`/`powerEfficient`, `ScrollbarThemeAura` + `ScrollbarThemeFluent` (17px Win / 0px Mac), `MemoryInfo.jsHeapSizeLimit` |
| 15 | `10-network-webrtc/0001-webrtc-ip-spoof-and-proxy-stealth.patch` | `chromium/src` | WebRTC ICE/SDP LAN-leak filtering & honest `srflx` exit IP rewriting, plus `Proxy-Connection` header stripping |
| 16 | `10-network-webrtc/0002-network-dns-ipv4-and-socks5-udp.patch` | `chromium/src` | **Wave 7 Network**: Unified IPv4-only DNS (`net::DnsQueryType::A` AAAA suppression + IPv6 literal rejection) in `net/dns/host_resolver_manager.cc` |
| 17 | `11-humanize-sdk/0001-cdp-kuromium-control-and-context-isolation.patch` | `chromium/src` | Custom `Kuromium.*` CDP command interceptor in `DevToolsSession` bound to per-`BrowserContext` shared-memory slot |

---

## 3. Verification & CI Guard Suites

- [`tests/verify_playwright.py`](../tests/verify_playwright.py) — Milestone 1–4 end-to-end Playwright environment coherence, WebGL/WebGPU, Canvas, Fonts, Audio (default stock + opt-in noise), Screen/Window, Locale/Geo, WebRTC, and HTTP headers.
- [`tests/verify_m5_sdk.py`](../tests/verify_m5_sdk.py) — Multi-`BrowserContext` isolation, live `Kuromium.setPersona` / `onRestore`, C++ input kinematics, `.kuromium-seed` persistence, and `KuromiumServer` raw CDP.
- [`tests/verify_invariants.py`](../tests/verify_invariants.py) — All 31 cross-API self-consistency invariants & multi-realm parity checks (`ci/invariants.yml`).
- [`tests/verify_humanize.py`](../tests/verify_humanize.py) — Sync & Async Isolated-World transparent Playwright input ergonomics (`humanize=True`), main-world `Document.prototype.querySelector` guard (`0` leaks), wheel-scroll-into-view, and cross-iframe scrolling/clicking.
- [`tests/verify_browserforge.py`](../tests/verify_browserforge.py) — BrowserForge Bayesian joint-distribution persona sampling + E2E C++ `--kuromium-persona-file` ingestion.
- [`tests/verify_tls_h2_parity.py`](../tests/verify_tls_h2_parity.py) — Live BoringSSL TLS JA4, HTTP/2 framing parity, and navigation header checks against `tls.peet.ws`.
