#!/usr/bin/env python3
"""Verify Isolated-World transparent humanization (zero main-world JS leaks & cross-iframe)."""

from __future__ import annotations

import argparse
import asyncio
import http.server
import os
import sys
import threading
from pathlib import Path

from playwright.async_api import async_playwright
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
from kuromium import launch, launch_async  # noqa: E402


class _HumanizeHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = _html_harness().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _html_harness() -> str:
    return """<!doctype html><html><head><style>
    body { margin: 0; font-family: Arial, sans-serif; }
    #box { margin: 40px; }
    #btn { width: 140px; height: 44px; font-size: 16px; }
    #inp { width: 240px; height: 32px; margin-top: 16px; display: block; }
    #spacer { height: 1400px; }
    #far_btn { width: 160px; height: 44px; margin: 20px; }
    iframe { width: 320px; height: 120px; border: 2px solid #888; margin: 20px; }
    </style></head><body>
    <div id="box">
      <button id="btn">Submit Action</button>
      <input id="inp" type="text" value="old value" />
      <iframe id="child" name="childframe" srcdoc="
        <html><body style='margin:0;padding:16px'>
          <button id='inner_btn' style='width:120px;height:40px' onclick='window.parent.__innerClicks++'>Inner</button>
        </body></html>
      "></iframe>
    </div>
    <div id="spacer"></div>
    <button id="far_btn">Far Button</button>
    <script>
      window.__evalLeaks = [];
      window.__innerClicks = 0;
      window.__btnClicks = 0;
      window.__farClicks = 0;
      window.__moves = [];
      window.__keyDowns = [];
      window.__trustedAll = true;
      window.__maxScrollY = 0;
      window.addEventListener('scroll', () => {
        if (window.scrollY > window.__maxScrollY) window.__maxScrollY = window.scrollY;
      });

      // Honeypot: monkey-patch main-world document.querySelector (CloakBrowser #110 test!)
      const origQS = Document.prototype.querySelector;
      Document.prototype.querySelector = function(sel) {
        window.__evalLeaks.push(sel);
        return origQS.call(this, sel);
      };

      window.addEventListener('pointermove', e => {
        if (!e.isTrusted) window.__trustedAll = false;
        window.__moves.push({ x: e.clientX, y: e.clientY, t: e.timeStamp, coal: e.getCoalescedEvents().length });
      });
      document.getElementById('btn').addEventListener('click', e => {
        if (!e.isTrusted) window.__trustedAll = false;
        window.__btnClicks++;
      });
      document.getElementById('far_btn').addEventListener('click', e => {
        if (!e.isTrusted) window.__trustedAll = false;
        window.__farClicks++;
      });
      document.getElementById('inp').addEventListener('keydown', e => {
        if (!e.isTrusted) window.__trustedAll = false;
        window.__keyDowns.push(e.key);
      });
    </script>
    </body></html>"""


def verify_sync(binary: str | None, url: str) -> None:
    print("=== Sync Isolated-World Transparent Humanize Test ===")
    with sync_playwright() as p:
        browser = launch(
            p,
            executable_path=binary,
            headless=True,
            seed=555111,
            humanize=True,
            human_preset="fast",
        )
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(url, wait_until="load")
        page.wait_for_timeout(100)

        # Transparent page.click, locator.fill, and wheel-scroll-into-view click!
        page.click("#btn")
        page.locator("#inp").fill("Hello Kuromium!")
        page.click("#far_btn")

        # Cross-iframe click via engine
        child = page.frame(name="childframe")
        assert child is not None
        page._kuromium_human_engine.click("#inner_btn", frame=child)

        res = page.evaluate(
            """() => ({
                leaks: window.__evalLeaks,
                btnClicks: window.__btnClicks,
                farClicks: window.__farClicks,
                innerClicks: window.__innerClicks,
                inputVal: document.getElementById('inp').value,
                moveCount: window.__moves.length,
                allCoalesced: window.__moves.every(m => m.coal >= 1),
                trustedAll: window.__trustedAll,
                keyCount: window.__keyDowns.length,
                scrollY: window.scrollY,
                maxScrollY: window.__maxScrollY,
            })"""
        )
        print("  Sync result:", res)
        assert res["leaks"] == [], f"Main-world querySelector trap triggered! leaks={res['leaks']}"
        assert res["btnClicks"] == 1
        assert res["farClicks"] == 1
        assert res["innerClicks"] == 1
        assert res["inputVal"] == "Hello Kuromium!"
        assert res["moveCount"] >= 20
        assert res["allCoalesced"] is True
        assert res["trustedAll"] is True
        assert res["maxScrollY"] > 400
        browser.close()
    print("  [PASS] Sync Isolated-World Humanize")


async def verify_async(binary: str | None, url: str) -> None:
    print("=== Async Isolated-World Transparent Humanize Test ===")
    async with async_playwright() as p:
        browser = await launch_async(
            p,
            executable_path=binary,
            headless=True,
            seed=555222,
            humanize=True,
            human_preset="fast",
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        await page.goto(url, wait_until="load")
        await page.wait_for_timeout(100)
        await page.click("#btn")
        await page.locator("#inp").fill("Async Works")
        res = await page.evaluate(
            """() => ({
                leaks: window.__evalLeaks,
                btnClicks: window.__btnClicks,
                inputVal: document.getElementById('inp').value,
                trustedAll: window.__trustedAll,
            })"""
        )
        print("  Async result:", res)
        assert res["leaks"] == []
        assert res["btnClicks"] == 1
        assert res["inputVal"] == "Async Works"
        assert res["trustedAll"] is True
        await browser.close()
    print("  [PASS] Async Isolated-World Humanize")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("KUROMIUM_BINARY"))
    args = ap.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _HumanizeHandler)
    url = f"http://localhost:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        verify_sync(args.binary, url)
        asyncio.run(verify_async(args.binary, url))
    finally:
        server.shutdown()
    print("\nALL HUMANIZE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
