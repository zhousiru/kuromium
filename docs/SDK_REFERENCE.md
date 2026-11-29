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
| `os_name` | `str \| None` | `"windows"` | Target OS family (`"windows"`, `"macos"`, `"linux"`); CPU architecture stays locked to host |
| `browserforge` | `bool` | `False` | Sample a real-world Bayesian desktop persona via `BrowserForge`, normalized under the Four Self-Consistency Axioms, and inject at tick 0 via `--kuromium-persona-file` |
| `persona` | `PersonaProfile \| dict \| None` | `None` | Explicit persona object from `generate_browserforge_persona(...)` |
| `timezone` | `str \| None` | `"America/New_York"` | IANA timezone synced across process `TZ`, Blink `TimeZoneController`, `Intl`, and Workers |
| `languages` | `str \| None` | `"en-US,en"` | Comma-separated language list synced across `navigator.languages`, ICU locale, HTTP `Accept-Language`, `speechSynthesis`, and `KeyboardLayoutMap` |
| `webrtc_ip` | `str \| None` | `None` | Public exit IP substituted **only** on real STUN `srflx` candidates (never fabricates `srflx` without STUN) |
| `geo` | `(lat, lon[, acc])` | `None` | Native C++ Geolocation override |
| `geoip` | `bool` | `False` | Auto-resolve exit IP via proxy to populate `timezone`, `languages`, `webrtc_ip`, and `geo` |
| `proxy` | `str \| dict \| None` | `None` | HTTP/HTTPS/SOCKS5 proxy config |
| `remote_dns` | `bool` | `True` | Adds `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1` for SOCKS proxies |
| `ipv4_only` | `bool` | `False` | Enables unified IPv4-only DNS (`net::DnsQueryType::A`), IPv6 literal suppression, and WebRTC IPv6 drop |
| `socks5_udp` | `bool` | `False` | Marks proxy tunnel as SOCKS5-UDP capable for WebRTC policy |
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
| `--kuromium-socks5-udp` | `--kuromium-socks5-udp` | Indicate SOCKS5 UDP relay availability |
| `--kuromium-color-scheme=<mode>` | `--kuromium-color-scheme=dark` | `light` or `dark` |
| `--kuromium-keyboard-layout=<id>` | `--kuromium-keyboard-layout=DE` | `US`, `UK`, `DE`, `FR`, `JP` |

---

## 3. Custom CDP Protocol Domain (`Kuromium.*`)

Every command operates strictly on the caller's `BrowserContext` shared-memory slot (`DevToolsSession` isolation) so multiple contexts in one Chromium process never bleed into each other.

| Method | Parameters | Returns |
|---|---|---|
| `Kuromium.getPersona` | `{}` | Current persona snapshot (`seed`, `os`, `timezone`, `languages`, `hardwareConcurrency`, `deviceMemory`, `webglVendor`, `webglRenderer`, `screenWidth`, `screenHeight`, `ipv4Only`, etc.) |
| `Kuromium.setPersona` | Any subset of `seed`, `os`, `timezone`, `languages`, `hardwareConcurrency`, `deviceMemory`, `webrtcIp`, `audioNoise`, `rectsNoise`, `colorScheme`, `keyboardLayout` | Updated persona snapshot; live renderers immediately synchronize `TimeZoneController`, `navigator.languages`, and `speechSynthesis.getVoices()` on next read |
| `Kuromium.onRestore` | `{ seed?: number }` | Atomically re-seeds the context (Canvas/WebGL noise & device tuple) for warm VM snapshot pools without restarting Chrome |
| `Kuromium.humanTrajectory` | `{ fromX, fromY, toX, toY, seed? }` | `{ points: [{ x, y, dtMs }, ...] }` generated by C++ Fitts's-law / Bézier kinematics |
| `Kuromium.humanTypePlan` | `{ text, seed? }` | `{ steps: [{ delayMs, holdMs }, ...] }` generated by C++ typing cadence planner |
| `Kuromium.humanScrollPlan` | `{ deltaY, seed? }` | `{ steps: [{ deltaY, dtMs }, ...] }` generated by C++ inertial scroll planner |

Python wrapper:

```python
from kuromium import KuromiumCDP, AsyncKuromiumCDP

cdp = KuromiumCDP(page)
print(cdp.get_persona())
cdp.set_persona(timezone="Asia/Tokyo", languages="ja-JP,ja")
cdp.on_restore(seed=987654321)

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
- `getPersona(cdp)` / `setPersona(cdp, overrides)` / `onRestore(cdp, params)`
- `IsolatedWorld` / `HumanEngine` / `HUMAN_PRESETS` / `resolveHumanConfig`
- `patchBrowser(browser, opts)` / `patchContext(context, opts)` / `patchPage(page, opts)`
- `inspectInIsolatedWorld(cdp, selector, page?, frame?)` / `humanMove` / `humanClick` / `humanScroll` / `humanFill` / `humanType`
- `humanScrollPlan(cdp, deltaY, seed?)` / `humanTypePlan(cdp, text, seed?)`
- `stealthScreenshot(page, opts)` / `verifyEd25519Manifest(manifestPath, sigPath, publicKeyPem)`
