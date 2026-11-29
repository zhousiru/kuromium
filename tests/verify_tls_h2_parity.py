#!/usr/bin/env python3
"""Verify Kuromium TLS JA3/JA4, Akamai HTTP/2, and HTTP Header Parity."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
from kuromium import launch  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("KUROMIUM_BINARY"))
    ap.add_argument("--proxy", default=None)
    args = ap.parse_args()

    with sync_playwright() as p:
        browser = launch(
            p,
            executable_path=args.binary,
            headless=True,
            proxy=args.proxy,
            seed=314159,
            languages="ja-JP,ja,en-US,en",
            timezone="Asia/Tokyo",
        )
        page = browser.new_page()
        page.goto("https://tls.peet.ws/api/all", wait_until="domcontentloaded", timeout=30000)
        data = json.loads(page.locator("body").inner_text())
        tls = data.get("tls") or {}
        h2 = data.get("http2") or {}
        headers = {k.lower(): v for k, v in (data.get("http_version_headers") or {}).items()}
        # Fallback: parse sent_frames HEADERS from http2
        raw_hdrs: dict[str, str] = {}
        for frame in h2.get("sent_frames") or []:
            if frame.get("frame_type") == "HEADERS":
                for h in frame.get("headers") or []:
                    if ":" in h and not h.startswith(":"):
                        k, _, v = h.partition(":")
                        raw_hdrs[k.strip().lower()] = v.strip()

        print("  http_version:", data.get("http_version"))
        print("  ja3_hash:    ", tls.get("ja3_hash"))
        print("  ja4:         ", tls.get("ja4"))
        print("  akamai_hash: ", h2.get("akamai_fingerprint_hash"))
        print("  user-agent:  ", raw_hdrs.get("user-agent"))
        print("  accept-lang: ", raw_hdrs.get("accept-language"))
        print("  sec-ch-ua:   ", raw_hdrs.get("sec-ch-ua"))

        assert data.get("http_version") == "h2", f"Expected h2, got {data.get('http_version')}"
        assert tls.get("ja4", "").startswith("t13d"), f"Unexpected JA4: {tls.get('ja4')}"
        assert h2.get("akamai_fingerprint_hash"), "Missing Akamai H2 fingerprint"
        assert "HeadlessChrome" not in raw_hdrs.get("user-agent", "")
        assert "Google Chrome" in raw_hdrs.get("sec-ch-ua", "")
        assert raw_hdrs.get("accept-language", "").startswith("ja-JP"), (
            f"HTTP Accept-Language mismatch: {raw_hdrs.get('accept-language')}"
        )
        assert "proxy-connection" not in raw_hdrs, "Leaked Proxy-Connection header!"
        browser.close()
    print("\nTLS / HTTP2 / HEADER PARITY PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
