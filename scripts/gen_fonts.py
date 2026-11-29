#!/usr/bin/env python3
"""Generate Kuromium's font configuration from ONE table.

Outputs (checked in, regenerate after editing COMPAT_ALIASES):
  assets/fonts/fonts.conf.template       compat mode (bundled open fonts + aliases)
  assets/fonts/fonts-real.conf.template  real mode (KUROMIUM_FONT_DIR, no aliases)
  src_overlay/components/kuromium/font_compat_table.inc   C++ table for FontFace local()

The same COMPAT_ALIASES drive CSS/canvas matching (fontconfig) and local()
lookup (C++), so a Windows family can never resolve to two different faces.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Windows family -> bundled open-source family (compat mode only). Metric-
# compatible substitutes first (Liberation/Carlito/Caladea); other core
# families get the closest available face. Optional (Office / FOD) families are
# deliberately absent: without the real file they must not exist.
COMPAT_ALIASES: list[tuple[str, str]] = [
    # Metric-compatible
    ("Arial", "Liberation Sans"),
    ("Times New Roman", "Liberation Serif"),
    ("Courier New", "Liberation Mono"),
    ("Calibri", "Carlito"),
    ("Calibri Light", "Carlito"),
    ("Cambria", "Caladea"),
    ("Cambria Math", "Caladea"),
    # Closest available faces (widths approximate)
    ("Arial Black", "URW Gothic"),
    ("Bahnschrift", "Nimbus Sans Narrow"),
    ("Candara", "Carlito"),
    ("Candara Light", "Carlito"),
    ("Cascadia Code", "DejaVu Sans Mono"),
    ("Cascadia Mono", "DejaVu Sans Mono"),
    ("Comic Sans MS", "Z003"),
    ("Consolas", "DejaVu Sans Mono"),
    ("Constantia", "URW Bookman"),
    ("Corbel", "Carlito"),
    ("Corbel Light", "Carlito"),
    ("Ebrima", "DejaVu Sans"),
    ("Franklin Gothic Medium", "Nimbus Sans"),
    ("Gabriola", "Z003"),
    ("Gadugi", "DejaVu Sans"),
    ("Georgia", "C059"),
    ("Impact", "Nimbus Sans Narrow"),
    ("Ink Free", "Z003"),
    ("Javanese Text", "DejaVu Serif"),
    ("Leelawadee UI", "DejaVu Sans"),
    ("Lucida Console", "Nimbus Mono PS"),
    ("Lucida Sans Unicode", "DejaVu Sans"),
    ("Marlett", "D050000L"),
    ("Microsoft Himalaya", "DejaVu Serif"),
    ("Microsoft New Tai Lue", "DejaVu Sans"),
    ("Microsoft PhagsPa", "DejaVu Sans"),
    ("Microsoft Sans Serif", "Liberation Sans"),
    ("Microsoft Tai Le", "DejaVu Sans"),
    ("Microsoft Yi Baiti", "DejaVu Sans"),
    ("Mongolian Baiti", "DejaVu Serif"),
    ("MV Boli", "Z003"),
    ("Myanmar Text", "DejaVu Sans"),
    ("Nirmala UI", "DejaVu Sans"),
    ("Palatino Linotype", "P052"),
    ("Segoe Fluent Icons", "Standard Symbols PS"),
    ("Segoe MDL2 Assets", "Standard Symbols PS"),
    ("Segoe Print", "URW Bookman"),
    ("Segoe Script", "Z003"),
    ("Segoe UI", "Carlito"),
    ("Segoe UI Black", "Carlito"),
    ("Segoe UI Emoji", "Noto Color Emoji"),
    ("Segoe UI Historic", "Carlito"),
    ("Segoe UI Light", "Carlito"),
    ("Segoe UI Semibold", "Carlito"),
    ("Segoe UI Semilight", "Carlito"),
    ("Segoe UI Symbol", "DejaVu Sans"),
    ("Segoe UI Variable", "Carlito"),
    ("Sitka", "Caladea"),
    ("Sitka Text", "Caladea"),
    ("Sylfaen", "Caladea"),
    ("Symbol", "Standard Symbols PS"),
    ("Tahoma", "Liberation Sans"),
    ("Trebuchet MS", "URW Gothic"),
    ("Verdana", "DejaVu Sans"),
    ("Webdings", "D050000L"),
    ("Wingdings", "D050000L"),
    # Windows 11 base CJK families (incl. localized names) -> Noto CJK by script.
    *[(f, "Noto Sans CJK JP") for f in ("Yu Gothic", "Yu Gothic Light", "Yu Gothic Medium", "Yu Gothic UI",
                                       "Yu Gothic UI Light", "Yu Gothic UI Semibold", "Yu Gothic UI Semilight",
                                       "游ゴシック", "游ゴシック Light", "游ゴシック Medium", "MS PGothic",
                                       "ＭＳ Ｐゴシック", "MS UI Gothic")],
    *[(f, "Noto Sans Mono CJK JP") for f in ("MS Gothic", "ＭＳ ゴシック")],
    *[(f, "Noto Sans CJK SC") for f in ("Microsoft YaHei", "Microsoft YaHei Light", "Microsoft YaHei UI",
                                       "Microsoft YaHei UI Light", "微软雅黑", "微软雅黑 Light")],
    *[(f, "Noto Serif CJK SC") for f in ("SimSun", "NSimSun", "宋体", "新宋体")],
    *[(f, "Noto Sans CJK TC") for f in ("Microsoft JhengHei", "Microsoft JhengHei Light", "Microsoft JhengHei UI",
                                       "Microsoft JhengHei UI Light", "微軟正黑體", "微軟正黑體 Light")],
    *[(f, "Noto Serif CJK TC") for f in ("MingLiU-ExtB", "PMingLiU-ExtB", "MingLiU_MSCS-ExtB")],
    ("MingLiU_HKSCS-ExtB", "Noto Serif CJK HK"),
    *[(f, "Noto Sans CJK KR") for f in ("Malgun Gothic", "Malgun Gothic Semilight")],
    # Windows FontSubstitutes registry: Helvetica / Times / Courier map to the
    # core Windows faces, so they must be width-identical to them.
    ("Helvetica", "Liberation Sans"),
    ("Times", "Liberation Serif"),
    ("Courier", "Liberation Mono"),
    ("MS Sans Serif", "Liberation Sans"),
    ("MS Shell Dlg", "Liberation Sans"),
    ("MS Shell Dlg 2", "Liberation Sans"),
]

# Windows Chrome generic families (locale_settings_win.grd); used by fontconfig
# only for Linux-side fallback paths. Blink's per-script defaults are set via
# WebPreferences (chrome_content_browser_client hook).
COMPAT_GENERICS = {
    "sans-serif": ["Liberation Sans"],
    "serif": ["Liberation Serif"],
    "monospace": ["DejaVu Sans Mono"],
    "emoji": ["Noto Color Emoji"],
}
# Windows FontSubstitutes (same list as windows_catalog.cc kFontSubstitutes).
REAL_SUBSTITUTES = [("Helvetica", "Arial"), ("Times", "Times New Roman"), ("Courier", "Courier New"),
                    ("MS Sans Serif", "Microsoft Sans Serif"), ("MS Shell Dlg", "Microsoft Sans Serif"),
                    ("MS Shell Dlg 2", "Tahoma")]

REAL_GENERICS = {
    "sans-serif": ["Arial"],
    "serif": ["Times New Roman"],
    "monospace": ["Consolas"],
    "cursive": ["Comic Sans MS"],
    "fantasy": ["Impact"],
    "emoji": ["Segoe UI Emoji"],
    "system-ui": ["Segoe UI"],
}

# no hinting (integer advances are a Linux tell); grayscale.
RENDER = """  <match target="font">
    <edit name="antialias" mode="assign"><bool>true</bool></edit>
    <edit name="hinting" mode="assign"><bool>false</bool></edit>
    <edit name="hintstyle" mode="assign"><const>hintnone</const></edit>
    <edit name="rgba" mode="assign"><const>none</const></edit>
    <edit name="lcdfilter" mode="assign"><const>lcdnone</const></edit>
    <edit name="embeddedbitmap" mode="assign"><bool>false</bool></edit>
  </match>
