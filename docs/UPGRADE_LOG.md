# Upstream Chromium Upgrade Log

Maintainer audit log for each upstream Chromium bump, following [docs/UPGRADING_CHROMIUM.md](UPGRADING_CHROMIUM.md). Entries are reverse-chronological and record rebase notes, surface audit outcomes (`No Patch Needed`, `Adjusted`, `Watchlist`), follow-ups, and verification gates.

## 2026-11-30 — `beta` branch: main (0.3.0, unified device model) on Chromium 159.0.8154.34

- `beta` = `main` + this commit. Patches untouched by 0.3.0 keep their 159 rebase; the 0.3.0 hook
  changes (sticky first-navigation flag, pending permission prompts, voice timeline, MediaCapabilities
  power efficiency, WebAuthn per-platform entries, design-doc ID cleanup) applied cleanly onto the
  159 worktree and were re-exported. `09-host-parity/0002` uses the 159 Accept-Language hunk
  (upstream `ReduceAcceptLanguage` removal) without the storage-quota rewrite.
- All 18 patches apply on `159.0.8154.34`. **Not compiled** on beta by design (patches only until 159
  holds Windows stable; the release gate currently reports M159 at 0.5% early stable). Before
  promoting: refresh the Finch rollouts from a 159 stable seed (`scripts/finch_seed_rollouts.py`),
  re-check the WebAuthn per-platform entries and the voice timeline, build and run the full gate.

## 2026-11-29 — main back to Chromium 158.0.8127.88 (stable); 159 kept on `beta`

- **Why**: Google versionhistory API on 2026-11-29 lists Windows *stable* as
  `158.0.8127.x` and `159.0.8154.33` as *beta*. A Kuromium on 159 therefore presents itself as a
  beta-channel Chrome. Rewriting only the UA to 158 is not an option (159 web features would
  contradict the UA), so `main` follows stable and the 159 work lives on the `beta` branch.
- **How**: `CHROMIUM_VERSION`, `patches/`, and `persona.cc` restored from `dff5f31` (0.1.0, 158.0.8127.88);
  the 159 bump commit only touched version strings and rebase context in six patches. Tooling and
  SDK improvements made after the bump are kept. GN out dirs are now per milestone
  (`out/<profile>-m158`, `out/<profile>-m159`) so both branches keep incremental builds.
- **Branch flow**: fixes land on `main`; `beta` = `main` + the 159 bump, rebased after each `main` change.
  When 159 reaches stable, `main` fast-forwards to `beta`.

### Verification gate (0.3.0, unified device model on 158)
- Status: **PASS** (2026-11-30, Linux x86_64 `--headless=new`, CPU SwiftShader).
- **`release` build** (`out/release-m158`, official + ThinLTO + Chromium M158 PGO `chrome-linux-8127-…profdata`
  + V8 `15.8.62.31` builtins PGO): `kuromium.py remote verify --profile release --include-live-tls
  --include-widevine` **7 / 7 PASS** (playwright, m5_sdk, invariants, humanize, windows_coherence,
  tls_h2, widevine with a user-provided CDM 4.10.3112.0 in incognito and persistent contexts).
- **Baseline probes vs real Chrome 158 on Windows 11 en-US** (headful): system colors 0 diffs;
  `<select>` / range / button computed styles identical; fonts real mode Latin 40 / 41 (Franklin
  Gothic Medium file version), CJK 41 / 41, compat mode Latin 5 / 41 (accepted boundary); TLS
  extension set and H2 SETTINGS identical; audio and keyboard identical; voice timeline `[]` → 19
  Google voices → +OS voices 4 ms later (real: 4–9 ms); Finch state = the Windows-stable 100%
  rollouts of the live seed (FencedFrames, Topics, Attribution off; libxml `parsererror` text).
- **Public pages** (read-only): Sannysoft 57 / 57; Rebrowser Detector all green (viewport
  1366×633 = persona work area minus browser chrome); CreepJS 0% headless · 0% stealth (25% like
  headless from SwiftShader); tls.peet `ja4 = t13d1517h2_8daaf6152771_cb7bf5808d99`, `akamai_hash =
  52d84b11737d980aef856699f885ca86`; BrowserLeaks WebRTC no leak. BrowserScan 85%: −10% IP vs local
  time zone (bench ran without `geoip`), −5% "WebGL exception" (SwiftShader rendering, accepted).
- **Release gate / pack**: stable-channel check OK (M158 = 99.5% of the newest Windows stable fraction
  group; 159.0.8154.33 is a 0.5% early-stable rollout); font guard OK (76 faces); compat emoji font
  without flags; `kuromium-158.0.8127.88-release-linux-x64.tar.zst` 179 MiB.
