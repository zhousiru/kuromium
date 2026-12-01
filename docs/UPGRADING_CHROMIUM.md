# Upgrading Upstream Chromium

Kuromium's meta-repository architecture isolates all custom C++ logic in `src_overlay/components/kuromium/` and limits upstream edits to 17 minimal hook patches in `patches/series`. Monthly Chromium Stable upgrades follow this standard procedure.

---

## 1. Bump the Pinned Version

Edit [`CHROMIUM_VERSION`](../CHROMIUM_VERSION) with the target Chromium Stable tag (e.g. `159.0.xxxx.yy`), and update the version string in:
- `src_overlay/components/kuromium/persona.cc` (`kDefaultMajorVersion` / `kDefaultFullVersion`)
- `patches/03-navigator-ua/0001-unified-ua-and-client-hints.patch` (`major_seed`)
- `docker/Dockerfile.runtime`, `docs/PATCH_CATALOG.md`, `README.md`, `README.zh-CN.md`
- `tests/verify_playwright.py` and `tests/verify_tls_h2_parity.py` (if version-specific assertions exist)

## 2. Sync Upstream Source & Toolchains

```bash
python3 scripts/kuromium.py sync
```

This fetches the exact Chromium tag + matching `v8` revision and updates `gclient` hooks.

## 3. Refresh Official PGO Profiles (for Official Release Builds)

Download the matching Chromium Linux PGO profile and V8 builtins PGO profile inside the workspace:

```bash
SRC="$HOME/build/kuromium/chromium/src"
mkdir -p "$SRC/chrome/build/pgo_profiles"
rm -f "$SRC/chrome/build/pgo_profiles/"*.profdata
PGO_NAME="$(cat "$SRC/chrome/build/linux.pgo.txt")"
curl -fSL "https://storage.googleapis.com/chromium-optimization-profiles/pgo_profiles/$PGO_NAME" \
  -o "$SRC/chrome/build/pgo_profiles/$PGO_NAME"

docker run --rm --network=host \
  -v "$HOME/build/kuromium/chromium:/work/chromium" \
  -v "$HOME/build/kuromium/home:/home/builder" \
  -e HOME=/home/builder \
  kuromium-builder:ubuntu24 \
  bash -lc "cd /work/chromium/src && python3 v8/tools/builtins-pgo/download_profiles.py download --depot-tools /opt/depot_tools --force"
```

## 4. Rebase & Re-export `patches/series`

Run the automated patch applier:

```bash
python3 scripts/kuromium.py patch
```

If an upstream Chromium file shifted context lines:
1. Resolve the conflict inside `$KUROMIUM_WORKSPACE/chromium/src` (or `v8/` for `v8:` patches) and run `git am --continue`.
2. Re-export the updated patch **excluding the `v8` gitlink**:
   ```bash
   git -C "$SRC" format-patch -1 <commit> --stdout -- . ':!v8' > patches/<domain>/<patch>.patch
   ```
3. Re-run `python3 scripts/kuromium.py patch` from clean upstream tag to guarantee 100% zero-conflict `git am` across all 17 patches.

## 5. Upstream Feature & Surface Audit

Clean `git am` only proves existing hooks compile; each milestone bump must also check whether upstream introduced new web-exposed or transport-level surfaces that affect Kuromium's isolation and coherence goals.

Compare `<old_tag>..<new_tag>` in `$KUROMIUM_WORKSPACE/chromium/src`:

1. **Blink runtime flags & WebIDL**: diff `third_party/blink/renderer/platform/runtime_enabled_features.json5` (features newly added or promoted to `stable`) and `third_party/blink/renderer/**/*.idl`.
2. **Non-IDL web surfaces**: diff CSS media queries (`third_party/blink/renderer/core/css/media_feature_names.json5`), CSS system colors (`css_value_keywords.json5`, `layout_theme*.cc`, `ui/color/`), and Client Hints / UA-CH (`services/network/public/mojom/web_client_hints_types.mojom`, `components/embedder_support/user_agent_utils.cc`).
3. **Patched files, permissions, network & CLI scrubber**: inspect upstream diffs on every file touched by `patches/`, plus `net/base/features.cc`, `net/socket/ssl_client_socket_impl.cc`, `net/spdy/`, `net/quic/`, `components/permissions/`, `headless/lib/browser/`, and verify switches/features scrubbed in `src_overlay/components/kuromium/shared_state.cc` still exist and match upstream names.
4. **Subrepos (`DEPS`)**: check revision bumps and key changes in `v8` (`src/inspector/`, `src/flags/`), `third_party/angle`, `third_party/dawn`, `third_party/boringssl/src`, `third_party/webrtc`, and `third_party/icu`.

