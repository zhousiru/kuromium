# Kuromium

**Privacy-isolated Chromium runtime for personal AI agents.**

[English](README.md) · [中文](README.zh-CN.md)

Source-only meta-repository on upstream Chromium `159.0.8154.34` (`src_overlay/` + 18 ordered patches). Provided as-is.

---

## Scope

- **Engine-level C++, zero main-world JS shims**: all changes live in Blink, V8 Inspector, Skia/ANGLE, and the network stack.
- **Per-context isolation**: shared-memory state synced across Renderer, Workers, OOPIF, GPU, and Network processes, one persona per context, fixed after its first navigation.
- **Cross-surface coherence**: aligned Canvas, permissions, media queries, input events, scrollbars, WebGL/WebGPU, locale/timezone/voices, BrowserForge desktop distributions, stock Audio/layout by default, strict WebRTC non-proxied UDP policy, and IPv4-only DNS.
- **SDKs**: Sync/Async Python and TypeScript Playwright wrappers with Isolated-World input ergonomics and Linux hardware GPU pass-through.
- **Release profile**: static ThinLTO build with Chromium PGO and V8 Builtins PGO.

---

## Baseline

Read-only diagnostic checks on Linux x86_64 headless (`--headless=new`, CPU SwiftShader, `out/release`):

| Check | Result |
|---|---:|
| `tests/run_all.py --include-live-tls --include-widevine` | **7 / 7 pass** (`39.0s`, 0 main-world leaks) |
| Sannysoft | **57 / 57 pass** |
| Rebrowser Detector | **0 leaks** (all automatic checks green) |
| CreepJS | **0% headless · 0% stealth** (`25% like headless` from CPU SwiftShader) |
| `tls.peet.ws` / BrowserLeaks WebRTC | **Chrome 159 native JA4 & H2 · 0 leaks** |

---

## Build

Heavy Chromium sources and caches stay outside this repo (`KUROMIUM_WORKSPACE`, default `~/build/kuromium`).

```bash
python3 scripts/kuromium.py docker-build
python3 scripts/kuromium.py sync
python3 scripts/kuromium.py patch
python3 scripts/kuromium.py build --profile release --jobs 28
python3 scripts/kuromium.py verify --profile release --include-live-tls
```

---

## Minimal Usage

```bash
pip install -e sdk/python
```

```python
from playwright.sync_api import sync_playwright
import kuromium

with sync_playwright() as p:
    browser = kuromium.launch(
        p,
        executable_path="/path/to/kuromium",
        humanize=True,
        ipv4_only=True,
    )
    page = browser.new_page()
    page.goto("https://example.com")
    browser.close()
```

---

## License

[GNU AGPLv3](LICENSE) (with OpenSSL/BoringSSL Section 7 linking exception). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Docs

- [CHANGELOG.md](CHANGELOG.md)
- [docs/SDK_REFERENCE.md](docs/SDK_REFERENCE.md)
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- [docs/HARDWARE_GPU.md](docs/HARDWARE_GPU.md)
- [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md)
- [docs/UPGRADE_LOG.md](docs/UPGRADE_LOG.md)
- [docs/PATCH_CATALOG.md](docs/PATCH_CATALOG.md)
