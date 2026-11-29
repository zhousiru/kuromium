#!/usr/bin/env python3
"""Read-only diagnostic benchmark against public browser fingerprint & bot-detector sites.

Does NOT click, solve, or bypass any CAPTCHA/Turnstile/anti-bot challenge;
only loads diagnostic pages passively and extracts reported signals for auditing.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import traceback
from typing import Any

from playwright.sync_api import sync_playwright

import kuromium


def probe_sannysoft(page: Any) -> dict[str, Any]:
    page.goto("https://bot.sannysoft.com/", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(2000)
    return page.evaluate(
        """() => {
          const rows = [];
          for (const tr of document.querySelectorAll('table tr')) {
            const tds = tr.querySelectorAll('td');
            if (tds.length >= 2) {
              const name = tds[0].innerText.trim();
              const val = tds[1].innerText.trim().slice(0, 120);
              const cls = tds[1].className || '';
              rows.push({ name, val, cls });
            }
          }
          const failed = rows.filter(r => r.cls.includes('failed'));
          const warned = rows.filter(r => r.cls.includes('warn'));
          return { total: rows.length, failed, warned, sample: rows.slice(0, 25) };
        }"""
    )


def probe_rebrowser(page: Any) -> dict[str, Any]:
    page.goto("https://bot-detector.rebrowser.net/", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(3000)
    return page.evaluate(
        """() => {
          const rows = [];
          for (const tr of document.querySelectorAll('table tr')) {
            const cells = Array.from(tr.querySelectorAll('td,th')).map(c => c.innerText.trim());
            if (cells.length >= 2) rows.push(cells);
          }
          const text = document.body ? document.body.innerText : '';
          const checks = text.split('\\n').filter(l => /^(🟢|🔴|🟡|⚪)/u.test(l)).map(l => l.split('\\t')[0]);
          return { title: document.title, rows, checks, bodySnippet: text.slice(0, 2500) };
        }"""
    )


def probe_creepjs(page: Any) -> dict[str, Any]:
    page.goto("https://abrahamjuliot.github.io/creepjs/", wait_until="domcontentloaded", timeout=30000)
    # CreepJS runs async JS fingerprint probes client-side; wait up to 12s for rendering.
    page.wait_for_timeout(12000)
    return page.evaluate(
        """() => {
          const text = document.body ? document.body.innerText : '';
          const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
          const interesting = lines.filter(l =>
            /trust|lie|stealth|headless|like headless|crowd|fp id|webgl|gpu|canvas|audio|font|timezone|screen|worker|system|platform|webrtc/i.test(l)
          );
          return {
            title: document.title,
            lineCount: lines.length,
            summaryLines: interesting.slice(0, 50),
            topLines: lines.slice(0, 30),
          };
        }"""
    )


def probe_browserscan(page: Any) -> dict[str, Any]:
    page.goto("https://www.browserscan.net/", wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(11000)
    return page.evaluate(
        """() => {
          const text = document.body ? document.body.innerText : '';
          const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
          const key = lines.slice(0, 120).filter(l =>
            /%|mismatch|tamper|exception|authenticity|bot detection|^-/i.test(l)
          );
          // Each deduction is shown as "-N%" followed by its reason.
          const deductions = [];
          lines.forEach((l, i) => { if (/^-\\d+%$/.test(l)) deductions.push(l + ' ' + (lines[i + 1] || '') + ' ' + (lines[i - 1] || '')); });
          return { title: document.title, url: location.href, keyLines: key.slice(0, 25), deductions };
        }"""
    )


def probe_tls_peet(page: Any) -> dict[str, Any]:
    page.goto("https://tls.peet.ws/api/all", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(1500)
    raw = page.evaluate("() => document.body ? document.body.innerText : ''")
    try:
        data = json.loads(raw)
        return {
            "http_version": data.get("http_version"),
            "ja3_hash": (data.get("tls") or {}).get("ja3_hash"),
            "ja4": (data.get("tls") or {}).get("ja4"),
            "peetprint_hash": (data.get("tls") or {}).get("peetprint_hash"),
            "akamai_fingerprint": (data.get("http2") or {}).get("akamai_fingerprint"),
            "akamai_hash": (data.get("http2") or {}).get("akamai_fingerprint_hash"),
            "headers": (data.get("http2") or {}).get("sent_frames", [{}])[0].get("headers") if (data.get("http2") or {}).get("sent_frames") else None,
        }
    except Exception:
        return {"raw": raw[:800]}


def probe_browserleaks_webrtc(page: Any) -> dict[str, Any]:
    page.goto("https://browserleaks.com/webrtc", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(5000)
    return page.evaluate(
        """() => {
          const text = document.body ? document.body.innerText : '';
          const lines = text.split('\\n').map(l => l.trim()).filter(Boolean);
          return { title: document.title, lines: lines.slice(0, 45) };
        }"""
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default=None)
    parser.add_argument("--proxy", default=None)
    parser.add_argument("--geoip", dest="geoip", action="store_true", default=None)
    parser.add_argument("--no-geoip", dest="geoip", action="store_false")
    parser.add_argument("--seed", type=int, default=77889911)
    parser.add_argument("--noise-mode", default="deterministic", choices=["deterministic", "off"])
    parser.add_argument("--gpu-mode", default="swiftshader", choices=["swiftshader", "hardware", "auto"])
    parser.add_argument("--headless", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()

    # Default geoip=True when a proxy is specified so timezone/language/WebRTC stay coherent.
    # geoip aligns the persona time zone/languages with the egress, as deployed.
    use_geoip = True if args.geoip is None else args.geoip

    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="kuromium-bench-") as user_data_dir:
        with sync_playwright() as p:
            context = kuromium.launch_persistent_context(
                p,
                user_data_dir,
                executable_path=args.binary,
                seed=args.seed,
                proxy=args.proxy,
                geoip=use_geoip,
                noise_mode=args.noise_mode,
                gpu_mode=args.gpu_mode,
                headless=args.headless,
            )
            page = context.pages[0] if context.pages else context.new_page()

            # Also record active persona from C++ engine
            cdp = context.new_cdp_session(page)
            out["activePersona"] = kuromium.get_persona(cdp)

            probes = [
                ("sannysoft", probe_sannysoft),
                ("rebrowser", probe_rebrowser),
                ("tls_peet", probe_tls_peet),
                ("browserleaks_webrtc", probe_browserleaks_webrtc),
                ("browserscan", probe_browserscan),
                ("creepjs", probe_creepjs),
            ]
            for name, fn in probes:
                try:
                    out[name] = fn(page)
                except Exception as exc:
                    out[name] = {"error": str(exc), "trace": traceback.format_exc()[-500:]}

            context.close()

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
