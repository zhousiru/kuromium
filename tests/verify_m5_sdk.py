#!/usr/bin/env python3
"""Milestone 5 end-to-end verification: CDP Kuromium.*, Per-BrowserContext isolation,
fresh-context setPersona, C++ Humanizer kinematics, persistent .kuromium-seed, and Python SDK."""

from __future__ import annotations

import argparse
import http.server
import json
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

import kuromium


class _InteractiveHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>Kuromium M5 Interactive</title></head>
<body style="height:2400px;margin:0;padding:40px;">
  <button id="btn" style="position:absolute;left:320px;top:240px;width:140px;height:44px;">Click Me</button>
  <input id="inp" type="text" value="old text" style="position:absolute;left:120px;top:360px;width:240px;height:32px;" />
  <script>
    window.__moves = [];
    window.__clicked = false;
    window.__scrolls = 0;
    window.addEventListener('mousemove', (e) => {
      window.__moves.push({ x: e.clientX, y: e.clientY, t: e.timeStamp, trusted: e.isTrusted });
    });
    window.addEventListener('wheel', () => { window.__scrolls += 1; });
    document.getElementById('btn').addEventListener('click', (e) => {
      window.__clicked = e.isTrusted;
    });
  </script>
</body>
</html>"""
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _canvas_sig(page) -> str:
    return page.evaluate(
        """() => {
          const c = document.createElement('canvas');
          c.width = 100; c.height = 32;
          const ctx = c.getContext('2d');
          const g = ctx.createLinearGradient(0, 0, 100, 32);
          g.addColorStop(0, '#336699');
          g.addColorStop(1, '#cc9933');
          ctx.fillStyle = g;
          ctx.fillRect(0, 0, 100, 32);
          ctx.fillStyle = '#111';
          ctx.font = '14px Arial';
          ctx.fillText('M5 Seed!', 6, 20);
          return c.toDataURL('image/png').slice(-32);
        }"""
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True)
    args = parser.parse_args()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _InteractiveHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"

    report: dict[str, object] = {}
    failures: list[str] = []

    try:
        with sync_playwright() as p:
            # 1. one browser, two BrowserContexts with independent
            #    personas set BEFORE their first navigation (root variables only).
            browser = kuromium.launch(p, executable_path=args.binary, seed=123456789)
            ctx_a = browser.new_context()
            ctx_b = browser.new_context()
            page_a = ctx_a.new_page()
            page_b = ctx_b.new_page()
            cdp_a = ctx_a.new_cdp_session(page_a)
            cdp_b = ctx_b.new_cdp_session(page_b)
            initial_a = kuromium.get_persona(cdp_a)
            updated_b = kuromium.set_persona(cdp_b, seed="987654321", languages="ja-JP,ja")
            page_a.goto(url, wait_until="domcontentloaded")
            page_b.goto(url, wait_until="domcontentloaded")
            info = "() => ({ lang: navigator.language, renderer: (() => { const g = document.createElement('canvas').getContext('webgl'); return g.getParameter(g.getExtension('WEBGL_debug_renderer_info').UNMASKED_RENDERER_WEBGL); })() })"
            obs_a = page_a.evaluate(info)
            obs_b = page_b.evaluate(info)
            report["contextIsolation"] = {"contextA": obs_a, "contextB": obs_b,
                                          "seedA": initial_a.get("seed"), "seedB": updated_b.get("seed")}
            if obs_a["lang"] != "en-US" or obs_b["lang"] != "ja-JP" or obs_b["renderer"] != updated_b.get("webglRenderer"):
                failures.append(f"Per-BrowserContext persona isolation failed: A={obs_a} B={obs_b}")

            # 2. Persona is fixed once the context navigated; onRestore is gone.
            try:
                kuromium.set_persona(cdp_a, seed="42")
                failures.append("Kuromium.setPersona after navigation must be rejected")
            except Exception as e:  # noqa: BLE001
                report["fixedAfterNavigation"] = str(e)[:120]
            try:
                cdp_a.send("Kuromium.onRestore", {})
                failures.append("Kuromium.onRestore must be rejected (removed)")
            except Exception as e:  # noqa: BLE001
                if "removed" not in str(e):
                    failures.append(f"Kuromium.onRestore error should say it was removed: {e}")
            try:
                kuromium.set_persona(cdp_a, hardwareConcurrency=8)
                failures.append("Derived key override must be rejected")
            except ValueError:
                pass

            # 3. C++ Humanizer CDP planners + Isolated-World SyncHumanEngine via Python SDK
            traj = cdp_a.send(
                "Kuromium.humanTrajectory",
                {"fromX": 20.0, "fromY": 20.0, "toX": 320.0, "toY": 240.0, "seed": 42},
            )
            type_plan = cdp_a.send(
                "Kuromium.humanTypePlan",
                {"text": "hello kuromium", "seed": 42},
            )
            scroll_plan = cdp_a.send(
                "Kuromium.humanScrollPlan",
                {"deltaY": 320.0, "seed": 42},
            )
            if (
                len(traj.get("points") or []) < 8
                or len(type_plan.get("steps") or []) != len("hello kuromium")
                or len(scroll_plan.get("steps") or []) < 3
            ):
                failures.append(
                    f"C++ Humanizer CDP planners returned unexpected output: "
                    f"traj={len(traj.get('points') or [])}, type={len(type_plan.get('steps') or [])}, "
                    f"scroll={len(scroll_plan.get('steps') or [])}"
                )

            engine = kuromium.patch_page(page_a, preset="fast")
            page_a.click("#btn")
            page_a.fill("#inp", "hello kuromium")
            engine.scroll_by(0.0, 320.0)

            interaction = page_a.evaluate(
                """() => ({
                  clickedTrusted: window.__clicked,
                  moveCount: window.__moves.length,
                  allMovesTrusted: window.__moves.every(m => m.trusted),
                  inputValue: document.getElementById('inp').value,
                  scrollEvents: window.__scrolls,
                  scrollY: window.scrollY,
                })"""
            )
            report["humanize"] = interaction
            if not interaction["clickedTrusted"]:
                failures.append("Humanized click did not produce trusted click event")
            if interaction["moveCount"] < 8 or not interaction["allMovesTrusted"]:
                failures.append(f"Humanized mouse trajectory too short or untrusted: {interaction!r}")
            if interaction["inputValue"] != "hello kuromium":
                failures.append(f"Humanized typing value mismatch: {interaction['inputValue']!r}")
            if interaction["scrollEvents"] < 3:
                failures.append(f"Humanized scroll did not emit inertial wheel steps: {interaction!r}")

            browser.close()

            # 4. Persistent profile .kuromium-seed across two separate browser launches
            with tempfile.TemporaryDirectory(prefix="kuromium-profile-") as tmpdir:
                c1 = kuromium.launch_persistent_context(p, tmpdir, executable_path=args.binary)
                p1 = c1.pages[0] if c1.pages else c1.new_page()
                p1.goto(url, wait_until="domcontentloaded")
                sig1 = _canvas_sig(p1)
                c1.close()

                seed_file = Path(tmpdir) / ".kuromium-seed"
                seed_exists = seed_file.is_file()

                c2 = kuromium.launch_persistent_context(p, tmpdir, executable_path=args.binary)
                p2 = c2.pages[0] if c2.pages else c2.new_page()
                p2.goto(url, wait_until="domcontentloaded")
                sig2 = _canvas_sig(p2)
                c2.close()

                report["persistentProfile"] = {
                    "seedFileCreated": seed_exists,
                    "sig1": sig1,
                    "sig2": sig2,
                    "stableAcrossRestart": sig1 == sig2,
                }
                if not (seed_exists and sig1 == sig2):
                    failures.append(f"Persistent profile .kuromium-seed failed: {report['persistentProfile']!r}")

            # 5. Fortress-style raw CDP server (KuromiumServer + connect_over_cdp)
            with kuromium.KuromiumServer(executable_path=args.binary, seed=555666) as srv:
                raw_browser = p.chromium.connect_over_cdp(srv.cdp_url)
                raw_ctx = raw_browser.contexts[0] if raw_browser.contexts else raw_browser.new_context()
                raw_page = raw_ctx.new_page()
                raw_page.goto(url, wait_until="domcontentloaded")
                raw_wd = raw_page.evaluate("() => ({ wd: navigator.webdriver, plat: navigator.platform })")
                raw_browser.close()
                report["rawCdpServer"] = raw_wd
                if raw_wd.get("wd") is not False or raw_wd.get("plat") != "Win32":
                    failures.append(f"KuromiumServer raw CDP check failed: {raw_wd!r}")
    finally:
        server.shutdown()

    print(json.dumps(report, indent=2, ensure_ascii=False))
    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1

    print("PASS: All Milestone 5 SDK, Per-Context Isolation, fixed-after-navigation, and Humanizer assertions passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
