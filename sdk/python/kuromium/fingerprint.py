"""BrowserForge-backed joint-distribution fingerprint generator for Kuromium.

Samples realistic desktop Chrome hardware/screen/GPU profiles from BrowserForge's
Bayesian network and normalizes them under Kuromium's RFC-0001 Self-Consistency Axioms:
  1. Host CPU architecture lock (x86_64 hosts never emit ARM64 Apple Silicon).
  2. Rejects software/VM/mobile GPUs (SwiftShader, llvmpipe, Basic Render, Mali).
  3. Clamps navigator.deviceMemory to W3C/Chrome's {2, 4, 8} GiB bucket and derives
     coherent V8 jsHeapSizeLimit.
  4. Aligns screen/avail/outer/scrollbar/colorGamut/keyboardLayout/WebGPU fields.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

BAD_GPU_PATTERNS = (
    "swiftshader",
    "llvmpipe",
    "basic render",
    "vmware",
    "virtualbox",
    "parallels",
    "qemu",
    "mesa offscreen",
    "softpipe",
    "subzero",
    "google inc. (google)",
    "mali",
    "adreno",
    "powervr",
    "qualcomm",
    "vivante",
    "videocore",
)

VALID_CORES = (4, 6, 8, 10, 12, 14, 16, 20, 24, 32)


def host_arch() -> str:
    m = platform.machine().lower()
    if m in ("aarch64", "arm64"):
        return "arm64"
    return "x86_64"


def derive_keyboard_layout(languages: str | None) -> str:
    if not languages:
        return "us"
    primary = languages.split(",")[0].strip().lower()
    if primary.startswith("ja"):
        return "jp"
    if primary.startswith("de"):
        return "de"
    if primary.startswith("fr"):
        return "fr"
    if primary.startswith("es"):
        return "es"
    if primary.startswith("ko"):
        return "kr"
    if primary == "en-gb":
        return "uk"
    return "us"


def _infer_webgpu(vendor: str, renderer: str, os_family: str) -> dict[str, Any]:
    low = f"{vendor} {renderer}".lower()
    dev_match = re.search(r"\(0x0*([0-9a-f]{4})\)", low)
    dev_id = f"0x{dev_match.group(1)}" if dev_match else ""

    if os_family == "macOS" and "apple" in low:
        m = re.search(r"apple\s+m[1-5](?:\s+(?:pro|max|ultra))?", renderer, re.I)
        desc = m.group(0) if m else "Apple M3"
        return {
            "webgpuVendor": "apple",
            "webgpuArchitecture": "metal-3",
            "webgpuDevice": "",
            "webgpuDescription": desc,
            "webgpuSubgroupMinSize": 4,
            "webgpuSubgroupMaxSize": 32,
        }

    if "nvidia" in low:
        arch = "ampere"
        if any(k in low for k in ("rtx 50", "5070", "5080", "5090")):
            arch = "blackwell"
        elif any(k in low for k in ("rtx 40", "4050", "4060", "4070", "4080", "4090")):
            arch = "ada-lovelace"
        elif any(k in low for k in ("rtx 20", "gtx 16", "1650", "1660", "2060", "2070", "2080")):
            arch = "turing"
        elif any(k in low for k in ("gtx 10", "1050", "1060", "1070", "1080")):
            arch = "pascal"
        m = re.search(r"NVIDIA GeForce [A-Za-z0-9 +\-]+?(?=\s*\(0x|/PCIe|\s*Direct3D|\s*vs_|,|$)", renderer)
        desc = m.group(0).strip() if m else "NVIDIA GeForce RTX 3060"
        return {
            "webgpuVendor": "nvidia",
            "webgpuArchitecture": arch,
            "webgpuDevice": dev_id,
            "webgpuDescription": desc,
            "webgpuSubgroupMinSize": 32,
            "webgpuSubgroupMaxSize": 32,
        }

    if "amd" in low or "radeon" in low:
        arch = "rdna-2"
        if any(k in low for k in ("rx 7", "7600", "7700", "7800", "7900", "780m", "860m", "880m")):
            arch = "rdna-3"
        elif any(k in low for k in ("rx 5", "5500", "5600", "5700")):
            arch = "rdna-1"
        m = re.search(r"AMD Radeon(?:\(TM\))? [A-Za-z0-9 +\-]+?(?=\s*\(0x|\s*\(radeonsi|\s*Direct3D|\s*vs_|,|$)", renderer)
        desc = m.group(0).strip() if m else "AMD Radeon RX 6700 XT"
        return {
            "webgpuVendor": "amd",
            "webgpuArchitecture": arch,
            "webgpuDevice": dev_id,
            "webgpuDescription": desc,
            "webgpuSubgroupMinSize": 32,
            "webgpuSubgroupMaxSize": 64,
        }

    arch = "xe-lpg" if "arc" in low else ("gen-9" if any(k in low for k in ("uhd graphics 620", "uhd graphics 630", "hd graphics")) else "gen-12lp")
    m = re.search(r"Intel\(R\) [A-Za-z0-9() +\-]+?(?=\s*\(0x|\s*\([A-Z0-9\-]+\)|\s*Direct3D|\s*vs_|,|$)", renderer)
    desc = m.group(0).strip() if m else "Intel(R) Iris(R) Xe Graphics"
    return {
        "webgpuVendor": "intel",
        "webgpuArchitecture": arch,
        "webgpuDevice": dev_id,
        "webgpuDescription": desc,
        "webgpuSubgroupMinSize": 8,
        "webgpuSubgroupMaxSize": 32,
    }


def _clamp_device_memory(mem: int | float | None) -> int:
    if mem is None:
        return 8
    val = int(mem)
    if val <= 2:
        return 2
    if val <= 4:
        return 4
    return 8


def _derive_js_heap(mem: int) -> int:
    if mem <= 2:
        return 1090519040
    if mem <= 4:
        return 2197815296
    return 4294705152


def _clamp_cores(cores: int | None) -> int:
    if not cores or cores < 4:
        return 4
    return min(VALID_CORES, key=lambda c: abs(c - int(cores)))


@dataclass
class PersonaProfile:
    """Coherent persona payload accepted directly by Kuromium C++ (--kuromium-persona-file / CDP)."""

    seed: int
    os: str
    uaArchitecture: str
    hardwareConcurrency: int
    deviceMemory: int
    jsHeapSizeLimit: int
    webglVendor: str
    webglRenderer: str
    webgpuVendor: str
    webgpuArchitecture: str
    webgpuDevice: str
    webgpuDescription: str
    webgpuSubgroupMinSize: int
    webgpuSubgroupMaxSize: int
    screenWidth: int
    screenHeight: int
    availWidth: int
    availHeight: int
    availTop: int
    devicePixelRatio: float
    outerWidthDelta: int
    outerHeightDelta: int
    scrollbarWidth: int
    colorGamut: str
    prefersDarkMode: bool = False
    timezone: str | None = None
    languages: str | None = None
    keyboardLayout: str | None = None
    networkRttMs: int = 50
    networkDownlinkMbps: float = 10.0
    batteryCharging: bool = True
    batteryLevel: float = 1.0

    def to_kuromium_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}

    def write_temp_file(self) -> Path:
        fd, path = tempfile.mkstemp(prefix="kuromium-bf-", suffix=".kuromium-tmp.json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.to_kuromium_dict(), f)
        except Exception:
            try:
                os.unlink(path)
            except OSError:
                pass
            raise
        return Path(path)


def generate_browserforge_persona(
    *,
    os_name: str = "windows",
    seed: int | str | None = None,
    timezone: str | None = None,
    languages: str | None = None,
    min_width: int = 1280,
    max_width: int = 3840,
    min_height: int = 720,
    max_height: int = 2160,
    prefers_dark_mode: bool | None = None,
    strict_arch: bool = True,
    max_attempts: int = 120,
) -> PersonaProfile:
    """Sample a coherent Chrome desktop persona using BrowserForge.

    Falls back gracefully if `browserforge` is not installed in the current
    Python environment (using Kuromium's built-in calibrated C++ corpus instead).
    """
    low_os = os_name.strip().lower()
    if low_os in ("mac", "macos", "darwin"):
        bf_os = "macos"
        canonical_os = "macOS"
    elif low_os == "linux":
        bf_os = "linux"
        canonical_os = "Linux"
    else:
        bf_os = "windows"
        canonical_os = "Windows"

    if seed is None:
        seed_int = int.from_bytes(os.urandom(8), "little") & 0x7FFFFFFFFFFFFFFF
    elif isinstance(seed, str):
        seed_int = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:15], 16)
    else:
        seed_int = int(seed) & 0x7FFFFFFFFFFFFFFF
    if seed_int == 0:
        seed_int = 77889911

    arch = host_arch()
    ua_arch = "arm" if arch == "arm64" else "x86"

    try:
        from browserforge.fingerprints import FingerprintGenerator, Screen  # type: ignore

        fg = FingerprintGenerator(
            browser="chrome",
            os=bf_os,
            screen=Screen(
                min_width=min_width,
                max_width=max_width,
                min_height=min_height,
                max_height=max_height,
            ),
        )
        for _ in range(max_attempts):
            fp = fg.generate()
            vc = fp.videoCard
            if not vc or not vc.vendor or not vc.renderer:
                continue
            vendor = vc.vendor.strip()
            renderer = vc.renderer.strip()
            low = f"{vendor} {renderer}".lower()
            if any(bad in low for bad in BAD_GPU_PATTERNS):
                continue

            if canonical_os == "Windows" and "d3d11" not in low and "direct3d11" not in low:
                continue
            if canonical_os == "Linux" and ("direct3d" in low or "metal" in low):
                continue
            if canonical_os == "macOS":
                is_apple_si = "apple" in low and any(f"m{n}" in low for n in (1, 2, 3, 4, 5))
                if strict_arch and arch == "x86_64" and is_apple_si:
                    continue
                if strict_arch and arch == "arm64" and not is_apple_si:
                    continue
                if "Apple M5" in renderer:
                    renderer = renderer.replace("Apple M5", "Apple M4")

            sw = int(fp.screen.width or 1920)
            sh = int(fp.screen.height or 1080)
            if sw < min_width or sh < min_height or sw < sh:
                continue

            dpr = float(fp.screen.devicePixelRatio or 1.0)
            if canonical_os == "macOS":
                dpr = 2.0 if dpr >= 1.5 else 1.0
                avail_top = int(fp.screen.availTop or 38)
                avail_top = 38 if avail_top < 24 or avail_top > 48 else avail_top
                avail_h = int(fp.screen.availHeight or (sh - 82))
                if avail_h >= sh or sh - avail_h > 140:
                    avail_h = sh - 82
                owd, ohd, sb, gamut = 0, 88, 0, "p3"
            elif canonical_os == "Linux":
                dpr = dpr if dpr in (1.0, 1.25, 1.5, 2.0) else 1.0
                avail_top, avail_h = 32, sh - 32
                owd, ohd, sb, gamut = 12, 85, 15, "srgb"
            else:
                dpr = dpr if dpr in (1.0, 1.25, 1.5, 1.75, 2.0) else 1.0
                avail_top = 0
                taskbar = sh - int(fp.screen.availHeight or (sh - 40))
                if taskbar < 32 or taskbar > 64:
                    taskbar = 40
                avail_h = sh - taskbar
                owd, ohd, sb, gamut = 16, 87, 17, "srgb"

            cores = _clamp_cores(fp.navigator.hardwareConcurrency)
            mem = _clamp_device_memory(fp.navigator.deviceMemory)
            wg = _infer_webgpu(vendor, renderer, canonical_os)
            dark = bool(prefers_dark_mode) if prefers_dark_mode is not None else ((seed_int % 3) == 0)
            kb = derive_keyboard_layout(languages)

            return PersonaProfile(
                seed=seed_int,
                os=canonical_os,
                uaArchitecture=ua_arch,
                hardwareConcurrency=cores,
                deviceMemory=mem,
                jsHeapSizeLimit=_derive_js_heap(mem),
                webglVendor=vendor[:120],
                webglRenderer=renderer[:240],
                webgpuVendor=wg["webgpuVendor"],
                webgpuArchitecture=wg["webgpuArchitecture"],
                webgpuDevice=wg["webgpuDevice"],
                webgpuDescription=wg["webgpuDescription"],
                webgpuSubgroupMinSize=wg["webgpuSubgroupMinSize"],
                webgpuSubgroupMaxSize=wg["webgpuSubgroupMaxSize"],
                screenWidth=sw,
                screenHeight=sh,
                availWidth=sw,
                availHeight=avail_h,
                availTop=avail_top,
                devicePixelRatio=dpr,
                outerWidthDelta=owd,
                outerHeightDelta=ohd,
                scrollbarWidth=sb,
                colorGamut=gamut,
                prefersDarkMode=dark,
                timezone=timezone,
                languages=languages,
                keyboardLayout=kb,
            )
    except ImportError:
        pass

    # Deterministic diverse fallback matching host arch when browserforge isn't installed
    # or no filtered sample matched within max_attempts.
    dark = bool(prefers_dark_mode) if prefers_dark_mode is not None else ((seed_int % 3) == 0)
    if canonical_os == "macOS":
        mac_pool = (
            [
                ("Google Inc. (Apple)", "ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)", 8, 1512, 982, 2.0),
                ("Google Inc. (Apple)", "ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)", 8, 1440, 900, 2.0),
                ("Google Inc. (Apple)", "ANGLE (Apple, ANGLE Metal Renderer: Apple M3 Pro, Unspecified Version)", 12, 1728, 1117, 2.0),
            ]
            if arch == "arm64"
            else [
                ("Google Inc. (Intel)", "ANGLE (Intel, ANGLE Metal Renderer: Intel(R) Iris(TM) Plus Graphics, Unspecified Version)", 8, 1440, 900, 2.0),
                ("Google Inc. (AMD)", "ANGLE (AMD, ANGLE Metal Renderer: AMD Radeon Pro 5500M, Unspecified Version)", 12, 1680, 1050, 2.0),
            ]
        )
        vendor, renderer, cores, sw, sh, dpr = mac_pool[seed_int % len(mac_pool)]
        wg = _infer_webgpu(vendor, renderer, canonical_os)
        return PersonaProfile(
            seed=seed_int, os="macOS", uaArchitecture=ua_arch,
            hardwareConcurrency=cores, deviceMemory=8, jsHeapSizeLimit=_derive_js_heap(8),
            webglVendor=vendor, webglRenderer=renderer, **wg,
            screenWidth=sw, screenHeight=sh, availWidth=sw, availHeight=sh - 82, availTop=38,
            devicePixelRatio=dpr, outerWidthDelta=0, outerHeightDelta=88, scrollbarWidth=0,
            colorGamut="p3", prefersDarkMode=dark, timezone=timezone, languages=languages,
            keyboardLayout=derive_keyboard_layout(languages),
        )
    if canonical_os == "Linux":
        lin_pool = [
            ("Google Inc. (NVIDIA Corporation)", "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 3060/PCIe/SSE2, OpenGL 4.5.0)", 12, 1920, 1080),
            ("Google Inc. (Intel)", "ANGLE (Intel, Mesa Intel(R) Iris(R) Xe Graphics (ADL GT2), OpenGL 4.6)", 8, 1920, 1080),
            ("Google Inc. (AMD)", "ANGLE (AMD, AMD Radeon RX 6700 XT (radeonsi, navi22, LLVM 18.1.3, DRM 3.57), OpenGL 4.6)", 16, 2560, 1440),
        ]
        vendor, renderer, cores, sw, sh = lin_pool[seed_int % len(lin_pool)]
        wg = _infer_webgpu(vendor, renderer, canonical_os)
        return PersonaProfile(
            seed=seed_int, os="Linux", uaArchitecture=ua_arch,
            hardwareConcurrency=cores, deviceMemory=8, jsHeapSizeLimit=_derive_js_heap(8),
            webglVendor=vendor, webglRenderer=renderer, **wg,
            screenWidth=sw, screenHeight=sh, availWidth=sw, availHeight=sh - 32, availTop=32,
            devicePixelRatio=1.0, outerWidthDelta=12, outerHeightDelta=85, scrollbarWidth=15,
            colorGamut="srgb", prefersDarkMode=dark, timezone=timezone, languages=languages,
            keyboardLayout=derive_keyboard_layout(languages),
        )
    win_pool = [
        ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 (0x00002504) Direct3D11 vs_5_0 ps_5_0, D3D11)", 12, 8, 1920, 1080, 40, 1.0),
        ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce RTX 4060 (0x00002882) Direct3D11 vs_5_0 ps_5_0, D3D11)", 16, 8, 2560, 1440, 48, 1.0),
        ("Google Inc. (Intel)", "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics (0x000046A8) Direct3D11 vs_5_0 ps_5_0, D3D11)", 8, 8, 1920, 1080, 48, 1.25),
        ("Google Inc. (Intel)", "ANGLE (Intel, Intel(R) UHD Graphics 630 (0x00003E92) Direct3D11 vs_5_0 ps_5_0, D3D11)", 8, 8, 1536, 864, 48, 1.25),
        ("Google Inc. (AMD)", "ANGLE (AMD, AMD Radeon RX 6700 XT (0x000073DF) Direct3D11 vs_5_0 ps_5_0, D3D11)", 16, 8, 2560, 1440, 40, 1.0),
        ("Google Inc. (NVIDIA)", "ANGLE (NVIDIA, NVIDIA GeForce GTX 1660 SUPER (0x000021C4) Direct3D11 vs_5_0 ps_5_0, D3D11)", 12, 8, 1920, 1080, 40, 1.0),
    ]
    vendor, renderer, cores, mem, sw, sh, tb, dpr = win_pool[seed_int % len(win_pool)]
    wg = _infer_webgpu(vendor, renderer, "Windows")
    return PersonaProfile(
        seed=seed_int, os="Windows", uaArchitecture=ua_arch,
        hardwareConcurrency=cores, deviceMemory=mem, jsHeapSizeLimit=_derive_js_heap(mem),
        webglVendor=vendor, webglRenderer=renderer, **wg,
        screenWidth=sw, screenHeight=sh, availWidth=sw, availHeight=sh - tb, availTop=0,
        devicePixelRatio=dpr, outerWidthDelta=16, outerHeightDelta=87, scrollbarWidth=17,
        colorGamut="srgb", prefersDarkMode=dark, timezone=timezone, languages=languages,
        keyboardLayout=derive_keyboard_layout(languages),
    )