- **Runtime image**: with `docker/seccomp-kuromium.json` Chrome runs sandboxed (renderer, GPU and
  utility processes in their own user/PID namespaces, no `--no-sandbox`); without it the entrypoint
  falls back to `--no-sandbox` with a warning. DevTools is published on `0.0.0.0:9222` by a socat
  forwarder (Chrome binds loopback only).
- **`beta`**: 159 patches re-exported against `159.0.8154.34` (all hooks applied cleanly in the 159
  worktree); not compiled.

---

## `159.0.8154.34` (from `158.0.8127.88`)

### 1. Baseline & Rebase Summary
- **Upstream diff**: `158.0.8127.88` → `159.0.8154.34` (`v8` `b601a234` → `4593f4dc`, `angle` `1f6526a5` → `0f0b90f0`, `dawn` `6e245424` → `69bfa246`, `boringssl` `ea9f3a34` → `7968531b`, `webrtc` `fb1c41a9` → `a9a462f4`, `icu` `c670d124` → `d3c612f4` / `tzdb 2026f`).
- **Rebased patches (6)**: `01-core/0001`, `03-navigator-ua/0001` (`major_seed = 159`), `03-navigator-ua/0002`, `08-screen-window/0002`, `09-host-parity/0002`, `09-host-parity/0003` (context shifts + upstream removal of `ReduceAcceptLanguage`).
- **New patches required**: None. All 17 patches apply cleanly via `git am`.

### 2. Upstream Surface Audit

| Area / Feature | Status | Assessment |
|---|---|---|
| **Blink runtime flags**: `IsolatedWorldCrossContextAccessCheck` (`stable`) | `No Patch Needed` | Enforces same-origin checks across isolated-world contexts (`binding_security.cc`). `sdk/python/kuromium/human/world.py` creates per-frame isolated worlds and reads only parent `<iframe>` rects/attributes, never `contentDocument`/`contentWindow`. |
| **Blink runtime flags**: `FontFallbackMultiplePriorityFonts`, `FontFallbackPreferContentLocale` (`stable`) | `Watchlist` | Priority fallback now iterates per hint char via `font_cache_linux.cc::PlatformFallbackFontForCharacter` (bypasses `FontCache::GetFontData`). Cold-start ICU locale matches `LayoutLocale::GetDefault()`, but live `setPersona`/`onRestore` only updates `icu::Locale::setDefault`. |
| **Blink runtime flags**: WebTransport (7 features → `stable`) & `kQuicEnablePortMigration` | `No Patch Needed` | `DedicatedWebTransportHttp3Client::DoCheckProxyComplete` fails closed under proxies (`ERR_TUNNEL_CONNECTION_FAILED`); DNS uses `HostResolverManager` (`10-network-webrtc/0002` IPv4-only; `kUseDnsHttpsSvcbAddressHints` remains off). |
| **Blink runtime flags**: `Prerender2CrossOriginIframes` (`stable`) | `No Patch Needed` | Prerendered child renderers still go through `RenderProcessWillLaunch` and `GetAdditionalMappedFilesForChildProcess` (`01-core/0001`), inheriting per-`BrowserContext` `memfd` state. |
| **Blink runtime flags**: `RetargetEventsInPointerEventLists` (`stable`) | `No Patch Needed` | `09-host-parity/0003` populates `pointer_coalesced_events` prior to dispatch/retargeting. |
| **Non-IDL surfaces**: CSS `AccentColor`/`AccentColorText`, media queries, Client Hints, UA-CH | `No Patch Needed` | `media_feature_names.json5`, `web_client_hints_types.mojom`, and `user_agent_utils.cc` have no functional changes; `AccentColor` defaults to `#0075FF` uniformly across Win/Mac/Linux on non-PWA pages (`can_expose_system_accent_color == false`). |
| **Network / TLS / H2**: `ssl_client_socket_impl.cc`, `net/spdy/`, `boringssl` | `No Patch Needed` | No `ssl_client_socket_impl.cc` or H2 SETTINGS changes; BoringSSL limits ML-DSA advertisement to TLS 1.3 (verify JA4 in live TLS suite). |
| **Network / DBSC**: `kDeviceBoundSessionsForRestrictedSites` (Win/Mac default-on), `deviceboundsessions/*.idl` | `Watchlist` | `DeviceBoundSessionJsApi` remains `experimental` (zero JS surface diff). HTTP-level DBSC remains Win/Mac-only by default. |
| **Permissions & CLI Scrubber**: `components/permissions/`, `content/browser/permissions/`, `shared_state.cc` | `No Patch Needed` | No headless permission default regressions; all active scrubbed switches/features still exist in 159 (`ImprovedCookieControls` is now retired upstream, harmless to keep for older Playwright versions). |
| **Canvas 2D / WebGL / WebGPU / Audio / WebRTC** | `No Patch Needed` (`Watchlist` on WebGPU limits) | `BaseRenderingContext2D` SharedImage refactor and `ExtendedTextMetrics` (`experimental`) do not affect `getImageData` or `CanvasAsyncBlobCreator`; WebGL/Audio/WebRTC surfaces unchanged. See WebGPU limit note below. |
| **Subrepos**: `v8`, `angle`, `dawn`, `icu`, `webrtc` | `No Patch Needed` | V8 `value-mirror.cc` tightened `isBuiltinGetter` (`02-cdp-stealth/0002` is stricter); V8 flags have no new web-exposed fingerprinting flips; ANGLE/WebRTC clean; ICU updated to `tzdb 2026f`. |
| **Privacy Sandbox removals**: Fledge/Protected Audience, TopicsAPI, AttributionReporting, `ReduceAcceptLanguage` | `No Patch Needed` | Follow upstream removals to stay inside the real Chrome 159 population. |

