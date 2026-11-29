#!/usr/bin/env python3
"""Verify BrowserForge joint-distribution persona sampling & C++ memfd ingestion."""

from __future__ import annotations

import argparse
import http.server
import os
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
from kuromium import generate_browserforge_persona, launch  # noqa: E402


class _BfHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"<!doctype html><html><body>BF Test</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("KUROMIUM_BINARY"))
    args = ap.parse_args()

    print("=== Sampling 15 BrowserForge Personas (Consistency Check) ===")
    gpus: set[str] = set()
    screens: set[tuple[int, int]] = set()
    for i in range(15):
        prof = generate_browserforge_persona(os_name="windows", seed=10000 + i)
        assert prof.os == "Windows"
        assert prof.deviceMemory in (2, 4, 8), f"Invalid Chrome deviceMemory: {prof.deviceMemory}"
        assert prof.screenWidth >= 1280 and prof.screenHeight >= 720
        assert "swiftshader" not in prof.webglRenderer.lower()
        assert "basic render" not in prof.webglRenderer.lower()
        assert prof.scrollbarWidth == 17
        gpus.add(prof.webglRenderer)
        screens.add((prof.screenWidth, prof.screenHeight))
    print(f"  15 samples -> {len(gpus)} distinct GPUs, {len(screens)} distinct screens")

    print("=== End-to-End BrowserForge -> Kuromium C++ memfd Launch Check ===")
    prof = generate_browserforge_persona(
        os_name="windows",
        seed=777123,
        timezone="America/Chicago",
        languages="en-US,en",
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _BfHandler)
    bf_url = f"http://localhost:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
      with sync_playwright() as p:
        browser = launch(
            p,
            executable_path=args.binary,
            headless=True,
            persona=prof,
        )
        page = browser.new_page()
        page.goto(bf_url, wait_until="load")
        obs = page.evaluate(
            """() => {
                const gl = document.createElement('canvas').getContext('webgl2');
                const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                return {
                    vendor: gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL),
                    renderer: gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL),
                    sw: screen.width, sh: screen.height,
                    ah: screen.availHeight,
                    dpr: window.devicePixelRatio,
                    hc: navigator.hardwareConcurrency,
                    dm: navigator.deviceMemory,
                    tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                    wd: navigator.webdriver,
                };
            }"""
        )
        print("  Observed:", obs)
        assert obs["renderer"] == prof.webglRenderer
        assert obs["vendor"] == prof.webglVendor
        assert obs["sw"] == prof.screenWidth and obs["sh"] == prof.screenHeight
        assert obs["ah"] == prof.availHeight
        assert abs(obs["dpr"] - prof.devicePixelRatio) < 1e-4
        assert obs["hc"] == prof.hardwareConcurrency
        assert obs["dm"] == prof.deviceMemory
        assert obs["tz"] == "America/Chicago"
        assert obs["wd"] is False
        browser.close()
    finally:
        server.shutdown()

    print("\nALL BROWSERFORGE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
