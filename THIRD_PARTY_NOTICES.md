# Third-Party Notices & Attributions

Kuromium itself is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** with an OpenSSL/BoringSSL Section 7 linking exception (see [LICENSE](LICENSE)).

Kuromium builds on, integrates, or bundles the following third-party open-source projects, each remaining subject to its own license:

| Component | Upstream Project | License | Usage in Kuromium |
|---|---|---|---|
| **Chromium & V8** | [The Chromium Project](https://www.chromium.org/) | BSD-3-Clause & constituent third-party licenses (`chromium/src/LICENSE`) | Upstream browser engine patched at build time via `patches/series` |
| **BrowserForge** | [daijro/browserforge](https://github.com/daijro/browserforge) | Apache-2.0 | Real-world Bayesian device fingerprint distribution (`scripts/gen_browserforge_corpus.py`, `sdk/python/kuromium/fingerprint.py`) |
| **Playwright** | [microsoft/playwright](https://github.com/microsoft/playwright) | Apache-2.0 | Automation protocol driver & `InjectedScript` isolated-world integration |
| **CloakBrowser SDK (design inspiration)** | [CloakHQ/CloakBrowser](https://github.com/CloakHQ/CloakBrowser) | MIT | Design inspiration for transparent Playwright humanization & Linux Widevine CDM hint seeding |
| **Camoufox (research & design inspiration)** | [daijro/camoufox](https://github.com/daijro/camoufox) | MPL-2.0 | Self-consistency research (`ci/tribal-rules.yml` invariants, honest WebRTC/Audio/GPU boundaries) |
| **Liberation Fonts** | Red Hat / Liberation | SIL OFL 1.1 | Metric-compatible Arial / Times New Roman / Courier New replacements bundled at package time |
| **ChromeOS Extra / Core Fonts** (`Carlito`, `Caladea`, `Arimo`, `Tinos`, `Cousine`) | Google / ChromeOS | SIL OFL 1.1 / Apache-2.0 | Metric-compatible Calibri / Cambria / core desktop font replacements |
| **Noto Color Emoji** | Google Noto | SIL OFL 1.1 | Emoji glyph rendering in headless Linux packages |
| **DejaVu Fonts** | DejaVu Project | Bitstream Vera / Public Domain | Fallback Unicode coverage |
| **URW Base 35** | Artifex Software | AGPL-3.0 | Standard PostScript / desktop font metrics |

## Proprietary Media Codecs Notice

Kuromium's build configuration enables `proprietary_codecs = true` and `ffmpeg_branding = "Chrome"` so `canPlayType` and `MediaCapabilities` match standard Google Chrome. Users and distributors who compile or redistribute binaries with proprietary H.264 / AAC codecs enabled are solely responsible for compliance with applicable patent licensing requirements in their jurisdictions.
