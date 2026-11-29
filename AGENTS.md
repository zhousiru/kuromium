# AGENTS.md

**Kuromium** is a privacy-isolated Chromium runtime for personal AI agents, maintained as a source-only meta-repository on upstream Chromium (`CHROMIUM_VERSION`).

## Scope & Boundaries

**In-scope maintenance:**
- Tracking upstream Chromium versions (`CHROMIUM_VERSION`), rebasing `patches/series`, and keeping `src_overlay/components/kuromium/` compiling cleanly.
- Maintaining process/context privacy isolation (`memfd` shared state, per-`BrowserContext` slots), cross-API browser coherence (`ci/invariants.yml`), and transport/DNS privacy policies.
- Maintaining the Python (`sdk/python/`) and TypeScript (`sdk/js/`) Playwright/CDP SDKs, build tooling (`scripts/`), local verification suites (`tests/`), and read-only coherence diagnostics on self-hosted/owned test sites or public diagnostic pages.

**Out of scope (do not add or implement):**
- CAPTCHA solvers, challenge bypasses, or adversarial scripts targeting production commercial websites.

## Architecture Rules

1. **Thin upstream hooks, out-of-tree logic**: Put non-trivial C++ code in `src_overlay/components/kuromium/`. Keep `patches/` minimal (1–15 line hooks) so monthly Chromium upgrades rebase cleanly.
2. **Enforce `ci/invariants.yml`**: Every change must preserve cross-API coherence (`toDataURL == toBlob`, `Notification.permission == permissions.query`, `devicePixelRatio == matchMedia`, multi-realm symmetry) and avoid synthetic noise where real-browser determinism applies (stock `OfflineAudioContext` and `DOMRect` stay default-off; WebRTC never fabricates `srflx` without STUN; CPU arch stays locked to host).
3. **Zero main-world JS injection**: Page-visible behavior belongs in C++. SDK DOM inspection (`sdk/python/kuromium/human/`) runs strictly in CDP `Page.createIsolatedWorld`.
4. **Clean patches**: Every `.patch` file under `patches/` must be listed in `patches/series` (no orphans) and exported without dirty `v8` submodule hunks (`git format-patch -1 <sha> --stdout -- . ':!v8'`). Subrepo patches use the `v8:` prefix.

## Standard Workflows

### Upgrading Upstream Chromium
Follow [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md):
1. Update `CHROMIUM_VERSION` and run `python3 scripts/kuromium.py sync`.
2. Run `python3 scripts/kuromium.py patch`; resolve any context shifts, re-export affected patches cleanly, and re-verify a clean `patch` from the upstream tag.
3. Build and verify against local `localhost` suites:
   ```bash
   python3 scripts/kuromium.py build --profile dev --jobs 24
   python3 scripts/kuromium.py verify --profile dev
   ```

### Adding or Modifying Features
1. Implement core logic in `src_overlay/components/kuromium/` (or `sdk/`).
2. Add or update the corresponding rule in `ci/invariants.yml` and local `http://localhost` assertion in `tests/verify_invariants.py` (or the relevant `tests/verify_*.py`).
3. Verify offline with `python3 tests/run_all.py --binary <path>` (all 5 core suites run locally against loopback HTTP servers with no external dependencies).

## Key References

- [patches/series](patches/series) & [docs/PATCH_CATALOG.md](docs/PATCH_CATALOG.md)
- [ci/invariants.yml](ci/invariants.yml)
- [docs/SDK_REFERENCE.md](docs/SDK_REFERENCE.md)
- [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md)
- [docs/HARDWARE_GPU.md](docs/HARDWARE_GPU.md)
