#!/usr/bin/env python3
"""Generate Kuromium's unified device catalog for the C++ sampler.

Single source of truth for sampled hardware:
  * Joint distribution (GPU renderer x screen x DPR x CPU threads x memory) comes from
    BrowserForge's real-traffic Bayesian network.
  * GPU architecture is derived from the PCI device id with Dawn's own table
    (third_party/dawn/src/dawn/gpu_info.json), exactly as Chrome reports it.
  * Impossible tuples (e.g. a 2C/4T Haswell-ULT iGPU with 16 threads) are dropped.

Usage:
    uv run --with browserforge python3 scripts/gen_catalog.py \
        --gpu-info ~/build/kuromium/chromium/src/third_party/dawn/src/dawn/gpu_info.json

Output:
    src_overlay/components/kuromium/device_catalog.inc
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

from browserforge.fingerprints import FingerprintGenerator

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "src_overlay" / "components" / "kuromium" / "device_catalog.inc"
CATALOG_VERSION = 3

BAD_GPU_PATTERNS = (
    "swiftshader", "llvmpipe", "basic render", "vmware", "virtualbox", "parallels", "qemu",
    "mesa offscreen", "softpipe", "subzero", "google inc. (google)", "mali", "adreno",
    "powervr", "qualcomm", "vivante", "videocore", "citrix", "microsoft",
)

# Chromium desktop navigator.deviceMemory: power of two in [2, 32]
# (third_party/blink/common/device_memory/approximated_device_memory.cc, kMaxMemory = 32).
VALID_DEVICE_MEMORY = (2, 4, 8, 16, 32)

VENDOR_IDS = {"amd": 0x1002, "intel": 0x8086, "nvidia": 0x10DE, "apple": 0x106B}

# Architectures that Chrome 158 can expose through D3D12 WebGPU and that are still
# common enough to appear in the population; older parts are dropped (宁缺毋滥).
SUPPORTED_ARCHS = {
    "nvidia": {"maxwell", "pascal", "turing", "ampere", "lovelace", "blackwell"},
    "amd": {"gcn-4", "gcn-5", "rdna-1", "rdna-2", "rdna-3", "rdna-4"},
    "intel": {"gen-9", "gen-11", "gen-12lp", "gen-12hp", "xe-lpg", "xe-2lpg", "xe-2hpg"},
}
# Max logical threads physically possible next to a given iGPU generation.
IGPU_MAX_THREADS = {"gen-9": 16, "gen-11": 8, "gen-12lp": 24, "xe-lpg": 22, "xe-2lpg": 8}


def js_enum_case(name: str) -> str:
    """Dawn's Name.js_enum_case(): 'Gen 12 LP' -> 'gen-12lp', 'RDNA 2' -> 'rdna-2'."""
    chunks = name.split(" ")
    out = chunks[0].lower()
    for chunk in chunks[1:]:
        if not out[-1].isdigit():
            out += "-"
        out += chunk.lower()
    return out


class DawnArch:
    def __init__(self, gpu_info_path: Path):
        data = json.loads(gpu_info_path.read_text())
        self.tables: dict[int, list[tuple[int, dict[int, str]]]] = {}
        for vname, v in data["vendors"].items():
            if vname.startswith("_"):
                continue
            vid = int(v["id"], 16)
            sets = []
            for dev_set in v.get("devices", []):
                if "mask" not in dev_set:
                    continue
                mask = int(dev_set["mask"], 16)
                m = {}
                for arch, ids in dev_set.get("architecture", {}).items():
                    if arch.startswith("_"):
                        continue
                    for i in ids:
                        if isinstance(i, str) and i.lower().startswith("0x"):
                            m[int(i, 16)] = js_enum_case(arch)
                sets.append((mask, m))
            self.tables[vid] = sets

    def arch(self, vendor_id: int, device_id: int) -> str | None:
        for mask, m in self.tables.get(vendor_id, []):
            a = m.get(device_id & mask)
            if a:
                return a
        return None


def classify(renderer: str) -> tuple[str, int] | None:
    low = renderer.lower()
    m = re.search(r"\(0x0*([0-9a-f]{1,4})\)", low)
    dev = int(m.group(1), 16) if m else None
    if "nvidia" in low:
        return ("nvidia", dev) if dev else None
    if "amd" in low or "radeon" in low:
        return ("amd", dev) if dev else None
    if "intel" in low:
        return ("intel", dev) if dev else None
    return None


def is_integrated(vendor: str, renderer: str) -> bool:
    low = renderer.lower()
    if vendor == "intel":
        return "arc(tm) a" not in low and " a3" not in low and " a5" not in low and " a7" not in low
    if vendor == "amd":
        return (re.search(r"radeon\s?\(tm\) graphics", low) is not None
                or re.search(r"\b\d{3}m graphics|vega \d+ graphics|radeon\(tm\) vega", low) is not None)
    return False


def is_laptop(vendor: str, renderer: str, integrated: bool, arch: str, dpr: float) -> bool:
    low = renderer.lower()
    if "laptop" in low or " mx" in low or re.search(r"\b\d{3,4}m\b", low):
        return True
    if not integrated:
        return False
    if "iris" in low or arch in ("gen-11", "xe-lpg", "xe-2lpg"):
        return True
    if re.search(r"uhd graphics 7[357]0", low):
        return False
    return dpr > 1.0


def c_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def nearest_mem(v) -> int:
    try:
        val = float(v)
    except (TypeError, ValueError):
        return 8
    return min(VALID_DEVICE_MEMORY, key=lambda m: abs(m - val))


