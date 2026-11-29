#!/usr/bin/env python3
"""Anti-bot scores on public demo / test pages (opt-in benchmark, not CI).

Only vendor demos, pages you control and non-commercial personal sites (low
volume) are used, and nothing is solved: the
suite records what the vendor decides for a browser that loads the page.

  cf_page_N             --url: a Cloudflare-fronted page (yours or a personal site; local runs
                        only; pass it on the command line, never commit it).
                        Results: pass / auto-cleared (non-interactive challenge) /
                        cleared-after-click (one human-like click on the checkbox,
                        what a visitor does) / challenge-not-cleared / blocked.
                        This is the discriminating test (stock headless: blocked).
  recaptcha_v3_google   Google's official reCAPTCHA v3 demo (siteverify score)
  recaptcha_v3_2captcha 2captcha reCAPTCHA v3 demo (score after "Check")
  recaptcha_ent_2captcha 2captcha reCAPTCHA v3 Enterprise demo (risk score)
                        reCAPTCHA demo scores are dominated by IP reputation and
                        request rate (stock headless scores alike): context only.

Turnstile demo pages are not used: they run Cloudflare's test sitekeys, which
force an interactive checkbox for every browser.

Setups (each run uses a fresh browser/profile):
  kuromium-persistent   kuromium.launch_persistent_context (regular profile)
  kuromium-incognito    kuromium.launch + new_context (Playwright incognito)
  stock                 Playwright's bundled Chromium, headless (negative control)
  cdp                   an already running real Chrome via --cdp (positive control)

usage: bench_antibot.py --binary <kuromium> [--runs 3] [--setups ...] [--targets ...]
                        [--proxy URL] [--cdp http://127.0.0.1:9333] [--json out.json]
Compare setups behind the same egress: reCAPTCHA scores depend on IP reputation.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
import kuromium  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SCORE = re.compile(r'"score"\s*:\s*([0-9.]+)')


def body(page: Any) -> str:
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''")
    except Exception:  # noqa: BLE001
        return ""


def wait_score(page: Any, timeout: float) -> float | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        m = SCORE.search(body(page))
        if m:
            return float(m.group(1))
        time.sleep(0.5)
    return None


def browse(page: Any) -> None:
    """A few seconds of ordinary reading: scroll down and back."""
    page.wait_for_timeout(1500)
    page.mouse.wheel(0, 300)
    page.wait_for_timeout(800)
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(1200)


def click_check(page: Any) -> bool:
    for sel in ("button:has-text('Check')", "button[type=submit]", "input[type=submit]"):
        loc = page.locator(sel).first
        try:
            if loc.is_visible(timeout=1500):
                loc.click()
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def t_recaptcha_v3_google(page: Any) -> dict[str, Any]:
    page.goto("https://recaptcha-demo.appspot.com/recaptcha-v3-request-scores.php",
              wait_until="domcontentloaded", timeout=30000)
    browse(page)
    for sel in ("button:has-text('Request')", "button:has-text('Try')", "button"):
        try:
            loc = page.locator(sel).first
            if loc.is_visible(timeout=1000) and not SCORE.search(body(page)):
                loc.click()
                break
        except Exception:  # noqa: BLE001
            continue
    return {"score": wait_score(page, 15)}


def t_recaptcha_2captcha(url: str) -> Callable[[Any], dict[str, Any]]:
    def run(page: Any) -> dict[str, Any]:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        browse(page)
        clicked = click_check(page)
        return {"clickedCheck": clicked, "score": wait_score(page, 15)}
    return run


CHALLENGE_TITLE = re.compile(r"just a moment|attention required|請稍候|请稍候|しばらくお待ちください|잠시만", re.I)


def on_challenge(page: Any) -> bool:
    """Still on Cloudflare's interstitial (title is empty right after load, so use its markers)."""
    try:
        if any("challenges.cloudflare.com" in f.url for f in page.frames):
            return True
        if page.evaluate("() => !!window._cf_chl_opt || !document.title"):
            return True
        return bool(CHALLENGE_TITLE.search(page.title()))
    except Exception:  # noqa: BLE001
        return True


def wait_cleared(page: Any, seconds: float) -> float | None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        if not on_challenge(page):
            return round(time.monotonic() - t0, 1)
        page.wait_for_timeout(500)
    return None


def click_turnstile(page: Any) -> bool:
    """One human-like click on the challenge checkbox, as a visitor would."""
    frame = next((f for f in page.frames if "challenges.cloudflare.com" in f.url), None)
    box = frame.frame_element().bounding_box() if frame else None
    if not box or box["width"] < 50:
        return False
    x, y = box["x"] + min(30, box["width"] * 0.1), box["y"] + box["height"] / 2
    page.wait_for_timeout(1500)
    page.mouse.move(box["x"] - 120, box["y"] + 160)
    page.mouse.move(x + 3, y - 2, steps=25)
    page.wait_for_timeout(250)
    page.mouse.click(x, y, delay=90)
    return True


