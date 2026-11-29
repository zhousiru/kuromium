"""Widevine CDM hint-file seeding for Linux persistent profiles.

Chromium discovers a sideloaded Widevine CDM on Linux by reading a hint file
`<user-data-dir>/WidevineCdm/latest-component-updated-widevine-cdm` at early
startup. Because Playwright passes `--disable-component-update`, a fresh profile
never writes that hint file automatically. Pre-seeding it before launch lets a
user-provided Widevine CDM initialize on launch #1 (RFC-0001 Wave 5).
"""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path

_HINT_FILENAME = "latest-component-updated-widevine-cdm"


def _seeding_disabled() -> bool:
    val = os.environ.get("KUROMIUM_WIDEVINE", "").strip().lower()
    return val in ("0", "false", "off", "no")


def resolve_widevine_cdm_dir(binary_path: str | os.PathLike[str]) -> Path | None:
    custom = os.environ.get("KUROMIUM_WIDEVINE_CDM")
    if custom is not None:
        if not custom.strip():
            return None
        cdm = Path(custom)
        return cdm.resolve() if (cdm / "manifest.json").is_file() else None

    cache_dir = Path(os.environ.get("KUROMIUM_CACHE_DIR", str(Path.home() / ".kuromium")))
    for cdm in (
        Path(os.fspath(binary_path)).parent / "WidevineCdm",
        cache_dir / "WidevineCdm",
    ):
        if (cdm / "manifest.json").is_file():
            return cdm.resolve()
    return None


def seed_widevine_hint(
    user_data_dir: str | os.PathLike[str],
    binary_path: str | os.PathLike[str],
) -> Path | None:
    """Pre-seed Chromium's Widevine CDM hint file inside `user_data_dir`."""
    if platform.system() != "Linux" or _seeding_disabled():
        return None
    cdm_dir = resolve_widevine_cdm_dir(binary_path)
    if cdm_dir is None:
        return None
    try:
        hint_dir = Path(os.fspath(user_data_dir)) / "WidevineCdm"
        hint_dir.mkdir(parents=True, exist_ok=True)
        hint_file = hint_dir / _HINT_FILENAME
        payload = json.dumps({"Path": str(cdm_dir)})
        hint_file.write_text(payload, encoding="utf-8")
        return hint_file
    except OSError:
        return None