### 3. Follow-ups & Watchlist
- **Font fallback hardening (optional)**: Consider gating `font_cache_linux.cc::PlatformFallbackFontForCharacter` against host-only Linux font families in `06-fonts/0001` (preserving base glyph fallback) and refreshing Blink `LayoutLocale::GetDefault()` on live `setPersona`/`onRestore`.
- **WebGPU limits parity**: `gpu_supported_limits.idl` now exposes 36 limits (including `maxImmediateSize` and per-stage storage limits) while `09-host-parity/0003` overrides 27 core limits; review remaining limits if SwiftShader diverges from D3D11/Metal in future Dawn rolls.
- **DBSC (`DeviceBoundSessionJsApi`) & `ExtendedTextMetrics`**: Re-evaluate if promoted from `experimental` to `stable` in future milestones.

### 4. Verification Gate
- Status: **PASS** (2026-11-29, Linux x86_64 headless `--headless=new`, CPU SwiftShader).
- **`dev` build & suite** (`out/dev`, `is_component_build = true`, `1h0m18s`): `tests/run_all.py --include-live-tls` **6 / 6 PASS** (`34.46s`, 31 invariants, `TOTAL FAILURES: 0`).
- **`release` build & suite** (`out/release`, `is_official_build = true` + ThinLTO + Chromium M159 PGO `chrome-linux-8154-…profdata` + V8 `15.9.128.11` Builtins PGO, `59m18s`): `tests/run_all.py --include-live-tls` **6 / 6 PASS** (`27.97s`, 31 invariants, `TOTAL FAILURES: 0`, 0 main-world leaks).
- **TLS / H2 parity (`tls.peet.ws`)**: `http_version = h2`, `ja4 = t13d1517h2_8daaf6152771_cb7bf5808d99`, `akamai_hash = 52d84b11737d980aef856699f885ca86`, `Sec-CH-UA: "Google Chrome";v="159", "Not/A)Brand";v="8", "Chromium";v="159"`.
- **De-branding pak check**: `resources.pak` = `0`, `chrome_100_percent.pak` = `0`, `locales/en-US.pak` = `0` matches for `kuromium`.
- **Release archive & read-only extraction**: `kuromium-159.0.8154.34-release-linux-x64.tar.zst` (`179 MiB`, SHA-256 `3d75b5f6bc5c68578569b7214df528ee7e6e04fdff27386930e348e236f10078`); extracted under `chmod -R a-w`, reported `Chromium 159.0.8154.34`, and passed `tests/verify_invariants.py` (`TOTAL FAILURES: 0`).
- **Ed25519 signing check**: `scripts/sign_release.py` keygen / sign / verify round-trip against `SHA256SUMS` passed (`OK: valid Ed25519 signature`).
- **Read-only public diagnostic spot-check (`tests/bench_live_detectors.py`)**:
  - Sannysoft: **57 / 57 pass** (`0` failed, `0` warned)
  - Rebrowser Detector: **0 leaks** (all 16 automatic checks green; `useragent` matched latest stable `159.0.8154.34`)
  - CreepJS: **0% headless · 0% stealth · 0% lies** (`25% like headless` from CPU SwiftShader)
  - BrowserLeaks WebRTC: **No Leak** (`Local IP: -`, `Public IP: -`)
