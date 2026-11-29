#!/usr/bin/env python3
"""List the Windows-stable Finch studies served to 100% of clients.

Maintainer tool for `WindowsStableDisabledFeatures()` (windows_catalog.cc): only
full rollouts that change a web-observable feature from its upstream default are
pinned; partial experiments never are.

usage: finch_seed_rollouts.py <seed> [--chromium-src DIR]

<seed> is a `VariationsSeedV2` / `VariationsSafeSeedV2` file from a real Windows
Chrome stable profile (zstd-compressed StoredSeed), or an uncompressed
VariationsSeed. With --chromium-src, each feature is annotated with its upstream
default and whether it backs a Blink runtime-enabled (web-exposed) feature.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

PLATFORM_WINDOWS = 0
CHANNEL_STABLE = 3
# Filter fields that narrow a study beyond platform/channel/version/date.
NARROWING_FILTERS = {6, 8, 9, 10, 11, 12, 15, 18, 22, 23, 24, 25, 26, 27}


def varint(b: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def fields(b: bytes) -> list[tuple[int, object]]:
    i, out = 0, []
    while i < len(b):
        k, i = varint(b, i)
        f, t = k >> 3, k & 7
        if t == 0:
            v, i = varint(b, i)
        elif t == 2:
            n, i = varint(b, i)
            v = b[i:i + n]
            i += n
        elif t == 5:
            v, i = b[i:i + 4], i + 4
        elif t == 1:
            v, i = b[i:i + 8], i + 8
        else:
            raise ValueError(f"wire type {t}")
        out.append((f, v))
    return out


def load_seed(path: Path) -> bytes:
    data = path.read_bytes()
    if data[:4] == b"\x28\xb5\x2f\xfd":  # zstd frame
        if not shutil.which("zstd"):
            sys.exit("zstd CLI is required to read a compressed seed")
        data = subprocess.run(["zstd", "-dqc"], input=data, capture_output=True, check=True).stdout
    top = fields(data)
    # StoredSeed wraps VariationsSeed bytes in field 1; a bare seed has studies in field 2.
    if any(f == 2 and isinstance(v, bytes) for f, v in top) and not any(f == 1 and len(v) > 1000 for f, v in top if isinstance(v, bytes)):
        return data
    return next(v for f, v in top if f == 1)


def full_rollouts(seed: bytes):
    for f, st in fields(seed):
        if f != 2:
            continue
        F = fields(st)
        name = next(v for g, v in F if g == 1).decode()
        flt: dict[int, list] = {}
        for g, fl in F:
            if g == 10:
                for h, x in fields(fl):
                    flt.setdefault(h, []).append(x)
        if flt.get(5) and PLATFORM_WINDOWS not in flt[5]:
            continue
        if flt.get(4) and CHANNEL_STABLE not in flt[4]:
            continue
        if NARROWING_FILTERS & flt.keys():
            continue
        exps = []
        for g, e in F:
            if g != 9:
                continue
            E = fields(e)
            ename = next((x.decode() for h, x in E if h == 1), "?")
            weight = next((x for h, x in E if h == 2), 0)
            en, dis = [], []
            for h, fa in E:
                if h == 12:
                    for k, x in fields(fa):
                        (en if k == 1 else dis if k == 2 else []).append(x.decode())
            exps.append((ename, weight, en, dis))
        total = sum(w for _, w, _, _ in exps)
        for ename, w, en, dis in exps:
            if total and w == total and (en or dis):
                yield name, ename, en, dis


def upstream_info(src: Path) -> tuple[dict[str, str], set[str]]:
    defaults: dict[str, str] = {}
    pat = re.compile(r"BASE_FEATURE\(k(\w+),\s*(?:\"\w+\",\s*)?base::FEATURE_(ENABLED|DISABLED)_BY_DEFAULT")
    for rel in ("third_party/blink/common", "content", "services/network", "net/base", "components"):
        for p in (src / rel).rglob("*features*.cc"):
            for m in pat.finditer(p.read_text(errors="ignore")):
                defaults.setdefault(m.group(1), m.group(2).lower())
    rtf = (src / "third_party/blink/renderer/platform/runtime_enabled_features.json5").read_text()
    blink = set(re.findall(r'name:\s*"(\w+)"', rtf)) | set(re.findall(r'base_feature:\s*"(\w+)"', rtf))
    return defaults, blink


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("seed", type=Path)
    ap.add_argument("--chromium-src", type=Path)
    a = ap.parse_args()
    defaults, blink = upstream_info(a.chromium_src) if a.chromium_src else ({}, set())
    for study, group, en, dis in full_rollouts(load_seed(a.seed)):
        def tag(feat: str, on: bool) -> str:
            d = defaults.get(feat, "?")
            redundant = (d == "enabled") == on and d != "?"
            return f"{'+' if on else '-'}{feat}[{d}{', blink' if feat in blink else ''}{', no-op' if redundant else ''}]"
        print(f"{study}/{group}: " + " ".join([tag(x, True) for x in en] + [tag(x, False) for x in dis]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