"""


def xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def alias(family: str, prefer: list[str]) -> str:
    fams = "".join(f"<family>{xml_escape(p)}</family>" for p in prefer)
    return f'  <alias binding="same"><family>{xml_escape(family)}</family><prefer>{fams}</prefer></alias>\n'


def compat_conf() -> str:
    out = ['<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n<fontconfig>\n',
           "  <!-- AUTO-GENERATED by scripts/gen_fonts.py (compat mode). Do not edit. -->\n",
           "  <dir>@FONTDIR@</dir>\n  <cachedir>@CACHEDIR@</cachedir>\n", RENDER]
    for win, target in COMPAT_ALIASES:
        out.append(alias(win, [target]))
    for g, fams in COMPAT_GENERICS.items():
        out.append(alias(g, fams))
    out.append("</fontconfig>\n")
    return "".join(out)


def real_conf() -> str:
    out = ['<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n<fontconfig>\n',
           "  <!-- AUTO-GENERATED by scripts/gen_fonts.py (real mode: KUROMIUM_FONT_DIR,\n"
           "       real Windows fonts only, no aliases). Do not edit. -->\n",
           "  <dir>@REALFONTDIR@</dir>\n  <cachedir>@CACHEDIR@</cachedir>\n", RENDER]
    for win, target in REAL_SUBSTITUTES:
        out.append(alias(win, [target]))
    for g, fams in REAL_GENERICS.items():
        out.append(alias(g, fams))
    out.append("</fontconfig>\n")
    return "".join(out)


def cxx_table() -> str:
    lines = ["// AUTO-GENERATED by scripts/gen_fonts.py — single source shared with",
             "// assets/fonts/fonts.conf.template. Do not edit.",
             "constexpr std::pair<std::string_view, std::string_view> kCompatAliases[] = {"]
    for win, target in COMPAT_ALIASES:
        lines.append(f'    {{"{win}", "{target}"}},')
    lines.append("};")
    return "\n".join(lines) + "\n"


def main() -> int:
    (REPO / "assets/fonts/fonts.conf.template").write_text(compat_conf(), encoding="utf-8")
    (REPO / "assets/fonts/fonts-real.conf.template").write_text(real_conf(), encoding="utf-8")
    (REPO / "src_overlay/components/kuromium/font_compat_table.inc").write_text(cxx_table(), encoding="utf-8")
    print("generated", len(COMPAT_ALIASES), "aliases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
