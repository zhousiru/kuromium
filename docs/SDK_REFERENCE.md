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
