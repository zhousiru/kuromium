#!/usr/bin/env python3
"""Unified E2E verification runner for Kuromium binaries.

Runs all verification suites in order, records per-suite wall-clock timing,
prints a clean summary table, and optionally emits a JSON report for CI.
Each underlying `verify_*.py` script remains independently executable.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent

DEFAULT_SUITES: list[tuple[str, str]] = [
    ("playwright", "verify_playwright.py"),
    ("m5_sdk", "verify_m5_sdk.py"),
    ("invariants", "verify_invariants.py"),
    ("humanize", "verify_humanize.py"),
    ("windows_coherence", "verify_windows_coherence.py"),
    ("passkeys", "verify_passkeys.py"),
]

OPTIONAL_SUITES: dict[str, str] = {
    "tls_h2": "verify_tls_h2_parity.py",
    "widevine": "verify_widevine.py",
}


def main() -> int:
    ap = argparse.ArgumentParser(description="Run Kuromium E2E verification suites")
    ap.add_argument("--binary", required=True, help="Path to kuromium or chrome binary")
    ap.add_argument(
        "--suite",
        action="append",
        dest="suites",
        choices=[name for name, _ in DEFAULT_SUITES] + list(OPTIONAL_SUITES),
        help="Run only specific suite(s); repeatable (default: all core suites)",
    )
    ap.add_argument(
        "--include-live-tls",
        action="store_true",
        help="Include live network TLS JA4 / HTTP/2 parity check (tls.peet.ws)",
    )
    ap.add_argument(
        "--include-widevine",
        action="store_true",
        help="Also run the Widevine end-to-end check (needs a user-provided CDM, KUROMIUM_WIDEVINE_CDM)",
    )
    ap.add_argument("--json-report", type=Path, default=None, help="Optional path to write JSON summary")
    args = ap.parse_args()

    all_map = dict(DEFAULT_SUITES)
    all_map.update(OPTIONAL_SUITES)

    if args.suites:
        selected = [(name, all_map[name]) for name in args.suites]
    else:
        selected = list(DEFAULT_SUITES)
        if args.include_live_tls:
            selected.append(("tls_h2", OPTIONAL_SUITES["tls_h2"]))
        if args.include_widevine:
            selected.append(("widevine", OPTIONAL_SUITES["widevine"]))

    env = os.environ.copy()
    sdk_py = str(REPO_ROOT / "sdk" / "python")
    env["PYTHONPATH"] = f"{sdk_py}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else sdk_py

    results: list[dict[str, object]] = []
    failed = 0

    for name, filename in selected:
        script = TESTS_DIR / filename
        print(f"\n==================== [{name}] {filename} ====================", flush=True)
        t0 = time.monotonic()
        proc = subprocess.run(
            [sys.executable, str(script), "--binary", args.binary],
            env=env,
        )
        elapsed = round(time.monotonic() - t0, 2)
        ok = proc.returncode == 0
        if not ok:
            failed += 1
        results.append(
            {
                "suite": name,
                "script": filename,
                "status": "PASS" if ok else "FAIL",
                "returncode": proc.returncode,
                "duration_sec": elapsed,
            }
        )

    print("\n==================== Kuromium E2E Summary ====================")
    print(f"{'Suite':<16} {'Status':<8} {'Time':>8}  Script")
    print("-" * 58)
    for row in results:
        print(f"{row['suite']:<16} {row['status']:<8} {row['duration_sec']:>7.2f}s  {row['script']}")
    print("-" * 58)
    total_sec = round(sum(float(r["duration_sec"]) for r in results), 2)
    print(f"Passed: {len(results) - failed}/{len(results)}  Total: {total_sec:.2f}s")

    if args.json_report:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(
            json.dumps(
                {
                    "binary": args.binary,
                    "passed": len(results) - failed,
                    "failed": failed,
                    "total_duration_sec": total_sec,
                    "suites": results,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
