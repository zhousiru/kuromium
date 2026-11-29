"""Persona root variables.

Kuromium samples every hardware/derived value in ONE place: the C++ sampler in
the browser (`components/kuromium/persona.cc` + the generated device catalog).
The SDK never samples hardware itself; it can only pass *root* variables
(seed, OS, locale, egress, software flags, explicit catalog entry) and read the
resulting persona back with `Kuromium.getPersona`.
"""

from __future__ import annotations

import json
import os
import platform
import tempfile
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Keys accepted by the C++ ParsePersonaJsonOverrides() (root variables only).
ROOT_KEYS = frozenset({
    "seed", "os", "languages", "uiLocale", "timezone", "keyboardLayout",
    "prefersDarkMode", "colorScheme", "geoLatitude", "geoLongitude",
    "geoAccuracy", "geoEnabled", "webrtcPolicy", "webrtcPublicIp", "ipv4Only",
    "proxied", "noiseMode", "audioNoiseEnabled", "rectsNoiseEnabled",
    "hardwareGpuMode", "devicePixelRatio", "deviceClass", "catalogIndex",
    "officeFonts", "windowsHello", "hasWebcam", "bluetoothAvailable",
})


def host_arch() -> str:
    m = platform.machine().lower()
    if m in ("aarch64", "arm64"):
        return "arm64"
    return "x86_64"


def derive_keyboard_layout(languages: str | None) -> str:
    """Mirror of C++ DeriveKeyboardLayoutFromLanguages (informational only)."""
    if not languages:
        return "us"
    primary = languages.split(",")[0].strip().lower()
    for prefix, layout in (("ja", "jp"), ("de", "de"), ("fr", "fr"), ("es", "es"), ("ko", "kr")):
        if primary.startswith(prefix):
            return layout
    return "uk" if primary == "en-gb" else "us"


def validate_root_overrides(overrides: dict[str, Any]) -> dict[str, Any]:
    """Raise ValueError for derived/unknown keys (the browser rejects them too)."""
    bad = sorted(k for k in overrides if k not in ROOT_KEYS and k != "scope")
    if bad:
        raise ValueError(
            "Kuromium personas only accept root variables; derived keys "
            f"are sampled by the browser: {', '.join(bad)}"
        )
    return overrides


@dataclass
class PersonaProfile:
    """Root-variable persona overrides passed via `--kuromium-persona-file`."""

    seed: int | None = None
    os: str | None = None
    languages: str | None = None
    uiLocale: str | None = None
    timezone: str | None = None
    keyboardLayout: str | None = None
    prefersDarkMode: bool | None = None
    devicePixelRatio: float | None = None
    deviceClass: str | None = None
    catalogIndex: int | None = None
    officeFonts: bool | None = None
    windowsHello: bool | None = None
    hasWebcam: bool | None = None
    bluetoothAvailable: bool | None = None

    def to_kuromium_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in asdict(self).items() if v is not None}
        if "seed" in d:
            d["seed"] = str(d["seed"])
        return d

    def write_temp_file(self) -> Path:
        return write_persona_file(self.to_kuromium_dict())


def write_persona_file(overrides: dict[str, Any]) -> Path:
    validate_root_overrides(overrides)
    fd, path = tempfile.mkstemp(prefix="kuromium-persona-", suffix=".kuromium-tmp.json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(overrides, f)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return Path(path)


def generate_browserforge_persona(**_: Any) -> PersonaProfile:
    """Deprecated: hardware is sampled by the browser's catalog."""
    warnings.warn(
        "generate_browserforge_persona() is deprecated: Kuromium samples hardware in the "
        "browser from its BrowserForge-derived catalog. Pass root variables instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return PersonaProfile()
