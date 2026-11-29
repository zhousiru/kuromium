#!/usr/bin/env python3
"""Generate a BrowserForge-calibrated real-population device corpus for C++ Kuromium.

Usage:
    uv run --with browserforge python scripts/gen_browserforge_corpus.py

Outputs:
    src_overlay/components/kuromium/device_corpus.inc
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

from browserforge.fingerprints import FingerprintGenerator

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "src_overlay" / "components" / "kuromium" / "device_corpus.inc"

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

VALID_CHROME_DEVICE_MEMORY = (2, 4, 8)
VALID_CORES = (4, 6, 8, 10, 12, 14, 16, 20, 24, 32)


def _c_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _infer_webgpu(vendor: str, renderer: str, os_family: str) -> tuple[str, str, str, str, int, int, int]:
    """Return (wg_vendor, wg_arch, wg_device, wg_desc, sg_min, sg_max, max_buf_mb)."""
    low = (vendor + " " + renderer).lower()
    dev_match = re.search(r"\(0x0*([0-9a-f]{4})\)", low)
    dev_id = f"0x{dev_match.group(1)}" if dev_match else ""

    if os_family == "macOS" and "apple" in low:
        m = re.search(r"apple\s+m[1-5](?:\s+(?:pro|max|ultra))?", renderer, re.I)
        desc = m.group(0) if m else "Apple M3"
        return ("apple", "metal-3", "", desc, 4, 32, 2048)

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
        return ("nvidia", arch, dev_id, desc, 32, 32, 2048)

    if "amd" in low or "radeon" in low:
        arch = "rdna-2"
        if any(k in low for k in ("rx 7", "7600", "7700", "7800", "7900", "780m", "760m", "860m", "880m", "890m")):
            arch = "rdna-3"
        elif any(k in low for k in ("rx 5", "5500", "5600", "5700")):
            arch = "rdna-1"
        elif any(k in low for k in ("vega", "rx 580", "rx 570", "rx 480")):
            arch = "gcn-5"
        m = re.search(r"AMD Radeon(?:\(TM\))? [A-Za-z0-9 +\-]+?(?=\s*\(0x|\s*\(radeonsi|\s*Direct3D|\s*vs_|,|$)", renderer)
        desc = m.group(0).strip() if m else "AMD Radeon RX 6700 XT"
        return ("amd", arch, dev_id, desc, 32, 64, 2048)

    # Intel integrated / Arc
    arch = "gen-12lp"
    if "arc" in low:
        arch = "xe-lpg"
    elif any(k in low for k in ("uhd graphics 620", "uhd graphics 630", "hd graphics")):
        arch = "gen-9"
    m = re.search(r"Intel\(R\) [A-Za-z0-9() +\-]+?(?=\s*\(0x|\s*\([A-Z0-9\-]+\)|\s*Direct3D|\s*vs_|,|$)", renderer)
    desc = m.group(0).strip() if m else "Intel(R) Iris(R) Xe Graphics"
    return ("intel", arch, dev_id, desc, 8, 32, 1024)


def _clamp_device_memory(mem: int | float | None) -> int:
    # Chrome spec caps navigator.deviceMemory at 8 GiB.
    if mem is None:
        return 8
    val = int(mem)
    if val <= 2:
        return 2
    if val <= 4:
        return 4
    return 8


def _clamp_cores(cores: int | None) -> int:
    if not cores or cores < 4:
        return 4
    best = min(VALID_CORES, key=lambda c: abs(c - int(cores)))
    return best


def _sample_bucket(
    os_arg: str,
    os_family: str,
    arch: str,
    target_count: int,
    max_attempts: int = 4000,
) -> list[dict]:
    fg = FingerprintGenerator(browser="chrome", os=os_arg)
    records: list[dict] = []
    seen_keys: set[tuple] = set()

    for _ in range(max_attempts):
        if len(records) >= target_count:
            break
        fp = fg.generate()
        vc = fp.videoCard
        if not vc or not vc.vendor or not vc.renderer:
            continue
        low = (vc.vendor + " " + vc.renderer).lower()
        if any(bad in low for bad in BAD_GPU_PATTERNS):
            continue

        # Architecture self-consistency filter (GAP-D06)
        if os_family == "macOS":
            is_apple_silicon = "apple" in low and ("m1" in low or "m2" in low or "m3" in low or "m4" in low or "m5" in low)
            if arch == "arm64" and not is_apple_silicon:
                continue
            if arch == "x86_64" and is_apple_silicon:
                continue
        elif os_family == "Windows":
            if "direct3d11" not in low and "d3d11" not in low:
                continue
        elif os_family == "Linux":
            if "direct3d" in low or "metal" in low:
                continue

        sw = int(fp.screen.width or 0)
        sh = int(fp.screen.height or 0)
        if sw < 1280 or sh < 720 or sw > 3840 or sh > 2160:
            continue
        if sw < sh:
            continue

        dpr = float(fp.screen.devicePixelRatio or 1.0)
        if os_family == "macOS":
            dpr = 2.0 if dpr >= 1.5 else 1.0
        elif dpr not in (1.0, 1.25, 1.5, 1.75, 2.0):
            dpr = 1.0

        avail_w = sw
        if os_family == "macOS":
            avail_top = int(fp.screen.availTop or 38)
            if avail_top < 24 or avail_top > 48:
                avail_top = 38
            avail_h = int(fp.screen.availHeight or (sh - 82))
            if avail_h >= sh or sh - avail_h > 140:
                avail_h = sh - 82
            outer_w_delta = 0
            outer_h_delta = 88
        elif os_family == "Linux":
            avail_top = 32
            avail_h = sh - 32
            outer_w_delta = 12
            outer_h_delta = 85
        else:
            avail_top = 0
            taskbar = sh - int(fp.screen.availHeight or (sh - 40))
            if taskbar < 32 or taskbar > 64:
                taskbar = 40
            avail_h = sh - taskbar
            outer_w_delta = 16
            outer_h_delta = 87

        cores = _clamp_cores(fp.navigator.hardwareConcurrency)
        mem = _clamp_device_memory(fp.navigator.deviceMemory)

        # Clean renderer string length and ensure ASCII-safe
        vendor = vc.vendor.strip()[:120]
        renderer = vc.renderer.strip()[:240]
        if not renderer.isascii() or not vendor.isascii():
            continue

        # Normalize macOS Apple M5 -> M4 for current real-world Chrome 159 prevalence
        if "Apple M5" in renderer:
            renderer = renderer.replace("Apple M5", "Apple M4")

        key = (os_family, arch, renderer, sw, sh, dpr, cores, mem)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        wg_v, wg_a, wg_d, wg_desc, sg_min, sg_max, max_buf_mb = _infer_webgpu(vendor, renderer, os_family)
        records.append({
            "os_family": os_family,
            "arch": arch,
            "webgl_vendor": vendor,
            "webgl_renderer": renderer,
            "webgpu_vendor": wg_v,
            "webgpu_arch": wg_a,
            "webgpu_device": wg_d,
            "webgpu_desc": wg_desc,
            "sg_min": sg_min,
            "sg_max": sg_max,
            "max_buf_mb": max_buf_mb,
            "sw": sw,
            "sh": sh,
            "avail_w": avail_w,
            "avail_h": avail_h,
            "avail_top": avail_top,
            "dpr": dpr,
            "outer_w_delta": outer_w_delta,
            "outer_h_delta": outer_h_delta,
            "cores": cores,
            "mem": mem,
        })

    return records


def main() -> int:
    win = _sample_bucket("windows", "Windows", "x86_64", 80, max_attempts=6000)
    mac_arm = _sample_bucket("macos", "macOS", "arm64", 24, max_attempts=4000)
    mac_x64 = _sample_bucket("macos", "macOS", "x86_64", 12, max_attempts=4000)
    lin = _sample_bucket("linux", "Linux", "x86_64", 12, max_attempts=4000)

    # Ensure Linux x86_64 & macOS x86_64 have clean desktop hardware fallbacks if BrowserForge
    # dataset skews heavily toward Apple Silicon / SwiftShader.
    if len(mac_x64) < 6:
        mac_x64.extend([
            {
                "os_family": "macOS", "arch": "x86_64",
                "webgl_vendor": "Google Inc. (Intel)",
                "webgl_renderer": "ANGLE (Intel, ANGLE Metal Renderer: Intel(R) Iris(TM) Plus Graphics, Unspecified Version)",
                "webgpu_vendor": "intel", "webgpu_arch": "gen-11", "webgpu_device": "",
                "webgpu_desc": "Intel(R) Iris(TM) Plus Graphics",
                "sg_min": 8, "sg_max": 32, "max_buf_mb": 1024,
                "sw": 1440, "sh": 900, "avail_w": 1440, "avail_h": 820, "avail_top": 38,
                "dpr": 2.0, "outer_w_delta": 0, "outer_h_delta": 88, "cores": 8, "mem": 8,
            },
            {
                "os_family": "macOS", "arch": "x86_64",
                "webgl_vendor": "Google Inc. (AMD)",
                "webgl_renderer": "ANGLE (AMD, ANGLE Metal Renderer: AMD Radeon Pro 5500M, Unspecified Version)",
                "webgpu_vendor": "amd", "webgpu_arch": "rdna-1", "webgpu_device": "",
                "webgpu_desc": "AMD Radeon Pro 5500M",
                "sg_min": 32, "sg_max": 64, "max_buf_mb": 2048,
                "sw": 1792, "sh": 1120, "avail_w": 1792, "avail_h": 1040, "avail_top": 38,
                "dpr": 2.0, "outer_w_delta": 0, "outer_h_delta": 88, "cores": 12, "mem": 8,
            },
        ])
    if len(lin) < 8:
        lin.extend([
            {
                "os_family": "Linux", "arch": "x86_64",
                "webgl_vendor": "Google Inc. (NVIDIA Corporation)",
                "webgl_renderer": "ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 3060/PCIe/SSE2, OpenGL 4.5.0)",
                "webgpu_vendor": "nvidia", "webgpu_arch": "ampere", "webgpu_device": "0x2504",
                "webgpu_desc": "NVIDIA GeForce RTX 3060",
                "sg_min": 32, "sg_max": 32, "max_buf_mb": 2048,
                "sw": 1920, "sh": 1080, "avail_w": 1920, "avail_h": 1048, "avail_top": 32,
                "dpr": 1.0, "outer_w_delta": 12, "outer_h_delta": 85, "cores": 12, "mem": 8,
            },
            {
                "os_family": "Linux", "arch": "x86_64",
                "webgl_vendor": "Google Inc. (Intel)",
                "webgl_renderer": "ANGLE (Intel, Mesa Intel(R) Iris(R) Xe Graphics (ADL GT2), OpenGL 4.6)",
                "webgpu_vendor": "intel", "webgpu_arch": "gen-12lp", "webgpu_device": "0x46a6",
                "webgpu_desc": "Intel(R) Iris(R) Xe Graphics",
                "sg_min": 8, "sg_max": 32, "max_buf_mb": 1024,
                "sw": 1920, "sh": 1080, "avail_w": 1920, "avail_h": 1048, "avail_top": 32,
                "dpr": 1.0, "outer_w_delta": 12, "outer_h_delta": 85, "cores": 8, "mem": 8,
            },
            {
                "os_family": "Linux", "arch": "x86_64",
                "webgl_vendor": "Google Inc. (AMD)",
                "webgl_renderer": "ANGLE (AMD, AMD Radeon RX 6700 XT (radeonsi, navi22, LLVM 18.1.3), OpenGL 4.6)",
                "webgpu_vendor": "amd", "webgpu_arch": "rdna-2", "webgpu_device": "0x73df",
                "webgpu_desc": "AMD Radeon RX 6700 XT",
                "sg_min": 32, "sg_max": 64, "max_buf_mb": 2048,
                "sw": 2560, "sh": 1440, "avail_w": 2560, "avail_h": 1408, "avail_top": 32,
                "dpr": 1.0, "outer_w_delta": 12, "outer_h_delta": 85, "cores": 16, "mem": 8,
            },
        ])

    all_recs = win + mac_arm + mac_x64 + lin
    lines = [
        "// AUTO-GENERATED by scripts/gen_browserforge_corpus.py from BrowserForge BayesianNetwork.",
        "// Filtered & normalized under Kuromium RFC-0001 Self-Consistency Axioms.",
        f"// Total records: {len(all_recs)} (Windows x64: {len(win)}, macOS arm64: {len(mac_arm)}, macOS x64: {len(mac_x64)}, Linux x64: {len(lin)})",
        "",
        "struct DeviceCorpusEntry {",
        "  const char* os_family;",
        "  const char* arch;",
        "  const char* webgl_vendor;",
        "  const char* webgl_renderer;",
        "  const char* webgpu_vendor;",
        "  const char* webgpu_architecture;",
        "  const char* webgpu_device;",
        "  const char* webgpu_description;",
        "  uint32_t webgpu_subgroup_min_size;",
        "  uint32_t webgpu_subgroup_max_size;",
        "  uint32_t webgpu_max_buffer_mb;",
        "  int32_t screen_width;",
        "  int32_t screen_height;",
        "  int32_t avail_width;",
        "  int32_t avail_height;",
        "  int32_t avail_top;",
        "  float device_pixel_ratio;",
        "  int32_t outer_width_delta;",
        "  int32_t outer_height_delta;",
        "  uint32_t hardware_concurrency;",
        "  float device_memory;",
        "};",
        "",
        f"constexpr std::array<DeviceCorpusEntry, {len(all_recs)}> kDeviceCorpus = {{{{",
    ]
    for r in all_recs:
        lines.append(
            "  {"
            f'"{_c_escape(r["os_family"])}", "{_c_escape(r["arch"])}", '
            f'"{_c_escape(r["webgl_vendor"])}", "{_c_escape(r["webgl_renderer"])}", '
            f'"{_c_escape(r["webgpu_vendor"])}", "{_c_escape(r["webgpu_arch"])}", '
            f'"{_c_escape(r["webgpu_device"])}", "{_c_escape(r["webgpu_desc"])}", '
            f'{r["sg_min"]}u, {r["sg_max"]}u, {r["max_buf_mb"]}u, '
            f'{r["sw"]}, {r["sh"]}, {r["avail_w"]}, {r["avail_h"]}, {r["avail_top"]}, '
            f'{r["dpr"]:.2f}f, {r["outer_w_delta"]}, {r["outer_h_delta"]}, '
            f'{r["cores"]}u, {r["mem"]}.0f'
            "},"
        )
    lines.append("}};")
    lines.append("")

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    c = Counter((r["os_family"], r["arch"]) for r in all_recs)
    print(f"Wrote {len(all_recs)} BrowserForge records to {OUT_PATH}: {dict(c)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
