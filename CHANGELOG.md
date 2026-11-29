# Changelog

All notable changes to Kuromium are documented here. Detailed per-milestone upstream audits live in [docs/UPGRADE_LOG.md](docs/UPGRADE_LOG.md).

## [0.2.0] — 2026-11-29 (Chromium `159.0.8154.34`)

### Changed
- Bumped upstream Chromium baseline from `158.0.8127.88` to `159.0.8154.34` (`CHROMIUM_VERSION`, `persona.cc`, `Dockerfile.runtime`, `03-navigator-ua/0001`, and SDK version `0.2.0`).
- Rebased all 17 ordered patches in `patches/series` cleanly onto `159.0.8154.34`, including upstream removal of `ReduceAcceptLanguage` in `navigator_language.cc` and `profile_network_context_service.cc`.
- Hardened `scripts/kuromium.py` subrepo sync/patch reset (`v8` versioned base tags, `gclient sync --force`) and dynamic PGO profile lookup via `chrome/build/linux.pgo.txt`.

### Documentation
- Added [docs/UPGRADE_LOG.md](docs/UPGRADE_LOG.md) with the 5-dimension Chromium 159 audit and verified release gate baseline (6/6 E2E suites, Sannysoft 57/57, Rebrowser 16/16 green, CreepJS 0% headless/lies, Chrome 159 JA4/H2 parity).
- Updated [docs/UPGRADING_CHROMIUM.md](docs/UPGRADING_CHROMIUM.md) and [AGENTS.md](AGENTS.md) with the upstream surface audit checklist and direct-to-release workflow for routine clean bumps.

## [0.1.0] — 2026-11-29 (Chromium `158.0.8127.88`)

### Added
- Initial source-only Kuromium release on Chromium `158.0.8127.88` (`src_overlay/components/kuromium/` + 17 ordered patches across `chromium/src` and `v8`).
- Per-`BrowserContext` `memfd` shared-memory persona isolation, live `Kuromium.*` CDP rotation, BrowserForge desktop distribution sampling, unified IPv4-only DNS + strict WebRTC policy, and Python/TypeScript Playwright SDKs with Isolated-World `humanize=True`.
- Official static ThinLTO + Chromium/V8 PGO release pipeline and 6 verification suites (`tests/run_all.py --include-live-tls`, 31 invariants in `ci/invariants.yml`).
