#!/usr/bin/env python3
"""Drop flag ligatures from the bundled open-source emoji font (compat font mode).

Segoe UI Emoji has no country flags: Chrome on Windows renders a regional-
indicator pair such as U+1F1FA U+1F1F8 as two letters, and tag sequences
(England, Scotland, ...) as a black flag plus nothing. Noto Color Emoji draws
real flags through GSUB ligatures plus contextual fallbacks that turn an
unknown pair into a placeholder flag. Removing exactly those (ligatures of
regional indicators / tag characters, and contextual lookups whose coverage is
only such characters) keeps every other emoji unchanged.

usage: strip_flag_emoji.py <in.ttf> <out.ttf>      (needs fontTools)
"""
from __future__ import annotations

import sys

from fontTools.ttLib import TTFont


def is_flag_cp(cp: int) -> bool:
    return 0x1F1E6 <= cp <= 0x1F1FF or 0xE0020 <= cp <= 0xE007F


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    font = TTFont(src)
    rev: dict[str, int] = {}
    for table in font["cmap"].tables:
        for cp, glyph in table.cmap.items():
            rev.setdefault(glyph, cp)
    removed = 0
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for sub in lookup.SubTable:
            st = sub.ExtSubTable if lookup.LookupType == 7 else sub
            if getattr(st, "LookupType", lookup.LookupType) != 4 or not hasattr(st, "ligatures"):
                continue
            for first in list(st.ligatures):
                keep = []
                for lig in st.ligatures[first]:
                    seq = [first, *lig.Component]
                    cps = [rev.get(g) for g in seq]
                    # A flag ligature: regional-indicator pair, or tag sequence after U+1F3F4.
                    flag = all(c is not None and is_flag_cp(c) for c in cps) or (
                        cps[0] == 0x1F3F4 and len(cps) > 1 and all(c is not None and is_flag_cp(c) for c in cps[1:]))
                    if flag:
                        removed += 1
                    else:
                        keep.append(lig)
                if keep:
                    st.ligatures[first] = keep
                else:
                    del st.ligatures[first]
    # Contextual flag fallbacks (unknown RI pair -> placeholder flag): unhook any
    # (chain) context lookup whose input coverage is only flag characters.
    gsub = font["GSUB"].table
    flag_lookups = set()
    for i, lookup in enumerate(gsub.LookupList.Lookup):
        for sub in lookup.SubTable:
            st = sub.ExtSubTable if lookup.LookupType == 7 else sub
            if getattr(st, "LookupType", lookup.LookupType) not in (5, 6):
                continue
            covs = []
            for attr in ("Coverage", "InputCoverage"):
                c = getattr(st, attr, None)
                covs += (c if isinstance(c, list) else [c]) if c is not None else []
            glyphs = [g for c in covs for g in c.glyphs]
            if glyphs and all(rev.get(g) is not None and is_flag_cp(rev[g]) for g in glyphs):
                flag_lookups.add(i)
    for rec in gsub.FeatureList.FeatureRecord:
        before = rec.Feature.LookupListIndex
        rec.Feature.LookupListIndex = [i for i in before if i not in flag_lookups]
        rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)
        removed += len(before) - len(rec.Feature.LookupListIndex)
    font.save(dst)
    print(f"strip_flag_emoji: removed {removed} flag ligatures/lookups -> {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