Record the audit outcome (`No Patch Needed` / `Adjusted` / `Watchlist`) in [`docs/UPGRADE_LOG.md`](UPGRADE_LOG.md) and summarize user-visible changes in [`CHANGELOG.md`](../CHANGELOG.md).

## 6. Refresh the Generated Catalogs

The device catalog is the only source of sampled hardware (C++ `SamplePersona()`), and the
font table is the only source of compat-mode font aliases (fontconfig + `FontFace local()`).
Regenerate both when BrowserForge or Dawn's GPU table changes, and commit the outputs:

```bash
# BrowserForge joint distribution + Dawn gpu_info.json architectures
uv run --with browserforge python3 scripts/gen_catalog.py \
  --gpu-info "$HOME/build/kuromium/chromium/src/third_party/dawn/src/dawn/gpu_info.json"
# fonts.conf.template, fonts-real.conf.template, font_compat_table.inc
python3 scripts/gen_fonts.py
```

Also refresh the Finch rollouts in `windows_catalog.cc` (`WindowsStableDisabledFeatures()`) when
the milestone changes: take `VariationsSeedV2` (or `VariationsSafeSeedV2`) from a real Windows
stable profile that exited cleanly and run

```bash
python3 scripts/finch_seed_rollouts.py VariationsSeedV2 --chromium-src "$HOME/build/kuromium/chromium/src"
```

Pin only studies served to 100% of Windows stable that turn a web-observable (Blink) feature
away from its upstream default; never pin partial experiments or internals. Likewise check the
per-platform WebAuthn entries (`AuthenticatorCommonImpl::GetClientCapabilities`) and the
Windows voice timeline against the new milestone.

The Windows Hello authenticator (`components/kuromium/hello_authenticator.*`) implements
`device::FidoAuthenticator` directly: on each upgrade diff `device/fido/fido_authenticator.h`,
`fido_request_handler_base.cc` (platform discoveries, `GetPlatformCredentialInfoForRequest`), the
make-credential / get-assertion status mappings in `authenticator_common_impl.cc`, and the
attestation-erasure rule for platform authenticators (AAGUID kept with `attestation: "none"`), then
run `tests/verify_passkeys.py`.

GN out dirs are per milestone (`out/<profile>-m<major>`), so `main` (stable) and `beta`
keep separate incremental builds in one workspace.

## 7. Build, Verify & Release Gate

For **routine clean bumps** (all patches apply cleanly and Section 5 audit requires no new C++ hooks), go **straight to `--profile release`** — `out/dev` (`is_component_build = true`) and `out/release` (`is_official_build = true` + ThinLTO + PGO) do not share object files, so a full `dev` build adds ~1 hour without speeding up `release`:

```bash
# Routine clean bump: go directly to Official Static ThinLTO + PGO release build
python3 scripts/kuromium.py build --profile release --jobs 28
python3 scripts/kuromium.py verify --profile release --include-live-tls
python3 scripts/kuromium.py pack --profile release
```

Only use `--profile dev` first when an upstream C++ API breaks or you need multi-round C++ patch iteration (component builds give second-level incremental links vs. multi-minute ThinLTO links):

```bash
# Optional: only when iterating on C++ patch/API fixes before the final release build
python3 scripts/kuromium.py build --profile dev --jobs 24
python3 scripts/kuromium.py verify --profile dev --include-live-tls
```

Verify every gate passes and record the baseline in [`docs/UPGRADE_LOG.md`](UPGRADE_LOG.md):
- `tests/run_all.py --include-live-tls` — 6/6 suites PASS (including all 31 invariants in `ci/invariants.yml` and live TLS JA4/H2 parity)
- De-branding pak check (`resources.pak`, `chrome_100_percent.pak`, `locales/en-US.pak` have `0` Kuromium strings)
- Standalone read-only extraction test of `kuromium-<ver>-release-linux-x64.tar.zst`
- Ed25519 signature verification of `SHA256SUMS`
- For major milestone bumps, spot-check read-only public diagnostic pages (Sannysoft, Rebrowser Detector, CreepJS, BrowserLeaks WebRTC/Fonts, `tls.peet.ws`) to catch subrepo regressions (ANGLE/Dawn/Skia/BoringSSL)