def t_cf_page(url: str, click: bool) -> Callable[[Any], dict[str, Any]]:
    """A Cloudflare-fronted page from --url (never hard-code it here)."""
    def run(page: Any) -> dict[str, Any]:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        out: dict[str, Any] = {"status": resp.status if resp else None,
                               "cfMitigated": resp.headers.get("cf-mitigated") if resp else None}
        if out["status"] and out["status"] >= 400 and not out["cfMitigated"]:
            return {**out, "result": "blocked", "pass": False}
        auto = wait_cleared(page, 12)
        if auto is not None:
            return {**out, "result": "pass" if out["cfMitigated"] is None else "auto-cleared",
                    "seconds": auto, "pass": True}
        if not click:
            return {**out, "result": "challenge", "pass": False}
        clicked = click_turnstile(page)
        after = wait_cleared(page, 25) if clicked else None
        if after is not None:
            page.wait_for_load_state("domcontentloaded")
        clearance = any(c["name"] == "cf_clearance" for c in page.context.cookies())
        return {**out, "clicked": clicked,
                "result": "cleared-after-click" if after is not None and clearance else "challenge-not-cleared",
                "secondsAfterClick": after, "clearance": clearance, "finalTitle": page.title()[:40],
                "pass": after is not None and clearance}
    return run


TARGETS: dict[str, Callable[[Any], dict[str, Any]]] = {
    "recaptcha_v3_google": t_recaptcha_v3_google,
    "recaptcha_v3_2captcha": t_recaptcha_2captcha("https://2captcha.com/demo/recaptcha-v3"),
    "recaptcha_ent_2captcha": t_recaptcha_2captcha("https://2captcha.com/demo/recaptcha-v3-enterprise"),
}
SETUPS = ("kuromium-persistent", "kuromium-incognito", "stock", "cdp")


def open_setup(p: Any, name: str, args: argparse.Namespace, run: int, tmp: str):
    """Returns (page, close)."""
    if name == "kuromium-persistent":
        ctx = kuromium.launch_persistent_context(p, f"{tmp}/p{run}", executable_path=args.binary,
                                                 headless=True, seed=1000 + run, proxy=args.proxy,
                                                 geoip=True, humanize=not args.no_humanize)
        return (ctx.pages[0] if ctx.pages else ctx.new_page()), ctx.close
    if name == "kuromium-incognito":
        b = kuromium.launch(p, executable_path=args.binary, headless=True, seed=1000 + run,
                            proxy=args.proxy, geoip=True, humanize=not args.no_humanize)
        return b.new_context().new_page(), b.close
    if name == "stock":
        b = p.chromium.launch(headless=True, proxy={"server": args.proxy} if args.proxy else None)
        return b.new_page(), b.close
    b = p.chromium.connect_over_cdp(args.cdp)
    ctx = b.contexts[0] if b.contexts else b.new_context()
    ctx.clear_cookies()  # every run starts without clearance cookies
    page = ctx.new_page()
    return page, page.close


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [r["score"] for r in results if isinstance(r.get("score"), float)]
    out: dict[str, Any] = {"n": len(results), "errors": sum(1 for r in results if "error" in r)}
    if scores or any("score" in r for r in results):
        out["scores"] = scores
        out["median"] = statistics.median(scores) if scores else None
    if any("pass" in r for r in results):
        out["passRate"] = f"{sum(1 for r in results if r.get('pass'))}/{len(results)}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--binary")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--setups", nargs="+", choices=SETUPS, default=["kuromium-persistent", "kuromium-incognito", "stock"])
    ap.add_argument("--targets", nargs="*", choices=list(TARGETS), default=list(TARGETS))
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--cdp", default=None, help="CDP URL of a real Chrome (setup 'cdp')")
    ap.add_argument("--url", action="append", default=[],
                    help="Cloudflare-fronted page: yours or a non-commercial personal site (repeatable; local runs only)")
    ap.add_argument("--no-click", action="store_true",
                    help="Do not click an interactive challenge checkbox (default: one human-like click)")
    ap.add_argument("--no-humanize", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    for i, u in enumerate(args.url):
        TARGETS[f"cf_page_{i}"] = t_cf_page(u, click=not args.no_click)
        args.targets.append(f"cf_page_{i}")
    if any(s.startswith("kuromium") for s in args.setups) and not args.binary:
        ap.error("--binary is required for kuromium setups")
    if "cdp" in args.setups and not args.cdp:
        ap.error("--cdp is required for the cdp setup")

    raw: dict[str, dict[str, list[dict[str, Any]]]] = {}
    with sync_playwright() as p, tempfile.TemporaryDirectory(prefix="kuromium-antibot-") as tmp:
        for setup in args.setups:
            for run in range(args.runs):
                try:
                    page, close = open_setup(p, setup, args, run, tmp)
                except Exception as e:  # noqa: BLE001
                    for t in args.targets:
                        raw.setdefault(setup, {}).setdefault(t, []).append({"error": f"launch: {e}"[:200]})
                    continue
                for t in args.targets:
                    try:
                        r = TARGETS[t](page)
                    except Exception as e:  # noqa: BLE001
                        r = {"error": str(e).splitlines()[0][:200]}
                    raw.setdefault(setup, {}).setdefault(t, []).append(r)
                    print(f"{setup:20} run{run} {t:24} {r}", flush=True)
                close()
    summary = {s: {t: summarize(v) for t, v in ts.items()} for s, ts in raw.items()}
    print(json.dumps(summary, indent=1))
    if args.json:
        args.json.write_text(json.dumps({"summary": summary, "raw": raw}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
