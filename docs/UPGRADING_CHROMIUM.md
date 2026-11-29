# Upgrading Upstream Chromium

Kuromium's meta-repository architecture isolates all custom C++ logic in `src_overlay/components/kuromium/` and limits upstream edits to 17 minimal hook patches in `patches/series`. Monthly Chromium Stable upgrades follow this standard procedure.

---

## 1. Bump the Pinned Version

Edit [`CHROMIUM_VERSION`](../CHROMIUM_VERSION) with the target Chromium Stable tag (e.g. `159.0.xxxx.yy`), and verify the major version string in:
- `src_overlay/components/kuromium/persona.cc` (default Chrome major/full version fallback)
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

## 5. Refresh the Embedded BrowserForge Corpus (Optional)

```bash
uv run --with browserforge python3 scripts/gen_browserforge_corpus.py \
  --out src_overlay/components/kuromium/device_corpus.inc
```

## 6. Build, Verify & Release Gate

```bash
# Fast incremental dev verification
python3 scripts/kuromium.py build --profile dev --jobs 24
python3 scripts/kuromium.py verify --profile dev --include-live-tls

# Full Official Static ThinLTO + PGO release build, verification, and packaging
python3 scripts/kuromium.py build --profile release --jobs 28
python3 scripts/kuromium.py verify --profile release --include-live-tls
python3 scripts/kuromium.py pack --profile release
```

Verify every gate passes:
- `tests/run_all.py` — 6/6 suites PASS (including all 31 invariants in `ci/invariants.yml`)
- De-branding pak check (`resources.pak`, `chrome_100_percent.pak`, `locales/en-US.pak` have `0` Kuromium strings)
- Standalone read-only extraction test of `kuromium-<ver>-release-linux-x64.tar.zst`
- Ed25519 signature verification of `SHA256SUMS`
