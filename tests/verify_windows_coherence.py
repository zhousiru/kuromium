#!/usr/bin/env python3
"""Windows unified-device-model suite (ci/invariants.yml entries).

Runs fully offline against loopback HTTP. Usage:
    python3 tests/verify_windows_coherence.py --binary /path/to/kuromium
"""
from __future__ import annotations

import argparse
import http.server
import json
import platform
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sdk" / "python"))
import kuromium  # noqa: E402

PAGE = (b"<!doctype html><html><head><meta charset=utf-8><title>w</title></head><body>"
        b"<button id=b>Button</button><div style='height:3000px'></div></body></html>")


ACCEPT_LANGUAGE: list[str] = []


class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ACCEPT_LANGUAGE.append(self.headers.get("Accept-Language", ""))
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def catalog_entries() -> list[dict]:
    """Parse the generated device catalog (single source shared with C++)."""
    inc = (REPO / "src_overlay/components/kuromium/device_catalog.inc").read_text()
    rows = []
    for m in re.finditer(r'\{"([^"]*)", "((?:[^"\\]|\\.)*)", GpuVendor::k(\w+), 0x[0-9a-f]+, "([^"]*)", (true|false), '
                         r'(true|false), (\d+), (\d+), (\d+), ([\d.]+)f, (\d+)u, ([\d.]+)f\}', inc):
        rows.append({"renderer": m.group(2), "vendor": m.group(3), "arch": m.group(4),
                     "integrated": m.group(5) == "true", "dpr": float(m.group(10)),
                     "cores": int(m.group(11)), "mem": float(m.group(12))})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True)
    args = ap.parse_args()
    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            failures.append(msg)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/w"
    entries = catalog_entries()
    check(len(entries) >= 100, f"device catalog parsed ({len(entries)} Windows entries)")

    def persona_of(page) -> dict:
        return page.context.new_cdp_session(page).send("Kuromium.getPersona", {})

    with sync_playwright() as p:
        launch = lambda **kw: kuromium.launch(p, executable_path=args.binary, headless=True,
                                              os_name="windows", **kw)

        # --- single_source / device-memory-chromium-rule --------------------
        b = launch(seed=111)
        pg = b.new_page()
        pg.goto(url)
        per = persona_of(pg)
        obs = pg.evaluate("""async () => {
            const gl = document.createElement('canvas').getContext('webgl');
            const d = gl.getExtension('WEBGL_debug_renderer_info');
            const a = navigator.gpu ? await navigator.gpu.requestAdapter() : null;
            return { mem: navigator.deviceMemory, hc: navigator.hardwareConcurrency,
                     renderer: gl.getParameter(d.UNMASKED_RENDERER_WEBGL),
                     arch: a ? a.info.architecture : null, ua: navigator.userAgent,
                     pv: (await navigator.userAgentData.getHighEntropyValues(['platformVersion'])).platformVersion };
        }""")
        check(obs["mem"] in (2, 4, 8, 16, 32) and obs["mem"] == per["deviceMemory"],
              f"deviceMemory Chromium bucket and == persona ({obs['mem']} / {per['deviceMemory']})")
        check(obs["hc"] == per["hardwareConcurrency"], "hardwareConcurrency == persona")
        check(obs["renderer"] == per["webglRenderer"] and any(e["renderer"] == obs["renderer"] for e in entries),
              "WebGL renderer == persona == catalog entry")
        check(obs["arch"] in (None, per["webgpuArchitecture"]), f"WebGPU architecture == persona ({obs['arch']})")
        check(obs["pv"] == "19.0.0" and "Chrome/158." in obs["ua"], f"UA-CH platformVersion 19.0.0 / Chrome 158 ({obs['pv']})")
        cdp = pg.context.new_cdp_session(pg)
        try:
            cdp.send("Kuromium.setPersona", {"webglRenderer": "ANGLE (fake)"})
            check(False, "derived key override rejected by browser")
        except PlaywrightError as e:
            check("root variables" in str(e) or "first navigation" in str(e), f"derived key override rejected by browser ({str(e)[:60]})")
        b.close()

        # --- stable_per_seed --------------------------------------------------
        snaps = []
        for _ in range(3):
            b = launch(seed=424242)
            pg = b.new_page()
            snaps.append(persona_of(pg))
            b.close()
        check(snaps[0] == snaps[1] == snaps[2], "same seed -> identical persona x3")
        with tempfile.TemporaryDirectory() as prof:
            got = []
            for _ in range(2):
                ctx = kuromium.launch_persistent_context(p, prof, executable_path=args.binary,
                                                         headless=True, os_name="windows")
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                got.append(persona_of(pg))
                ctx.close()
            check(got[0] == got[1] and (Path(prof) / ".kuromium-persona.json").is_file(),
                  "persistent profile keeps persona across restarts (.kuromium-persona.json)")

        # --- immutable_after_navigation ---------------------------------------
        b = launch(seed=222)
        ctx = b.new_context()
        pg = ctx.new_page()
        cdp = ctx.new_cdp_session(pg)
        ok = True
        try:
            cdp.send("Kuromium.setPersona", {"languages": "ja-JP,ja"})
        except PlaywrightError:
            ok = False
        pg.goto(url)
        lang = pg.evaluate("navigator.language")
        check(ok and lang == "ja-JP", f"setPersona before first navigation applies ({lang})")
        try:
            cdp.send("Kuromium.setPersona", {"languages": "de-DE,de"})
            check(False, "setPersona after navigation rejected")
        except PlaywrightError as e:
            check("first navigation" in str(e), "setPersona after navigation rejected")
        # Sticky: closing the navigated tab / going back to about:blank keeps it fixed.
        ctx2 = b.new_context()
        p1 = ctx2.new_page()
        p1.goto(url)
        p1.goto("about:blank")
        p2 = ctx2.new_page()
        p1.close()
        cdp2 = ctx2.new_cdp_session(p2)
        try:
            cdp2.send("Kuromium.setPersona", {"languages": "de-DE,de"})
            check(False, "fixed persona survives closing the navigated tab")
        except PlaywrightError as e:
            check("first navigation" in str(e), "fixed persona survives closing the navigated tab / about:blank")
        try:
            cdp2.send("Kuromium.onRestore", {})
            check(False, "Kuromium.onRestore removed")
        except PlaywrightError as e:
            check("removed" in str(e), "Kuromium.onRestore removed (error points to a new context)")
        b.close()

        # --- swiftshader_filter / host_arch -----------------------------------
        nv = next((i for i, e in enumerate(entries) if e["vendor"] == "Nvidia" and e["dpr"] == 1.0), None)
        b = launch(seed=444)
        ctx = b.new_context()
        pg = ctx.new_page()
        cdp = ctx.new_cdp_session(pg)
        try:
            cdp.send("Kuromium.setPersona", {"catalogIndex": nv})
            check(False, "CPU rendering rejects a discrete-GPU catalogIndex")
        except PlaywrightError as e:
            check("Intel iGPU" in str(e), "CPU rendering rejects a discrete-GPU catalogIndex")
        hw = cdp.send("Kuromium.setPersona", {"hardwareGpuMode": True, "catalogIndex": nv})
        sw = cdp.send("Kuromium.setPersona", {"hardwareGpuMode": False})
        check("NVIDIA" in hw["webglRenderer"] and "Intel" in sw["webglRenderer"],
              f"hardwareGpuMode off re-samples an Intel iGPU ({hw['webglRenderer'][:30]}… -> {sw['webglRenderer'][:30]}…)")
        if platform.machine() in ("x86_64", "AMD64"):
            try:
                cdp.send("Kuromium.setPersona", {"os": "macos"})
                check(False, "macOS persona rejected on an x86_64 host")
            except PlaywrightError as e:
                check("arm64" in str(e), "macOS persona rejected on an x86_64 host (Apple Silicon is arm)")
            try:
                kuromium.launch(p, executable_path=args.binary, headless=True, os_name="macos")
                check(False, "SDK rejects os_name=macos on x86_64")
            except ValueError:
                check(True, "SDK rejects os_name=macos on x86_64")
        b.close()

        # --- gpu_surface (WebGL ANGLE D3D11 rules + WebGPU Windows surface) ----
        for label, roots in (("default", None), ("nvidia", {"hardwareGpuMode": True, "catalogIndex": nv})):
            if roots and nv is None:
                continue
            b = launch(seed=333)
            ctx = b.new_context()
            pg = ctx.new_page()
            if roots:
                ctx.new_cdp_session(pg).send("Kuromium.setPersona", roots)
            pg.goto(url)
            per = persona_of(pg)
            g = pg.evaluate("""async () => {
                const gl = document.createElement('canvas').getContext('webgl2');
                const r = { vuv: gl.getParameter(gl.MAX_VERTEX_UNIFORM_VECTORS), samples: gl.getParameter(gl.MAX_SAMPLES),
                            tfi: gl.getParameter(gl.MAX_TRANSFORM_FEEDBACK_INTERLEAVED_COMPONENTS) };
                if (navigator.gpu) {
                  const a = await navigator.gpu.requestAdapter();
                  r.fmt = navigator.gpu.getPreferredCanvasFormat();
                  if (a) { r.dev = a.info.device; r.desc = a.info.description; r.features = [...a.features];
                           r.sbps = a.limits.maxStorageBuffersPerShaderStage; r.va = a.limits.maxVertexAttributes; }
                }
                return r; }""")
            want_vuv = 4095 if "NVIDIA" in per["webglRenderer"] else 4096
            check(g["vuv"] == want_vuv and g["samples"] == 8 and g["tfi"] == 120,
                  f"[{label}] ANGLE D3D11 WebGL params for {per['webglRenderer'][:40]}… ({g['vuv']}, {g['samples']}, {g['tfi']})")
            if "fmt" in g:
                bad = [f for f in g.get("features", []) if "astc" in f or "etc2" in f or f.startswith("chromium-experimental")]
                check(g["fmt"] == "bgra8unorm" and g.get("dev") == "" and g.get("desc") == "" and not bad
                      and g.get("sbps") == 16 and g.get("va") == 30,
                      f"[{label}] WebGPU Windows surface ({g.get('fmt')}, dev={g.get('dev')!r}, bad={bad}, limits={g.get('sbps')}/{g.get('va')})")
            b.close()

        # --- webrtc_policy -----------------------------------------------------
        try:
            launch(socks5_udp=True)
            check(False, "socks5_udp=True rejected")
        except ValueError:
            check(True, "socks5_udp=True rejected")
        b = launch(seed=444)
        check(persona_of(b.new_page())["webrtcPolicy"] == "default", "no proxy -> default WebRTC policy")
        b.close()
        b = launch(seed=444, proxy={"server": "http://127.0.0.1:9", "bypass": "127.0.0.1"})
        check(persona_of(b.new_page())["webrtcPolicy"] == "disable_non_proxied_udp",
              "proxy -> disable_non_proxied_udp")
        b.close()

        # --- display (DPR, maximized window, no fixed viewport, Fluent 15px) --
        b = launch(seed=555)
        pg = b.new_page()
        pg.goto(url)
        per = persona_of(pg)
        w = pg.evaluate("""() => { const d = document.createElement('div'); d.style.cssText='overflow:scroll;width:100px;height:100px';
            document.body.appendChild(d); const sb = d.offsetWidth - d.clientWidth; d.remove();
            return { dpr: devicePixelRatio, iw: innerWidth, ow: outerWidth, oh: outerHeight, aw: screen.availWidth,
                     ah: screen.availHeight, x: screenX, y: screenY, sb }; }""")
        check(w["dpr"] == 1 and per["devicePixelRatio"] == 1.0, f"default DPR 1.0 ({w['dpr']})")
        check(w["ow"] == w["aw"] and w["oh"] == w["ah"] and w["x"] == 0 and w["y"] == 0,
              f"maximized: outer == avail ({w['ow']}x{w['oh']} vs {w['aw']}x{w['ah']})")
        check(not (w["iw"] == 1280 and w["ow"] - w["iw"] > 0 and w["aw"] != 1280), f"no Playwright 1280x720 viewport ({w['iw']})")
        check(w["sb"] == 15, f"Fluent scrollbar 15px ({w['sb']})")
        b.close()
        b = launch(seed=556, device_pixel_ratio=1.25)
        pg = b.new_page()
        pg.goto(url)
        h = pg.evaluate("[devicePixelRatio, innerWidth, innerHeight, matchMedia('(resolution: 1.25dppx)').matches]")
        shot = pg.screenshot()
        import struct
        sw, sh = struct.unpack(">II", shot[16:24])
        check(h[0] == 1.25 and h[3] and abs(sw - h[1] * 1.25) <= 1 and abs(sh - h[2] * 1.25) <= 1,
              f"DPR 1.25 persona -> real device scale factor (dpr={h[0]}, screenshot {sw}x{sh} for {h[1]}x{h[2]})")
        b.close()

        # --- declared_observed / voices / finch / fonts / OS APIs -------------
        b = launch(seed=666, languages="de-DE,de")
        pg = b.new_page()
        pg.goto(url)
        per = persona_of(pg)
        r = pg.evaluate("""async () => {
            const ac = new AudioContext(); const sr = ac.sampleRate; ac.close();
            const ev = [], t0 = performance.now();
            speechSynthesis.addEventListener('voiceschanged', () => ev.push(
                [Math.round(performance.now() - t0), speechSynthesis.getVoices().map(v => [v.name, v.lang, v.localService, v.default])]));
            const first = speechSynthesis.getVoices().length;
            await new Promise(r => setTimeout(r, 500));
            const full = ev.length ? ev[ev.length - 1][1] : [];
            const est = await navigator.storage.estimate();
            const km = await navigator.keyboard.getLayoutMap();
            const cv = document.createElement('canvas').getContext('2d'); cv.font = '16px Arial';
            const w = (f, fb = 'monospace') => { cv.font = `32px ${f}, ${fb}`; return cv.measureText('mmmmmmmmmmlli').width; };
            const base = w('monospace'), sbase = w('serif', 'serif');
            return { sr, first, ev: ev.map(e => [e[0], e[1].length, e[1].filter(v => v[2]).length]), full, quota: est.quota, kmSize: km.size, kmIntl: km.get('IntlBackslash'),
                     fence: typeof Fence, gpc: 'globalPrivacyControl' in navigator, bt: 'bluetooth' in navigator,
                     btAvail: navigator.bluetooth ? await navigator.bluetooth.getAvailability() : null,
                     uvpaa: await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable(),
                     arialFrac: cv.measureText('Kuromium Arial 123').width % 1 !== 0,
                     segoe: w('"Segoe UI"') !== base, consolas: w('Consolas', 'serif') !== sbase,
                     agency: w('"Agency FB"') !== base, liberation: w('"Liberation Sans"') !== base,
                     flag: (() => { cv.font = '32px sans-serif';
                                    return cv.measureText('\\u{1F1FA}\\u{1F1F8}').width / cv.measureText('\\u{1F600}').width; })() };
        }""")
        check(r["sr"] == per["audioSampleRate"] == 48000, f"AudioContext.sampleRate == persona ({r['sr']})")
        check(r["quota"] is not None and r["quota"] <= 10737418240 + 2**30, f"storage quota = upstream static quota ({r['quota']})")
        # Windows Chrome 158: getVoices() is [] until the browser answers, then
        # voiceschanged with the 19 Google voices, then a few ms later with the OS voices.
        check(r["first"] == 0 and len(r["ev"]) == 2 and r["ev"][0][1:] == [19, 0] and r["ev"][1][2] > 0
              and 3 <= r["ev"][1][0] - r["ev"][0][0] <= 60,
              f"voice list timeline [] -> 19 Google -> +OS voices ({r['first']}, {r['ev']})")
        local = [v for v in r["full"] if v[2]]
        check(bool(local) and all(v[1] == "de-DE" for v in local) and local[0][3] in (True, False)
              and any(v[3] for v in local) and len(r["full"]) == len(local) + 19,
              f"voiceschanged -> de-DE Narrator voices first ({[v[0] for v in local]})")
        check(r["kmSize"] == 48 and r["kmIntl"] == "<", f"Windows de keyboard map ({r['kmSize']}, IntlBackslash={r['kmIntl']})")
        check(r["bt"] and r["btAvail"] == per["bluetoothAvailable"], f"navigator.bluetooth present, availability == persona ({r['btAvail']})")
        check(r["uvpaa"] == per["windowsHello"], f"WebAuthn UVPAA == persona.windowsHello ({r['uvpaa']})")
        check(r["arialFrac"], "measureText has sub-pixel advances (hintnone)")
        # Windows (Segoe UI Emoji) has no country flags: a regional-indicator pair is two glyphs.
        check(r["flag"] > 1.5, f"no flag emoji: U+1F1FA U+1F1F8 renders as two letters (width ratio {r['flag']:.2f})")

        # --- finch / codecs / webauthn -----------------------------------------
        f = pg.evaluate("""async () => {
            const xml = new DOMParser().parseFromString('<a><b></a>', 'application/xml');
            const dec = async (codec, contentType, width, height) => {
              const i = await navigator.mediaCapabilities.decodingInfo({ type: 'file',
                video: { contentType, width, height, bitrate: 4e6, framerate: 30 } });
              return [codec, i.supported, i.powerEfficient]; };
            return { fenced: 'HTMLFencedFrameElement' in window, topics: 'browsingTopics' in document,
                     attribution: 'attributionSrc' in HTMLAnchorElement.prototype,
                     gpc: 'globalPrivacyControl' in navigator,
                     xml: (xml.querySelector('parsererror') || {}).textContent || '',
                     codecs: [await dec('h264', 'video/mp4; codecs="avc1.640028"', 1920, 1080),
                              await dec('vp9', 'video/webm; codecs="vp09.00.40.08"', 3840, 2160),
                              await dec('av1', 'video/mp4; codecs="av01.0.08M.08"', 1920, 1080),
                              await dec('vp8', 'video/webm; codecs="vp8"', 1280, 720)],
                     caps: await PublicKeyCredential.getClientCapabilities() };
        }""")
        # Windows-stable 100% rollouts (FencedFrames/Topics/Attribution deprecations,
        # Rust XML kill switch); partial experiments such as GPC stay at upstream default.
        check(not f["fenced"] and not f["topics"] and not f["attribution"] and not f["gpc"]
              and f["xml"].startswith("This page contains the following errors"),
              f"Finch Windows-stable rollouts (fenced={f['fenced']}, topics={f['topics']}, "
              f"attribution={f['attribution']}, gpc={f['gpc']}, xml={f['xml'][:40]!r})")
        arch = per["webgpuArchitecture"]
        want = {"h264": True, "vp8": False,
                "vp9": arch not in ("maxwell", "gcn-4"),
                "av1": arch in ("ampere", "lovelace", "blackwell", "rdna-2", "rdna-3", "rdna-4",
                                "gen-12lp", "gen-12hp", "xe-lpg", "xe-2lpg", "xe-2hpg")}
        pe = {c[0]: c[2] for c in f["codecs"]}
        check(pe == want and all(c[1] for c in f["codecs"]),
              f"MediaCapabilities powerEfficient == GPU hardware decoders ({arch}: {f['codecs']})")
        caps = f["caps"]
        check(caps.get("userVerifyingPlatformAuthenticator") == per["windowsHello"]
              and caps.get("hybridTransport") == per["bluetoothAvailable"]
              and caps.get("passkeyPlatformAuthenticator") == (per["windowsHello"] or per["bluetoothAvailable"])
              and caps.get("extension:payment") is True and caps.get("conditionalGet") is True
              and caps.get("relatedOrigins") is True,
              f"getClientCapabilities: per-platform entries from roots, rest upstream ({len(caps)} entries)")
        check(r["segoe"] and r["consolas"] and not r["liberation"],
              f"core fonts present, Linux fonts hidden (Segoe={r['segoe']}, Consolas={r['consolas']}, Liberation={r['liberation']})")
        check(r["agency"] == bool(per["officeFonts"] and per["fontMode"] == "real"),
              f"Office font presence follows roots (Agency FB={r['agency']}, office={per['officeFonts']}, mode={per['fontMode']})")
        b.close()

        # --- ui-locale-vs-languages -------------------------------------------
        # An en-US Windows with Japanese preferred site languages: Chrome's UI strings and the
        # default Intl locale follow the display language; navigator.languages and
        # Accept-Language follow the language list.
        b = launch(seed=777, languages="ja-JP,ja,en-US,en", ui_locale="en-US")
        pg = b.new_page()
        pg.goto(url)
        loc = pg.evaluate("""async () => {
            document.body.insertAdjacentHTML('beforeend', '<input type=file id=f>');
            const w = new Worker(URL.createObjectURL(new Blob(
                ['postMessage(Intl.DateTimeFormat().resolvedOptions().locale)'], {type: 'text/javascript'})));
            const worker = await new Promise(r => { w.onmessage = e => r(e.data); });
            return { language: navigator.language, languages: [...navigator.languages],
                     intl: Intl.DateTimeFormat().resolvedOptions().locale,
                     number: (1234.5).toLocaleString(), worker };
        }""")
        doc = pg.context.new_cdp_session(pg).send("DOM.getDocument", {"depth": -1, "pierce": True})
        buttons: list[str] = []

        def walk(n: dict) -> None:
            a = n.get("attributes") or []
            attrs = dict(zip(a[::2], a[1::2]))
            if n.get("nodeName") == "INPUT" and attrs.get("type") == "button":
                buttons.append(attrs.get("value", ""))
            for k in ("children", "shadowRoots"):
                for c in n.get(k) or []:
                    walk(c)

        walk(doc["root"])
        check(loc["language"] == "ja-JP" and loc["languages"][:2] == ["ja-JP", "ja"],
              f"navigator.languages follow `languages` ({loc['languages']})")
        check(ACCEPT_LANGUAGE and ACCEPT_LANGUAGE[-1].startswith("ja-JP,ja"),
              f"Accept-Language follows `languages` ({ACCEPT_LANGUAGE[-1:]})")
        check(loc["intl"] == "en-US" and loc["worker"] == "en-US" and loc["number"] == "1,234.5",
              f"default Intl locale follows uiLocale, window and worker ({loc['intl']}, {loc['worker']}, {loc['number']})")
        check(buttons == ["Choose File"], f"<input type=file> button label follows uiLocale ({buttons})")
        b.close()

        # --- permission prompts (ASK path stays pending) ------------------------
        race = """(p) => Promise.race([p.then(v => 'resolved:' + v, e => 'rejected:' + (e.name || 'code' + e.code)),
                                      new Promise(r => setTimeout(() => r('pending'), 1500))])"""
        b = launch(seed=666)
        pg = b.new_page()
        pg.goto(url)
        pr = pg.evaluate(f"""async () => {{ const race = {race};
            const geo = await race(new Promise((res, rej) => navigator.geolocation.getCurrentPosition(() => res('pos'), rej)));
            return {{ geo, q: (await navigator.permissions.query({{name: 'geolocation'}})).state }}; }}""")
        check(pr == {"geo": "pending", "q": "prompt"},
              f"unanswered geolocation prompt stays pending, query stays 'prompt' ({pr})")
        gctx = b.new_context(permissions=["geolocation"], geolocation={"latitude": 35.0, "longitude": 139.0})
        gpg = gctx.new_page()
        gpg.goto(url)
        g = gpg.evaluate(f"""async () => {{ const race = {race};
            return race(new Promise((res, rej) => navigator.geolocation.getCurrentPosition(() => res('pos'), rej))); }}""")
        check(g == "resolved:pos", f"granted geolocation resolves immediately ({g})")
        b.close()
        with tempfile.TemporaryDirectory() as prof:
            ctx = kuromium.launch_persistent_context(p, prof, executable_path=args.binary,
                                                     headless=True, os_name="windows", seed=666)
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.goto(url)
            n = pg.evaluate(f"""async () => {{ const race = {race};
                const r = await race(Notification.requestPermission());
                return {{ r, perm: Notification.permission, q: (await navigator.permissions.query({{name: 'notifications'}})).state }}; }}""")
            check(n == {"r": "pending", "perm": "default", "q": "prompt"},
                  f"unanswered notification prompt stays pending in a regular profile ({n})")
            ctx.close()

        # --- automation lifecycle switches -------------------------------------
        for strip in (False, True):
            b = kuromium.launch(p, executable_path=args.binary, headless=True, os_name="windows",
                                seed=555, strip_automation_lifecycle=strip)
            pg = b.new_page()
            pg.goto(url + "?a")
            pg.evaluate("window.__kept = 1")
            pg.goto(url + "?b")
            pg.go_back(wait_until="commit")
            pg.wait_for_function("document.readyState === 'complete'")
            restored = pg.evaluate("window.__kept === 1")
            check(restored == strip,
                  f"bfcache {'restored' if restored else 'not used'} with strip_automation_lifecycle={strip} "
                  "(Playwright lifecycle switches kept by default)")
            b.close()

        # --- tab lifecycle (strip_automation_lifecycle: no focus emulation) --
        rec = """() => { window.__ev = []; const log = (e) => window.__ev.push(
            e.type + (e.type === 'visibilitychange' ? ':' + document.visibilityState : ''));
            for (const k of ['visibilitychange', 'freeze', 'resume']) document.addEventListener(k, log);
            for (const k of ['focus', 'blur']) window.addEventListener(k, log); }"""
        state = "() => [document.visibilityState, document.hasFocus()]"
        take = "() => window.__ev.splice(0)"
        for strip in (False, True):
            b = kuromium.launch(p, executable_path=args.binary, headless=True, os_name="windows",
                                seed=556, strip_automation_lifecycle=strip)
            ctx = b.new_context()
            ta, tb = ctx.new_page(), ctx.new_page()
            for t in (ta, tb):
                t.goto(url + "?t")
                t.evaluate(rec)
            ta.bring_to_front()
            ta.wait_for_timeout(300)
            ta.evaluate(take), tb.evaluate(take)
            tb.bring_to_front()
            tb.wait_for_timeout(500)
            sa, sb = ta.evaluate(state), tb.evaluate(state)
            if not strip:
                check(sa == ["visible", True],
                      f"default: Playwright focus emulation keeps a background tab visible+focused ({sa})")
                b.close()
                continue
            check(sa == ["hidden", False] and sb == ["visible", True],
                  f"background tab hidden/unfocused, front tab visible/focused ({sa}, {sb})")
            ea, eb = ta.evaluate(take), tb.evaluate(take)
            check(ea == ["blur", "visibilitychange:hidden"],
                  f"tab left: blur then visibilitychange(hidden) ({ea})")
            check(eb[:1] == ["visibilitychange:visible"] and eb.count("focus") >= 1,
                  f"tab shown: visibilitychange(visible) then focus ({eb})")
            cdp = ctx.new_cdp_session(tb)
            for ws, want, ev_want in (("inactive", ["visible", False], ["blur"]),
                                      ("active", ["visible", True], ["focus"]),
                                      ("occluded", ["hidden", False], ["blur", "visibilitychange:hidden"]),
                                      ("active", ["visible", True], ["focus", "visibilitychange:visible"]),
                                      ("minimized", ["hidden", False], ["blur", "visibilitychange:hidden"]),
                                      # restored from the taskbar: active, page not refocused
                                      ("active", ["visible", False], ["visibilitychange:visible"])):
                info = cdp.send("Kuromium.setWindowState", {"state": ws})
                tb.wait_for_timeout(400)
                got, evs = tb.evaluate(state), tb.evaluate(take)
                check(got == want and info.get("windowState") == ws and (ev_want is None or evs == ev_want),
                      f"setWindowState {ws}: {got} {evs} windowState={info.get('windowState')}")
            # activating a window from any path uncovers it / restores it (Windows)
            cdp.send("Kuromium.setWindowState", {"state": "occluded"})
            tb.wait_for_timeout(300)
            tb.bring_to_front()
            tb.wait_for_timeout(400)
            got = tb.evaluate(state)
            check(got == ["visible", True], f"bringToFront uncovers an occluded window ({got})")
            info_b = cdp.send("Target.getTargetInfo")["targetInfo"]
            bcdp = b.new_browser_cdp_session()
            for how, want in (("Page.bringToFront", ["visible", True]),
                              ("Target.activateTarget", ["visible", False])):
                cdp.send("Kuromium.setWindowState", {"state": "minimized"})
                tb.wait_for_timeout(300)
                if how == "Page.bringToFront":
                    tb.bring_to_front()
                else:
                    bcdp.send("Target.activateTarget", {"targetId": info_b["targetId"]})
                tb.wait_for_timeout(400)
                got = tb.evaluate(state)
                wstate = bcdp.send("Browser.getWindowForTarget",
                                   {"targetId": info_b["targetId"]})["bounds"]["windowState"]
                check(got == want and wstate != "minimized",
                      f"{how} restores a minimized window ({got}, {wstate}; only bringToFront refocuses)")
            # a browser-level session addresses a window through any of its tabs
            info = bcdp.send("Kuromium.setWindowState", {"state": "inactive", "targetId": info_b["targetId"]})
            tb.wait_for_timeout(300)
            check(info.get("windowState") == "inactive" and tb.evaluate(state) == ["visible", False],
                  f"setWindowState by targetId on a browser session ({info})")
            tb.bring_to_front()  # focus the page again, like a click into it
            # one foreground window per identity: a new window deactivates the previous one
            w2 = bcdp.send("Target.createTarget", {"url": url + "?w2", "newWindow": True,
                                                   "browserContextId": info_b["browserContextId"]})
            tb.wait_for_timeout(800)
            w2page = next(pg for pg in ctx.pages if pg.url.endswith("?w2"))
            got_b, got_w2 = tb.evaluate(state), w2page.evaluate(state)
            check(got_b == ["visible", False] and got_w2 == ["visible", True],
                  f"second window active, first window inactive but uncovered ({got_b}, {got_w2})")
            bcdp.send("Kuromium.setWindowState", {"state": "active", "targetId": info_b["targetId"]})
            tb.wait_for_timeout(400)
            got_b, got_w2 = tb.evaluate(state), w2page.evaluate(state)
            check(got_b == ["visible", True] and got_w2 == ["visible", False],
                  f"setWindowState active over a browser session targetId ({got_b}, {got_w2})")
            w2page.close()
            # another identity (BrowserContext) is another desktop: its window does not blur ours
            ctx2 = b.new_context()
            other = ctx2.new_page()
            other.goto(url + "?other")
            other.bring_to_front()
            tb.wait_for_timeout(500)
            got_b, got_o = tb.evaluate(state), other.evaluate(state)
            check(got_b == ["visible", True] and got_o == ["visible", True],
                  f"windows of different contexts do not deactivate each other ({got_b}, {got_o})")
            ctx2.close()
            tb.evaluate(take)
            # freezing: Chrome's vote path waits out the 5 min "recently visible" protection
            cdpa = ctx.new_cdp_session(ta)
            tb.bring_to_front()
            info = cdpa.send("Kuromium.setFreezingVote", {"vote": True})
            check(info.get("freezingVote") is True and info.get("frozen") is False
                  and "recently visible" in info.get("cannotFreezeReasons", []),
                  f"freezing vote on a just-hidden tab waits for Chrome's policy ({info})")
            info = cdpa.send("Kuromium.setFreezingVote", {"vote": False})
            check(info.get("freezingVote") is False, f"freezing vote released ({info})")
            # an explicitly frozen background tab resumes when shown, as in Chrome
            ta.evaluate(take)
            cdpa.send("Page.setWebLifecycleState", {"state": "frozen"})
            tb.wait_for_timeout(300)
            ta.bring_to_front()
            ta.wait_for_timeout(500)
            ea = ta.evaluate(take)
            # focus and the lifecycle update travel on different pipes (as upstream), so
            # only the lifecycle order is fixed: resume, then visibilitychange(visible)
            check(ea[:1] == ["freeze"] and "resume" in ea and "visibilitychange:visible" in ea
                  and ea.index("resume") < ea.index("visibilitychange:visible"),
                  f"frozen background tab resumes on activation ({ea})")
            b.close()

    srv.shutdown()
    print(json.dumps({"failures": failures}, indent=1))
    print(f"TOTAL FAILURES: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
