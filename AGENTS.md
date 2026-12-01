# AGENTS.md

**Kuromium** is a privacy-isolated Chromium runtime for personal AI agents, maintained as a source-only meta-repository on upstream Chromium (`CHROMIUM_VERSION`).

## Scope & Boundaries

**In-scope maintenance:**
- Tracking upstream Chromium versions (`CHROMIUM_VERSION`), rebasing `patches/series`, and keeping `src_overlay/components/kuromium/` compiling cleanly.
- Maintaining process/context privacy isolation (`memfd` shared state, per-`BrowserContext` slots), cross-API browser coherence (`ci/invariants.yml`), and transport/DNS privacy policies.
- Maintaining the Python (`sdk/python/`) and TypeScript (`sdk/js/`) Playwright/CDP SDKs, build tooling (`scripts/`), local verification suites (`tests/`), and read-only coherence diagnostics on self-hosted/owned test sites or public diagnostic pages.

**Out of scope (do not add or implement):**
- CAPTCHA solving: answering challenge content (image/puzzle/text/audio selection), solver services, token harvesting or reuse, and challenge grinding (retry loops, many identities cycling through one site's challenges). Ordinary interaction every visitor performs is not solving: one human-like click on a checkbox challenge (e.g. Cloudflare Turnstile) in the operator's own session, at personal volume, is in scope on any site. The vendor still decides from the browser it sees; nothing is answered or replayed.
- Agent/operator-layer policy or choreography. Kuromium is a low-level browser runtime: it makes the browser produce real-Chrome tab and window states natively (visibility, focus, throttling, freezing; `Kuromium.setWindowState` / `setFreezingVote`), but which tab is in front, when a window is covered or a tab collapsed, and how automation drives the browser belong to the caller.

## Architecture Rules

1. **Thin upstream hooks, out-of-tree logic**: Put non-trivial C++ code in `src_overlay/components/kuromium/`. Keep `patches/` minimal (1–15 line hooks) so monthly Chromium upgrades rebase cleanly.
2. **Enforce `ci/invariants.yml`**: Preserve cross-API coherence across realms and avoid synthetic noise where real-browser determinism applies.
3. **No over-defending**: Avoid replaying non-web-observable internal flags, layering fragile multi-surface hooks, or breaking automation reliability and upstream upgradeability for marginal parity. Prefer keeping patches minimal and accepting documented boundaries over brittle spoofing.
4. **Zero main-world JS injection**: Page-visible behavior belongs in C++. SDK DOM inspection (`sdk/python/kuromium/human/`, `sdk/js/src/human/`) runs strictly in CDP `Page.createIsolatedWorld`.
5. **Clean patches & public-repo hygiene**: Every `.patch` file under `patches/` must be listed in `patches/series` (no orphans) and exported without dirty `v8` submodule hunks (`git format-patch -1 <sha> --stdout -- . ':!v8'`). Subrepo patches use the `v8:` prefix. Keep changes closed-loop across C++, both SDKs, `ci/invariants.yml`, CI, and docs, without leaking internal RFCs, external paths, or private hostnames.
6. **Real-device captures verify rules, not values**: One machine (its GPU, fonts, Finch groups, timings) is a sample of one. Use it to confirm how Chrome on Windows derives a surface; take persona values from population or upstream sources (catalog distributions, Microsoft/Chromium docs and defaults, 100% Finch rollouts). If one device is the only evidence, stay near the upstream default and note the provenance.

## Standard Workflows

### Upgrading Upstream Chromium
Follow [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md):
1. Update `CHROMIUM_VERSION` and run `python3 scripts/kuromium.py sync`.
2. Run `python3 scripts/kuromium.py patch`; resolve any context shifts, re-export affected patches cleanly, and re-verify a clean `patch` from the upstream tag.
3. Audit upstream changes between the old and new tags (Blink runtime flags/IDL, non-IDL CSS/Client Hints, patched files, network/TLS/permissions/CLI scrubber, and `DEPS` subrepos) and record results in `docs/UPGRADE_LOG.md` and `CHANGELOG.md`.
4. Build and verify:
   - Routine clean bumps (no new C++ hooks/API iteration needed) can skip `dev` and go straight to `release`:
     ```bash
     python3 scripts/kuromium.py build --profile release --jobs 28
     python3 scripts/kuromium.py verify --profile release --include-live-tls
     python3 scripts/kuromium.py pack --profile release
     ```
   - Use `--profile dev --jobs 24` first only when iterating on C++ patch or upstream API fixes.

### Adding or Modifying Features
1. Implement core logic in `src_overlay/components/kuromium/` (or `sdk/`).
2. Add or update the corresponding rule in `ci/invariants.yml` and local `http://localhost` assertion in `tests/verify_invariants.py` (or the relevant `tests/verify_*.py`).
3. Verify offline with `python3 tests/run_all.py --binary <path>` (all 5 core suites run locally against loopback HTTP servers with no external dependencies).

## Key References

- [patches/series](patches/series) & [docs/PATCH_CATALOG.md](docs/PATCH_CATALOG.md)
- [ci/invariants.yml](ci/invariants.yml)
- [docs/SDK_REFERENCE.md](docs/SDK_REFERENCE.md)
- [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md)
- [docs/UPGRADE_LOG.md](docs/UPGRADE_LOG.md) & [CHANGELOG.md](CHANGELOG.md)
- [docs/HARDWARE_GPU.md](docs/HARDWARE_GPU.md)