def sample_windows(dawn: DawnArch, target: int, attempts: int) -> list[dict]:
    fg = FingerprintGenerator(browser="chrome", os="windows")
    out, seen = [], set()
    drops = Counter()
    for _ in range(attempts):
        if len(out) >= target:
            break
        fp = fg.generate()
        vc = fp.videoCard
        if not vc or not vc.vendor or not vc.renderer:
            drops["no-gpu"] += 1
            continue
        renderer, vendor_str = vc.renderer.strip(), vc.vendor.strip()
        low = (vendor_str + " " + renderer).lower()
        if any(b in low for b in BAD_GPU_PATTERNS) or "direct3d11" not in low or not renderer.isascii():
            drops["filtered"] += 1
            continue
        cls = classify(renderer)
        if not cls:
            drops["no-device-id"] += 1
            continue
        vendor, dev = cls
        arch = dawn.arch(VENDOR_IDS[vendor], dev)
        if not arch or arch not in SUPPORTED_ARCHS[vendor]:
            drops[f"arch:{arch}"] += 1
            continue
        integrated = is_integrated(vendor, renderer)
        sw, sh = int(fp.screen.width or 0), int(fp.screen.height or 0)
        if sw < 1280 or sh < 720 or sw > 3840 or sh > 2400 or sw < sh:
            drops["screen"] += 1
            continue
        dpr = float(fp.screen.devicePixelRatio or 1.0)
        if dpr not in (1.0, 1.25, 1.5, 1.75, 2.0):
            drops["dpr"] += 1
            continue
        taskbar = sh - int(fp.screen.availHeight or (sh - 48))
        if taskbar not in (40, 48):
            taskbar = 48
        cores = int(fp.navigator.hardwareConcurrency or 8)
        if cores < 2 or cores > 32 or (cores % 2 and cores != 2):
            drops["cores"] += 1
            continue
        if integrated and vendor == "intel" and cores > IGPU_MAX_THREADS.get(arch, 24):
            drops["impossible-igpu-threads"] += 1
            continue
        mem = nearest_mem(fp.navigator.deviceMemory)
        if mem < 4 and cores > 8:
            drops["impossible-mem"] += 1
            continue
        key = (renderer, sw, sh, dpr, cores, mem)
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "vendor": vendor, "webgl_vendor": vendor_str, "renderer": renderer, "device_id": dev,
            "arch": arch, "integrated": integrated, "laptop": is_laptop(vendor, renderer, integrated, arch, dpr),
            "sw": sw, "sh": sh, "taskbar": taskbar, "dpr": dpr, "cores": cores, "mem": mem,
        })
    print(f"windows: kept {len(out)}; drops: {dict(drops.most_common(12))}")
    return out


def render(entries: list[dict]) -> str:
    lines = [
        "// AUTO-GENERATED by scripts/gen_catalog.py — do not edit by hand.",
        "// BrowserForge joint distribution + Dawn gpu_info.json architectures.",
        f"// catalog_version={CATALOG_VERSION}; Windows x86_64 entries: {len(entries)}",
        "",
        f"inline constexpr uint32_t kDeviceCatalogVersion = {CATALOG_VERSION};",
        "",
        "struct DeviceCatalogEntry {",
        "  const char* webgl_vendor;    // e.g. \"Google Inc. (NVIDIA)\"",
        "  const char* webgl_renderer;  // full ANGLE D3D11 renderer string (catalog key)",
        "  GpuVendor vendor;",
        "  uint16_t pci_device_id;",
        "  const char* webgpu_architecture;  // Dawn js_enum_case() name",
        "  bool integrated;",
        "  bool laptop;",
        "  int32_t screen_width;",
        "  int32_t screen_height;",
        "  int32_t taskbar_height;",
        "  float device_pixel_ratio;",
        "  uint32_t hardware_concurrency;",
        "  float device_memory;",
        "};",
        "",
        f"inline constexpr DeviceCatalogEntry kWindowsDeviceCatalog[] = {{",
    ]
    vmap = {"nvidia": "GpuVendor::kNvidia", "amd": "GpuVendor::kAmd", "intel": "GpuVendor::kIntel"}
    for e in entries:
        lines.append(
            f"  {{{c_str(e['webgl_vendor'])}, {c_str(e['renderer'])}, {vmap[e['vendor']]}, 0x{e['device_id']:04x}, "
            f"{c_str(e['arch'])}, {'true' if e['integrated'] else 'false'}, {'true' if e['laptop'] else 'false'}, "
            f"{e['sw']}, {e['sh']}, {e['taskbar']}, {e['dpr']:.2f}f, {e['cores']}u, {float(e['mem']):.1f}f}},"
        )
    lines.append("};")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu-info", type=Path, required=True, help="Dawn src/dawn/gpu_info.json")
    ap.add_argument("--count", type=int, default=400)
    ap.add_argument("--attempts", type=int, default=60000)
    ap.add_argument("--seed", type=int, default=20261129)
    args = ap.parse_args()
    random.seed(args.seed)
    dawn = DawnArch(args.gpu_info)
    entries = sample_windows(dawn, args.count, args.attempts)
    entries.sort(key=lambda e: (e["vendor"], e["renderer"], e["dpr"], e["sw"], e["cores"], e["mem"]))
    dist = Counter(e["dpr"] for e in entries)
    print("dpr:", dict(dist), "integrated:", sum(e["integrated"] for e in entries), "laptop:", sum(e["laptop"] for e in entries))
    print("mem:", dict(Counter(e["mem"] for e in entries)), "arch:", dict(Counter(e["arch"] for e in entries)))
    OUT_PATH.write_text(render(entries), encoding="utf-8")
    print("wrote", OUT_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
