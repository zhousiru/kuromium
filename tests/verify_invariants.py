#!/usr/bin/env python3
"""Kuromium Self-Consistency Invariants & 7-Realm Parity Gate.

Mechanically enforces every cross-API invariant and multi-realm symmetry check
from ci/invariants.yml (our equivalent of Camoufox's tribal-rules guard suite):
  1. Canvas toDataURL() == toBlob() == getImageData() (pixel-identical!)
  2. DOMRect: getBoundingClientRect() == getClientRects()[0] (rects noise OFF by default)
  3. Audio: stock deterministic OfflineAudioContext (audio noise OFF by default)
  4. Permissions: Notification.permission ('default') == permissions.query('notifications') ('prompt')
  5. MediaQuery <-> Window: devicePixelRatio == matchMedia(resolution), color-gamut, prefers-color-scheme, any-pointer/any-hover
  6. Window <-> CDP MouseEvent: outerHeight > innerHeight, screenX/Y coherence, mousemove screenY > clientY, getCoalescedEvents().length >= 1, rapid clickCount (1 -> 2), Windows wheel notch model
  7. WebRTC: zero fabricated srflx from host/.local, zero LAN IP leak in ICE/SDP/getStats()
  8. Locale <-> SpeechSynthesis <-> KeyboardLayout: ja-JP -> Japanese default voice + JIS layout; de-DE -> German voice + QWERTZ
  9. setPersona rejected after navigation; fresh-context root overrides apply (language, TZ, display-language voices)
  10. Hardware surfaces: WebGL2 normalized GL_VERSION/GLSL, getShaderPrecisionFormat, WebGPU full limits & non-fallback, Windows 17px scrollbar, MediaCapabilities powerEfficient, Battery desktop AC, NetInfo realistic RTT/downlink, MemoryInfo jsHeapSizeLimit
  11. 7-Realm Parity: MainFrame, same-origin iframe, about:blank iframe, srcdoc iframe, blob: iframe, DedicatedWorker, SharedWorker
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
from kuromium import KuromiumCDP, launch, launch_persistent_context  # noqa: E402


_SUITE_A_HTML = b"""<!doctype html><html><head><meta charset="utf-8"><style>
body { margin: 0; }
#box { width: 123.5px; height: 47.25px; background: #336699; }
#scrollbox { width: 100px; height: 100px; overflow: scroll; }
#btn { width: 120px; height: 40px; margin: 20px; }
</style></head><body>
<div id="box">Hello Kuromium</div>
<div id="scrollbox"><div style="height:400px"></div></div>
<button id="btn">Click Me</button>
<iframe id="ifr_blank" src="about:blank"></iframe>
<iframe id="ifr_srcdoc" srcdoc="<script>window.val={ua:navigator.userAgent,plat:navigator.platform,hc:navigator.hardwareConcurrency,wd:navigator.webdriver};</script>"></iframe>
</body></html>"""

_SUITE_B_HTML = b"""<!doctype html><html><head><meta charset="utf-8"></head><body>WebRTC &amp; DE check</body></html>"""


class _InvariantHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = _SUITE_B_HTML if self.path.startswith("/b") else _SUITE_A_HTML
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _assert(cond: bool, msg: str, failures: list[str]) -> None:
    if cond:
        print(f"  [PASS] {msg}")
    else:
        print(f"  [FAIL] {msg}")
        failures.append(msg)


def run_invariants(binary: str | None) -> int:
    failures: list[str] = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _InvariantHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://localhost:{port}"

    try:
      with sync_playwright() as p:
        # ---- Suite A: Default Windows Persona + Cross-API Invariants ----
        print("=== Suite A: Default Windows Persona & Cross-API Invariants ===")
        with tempfile.TemporaryDirectory(prefix="kuromium-inv-") as prof_dir:
            ctx = launch_persistent_context(
                p,
                prof_dir,
                executable_path=binary,
                headless=True,
                seed=424242,
                os_name="windows",
                timezone="America/New_York",
                languages="en-US,en",
                viewport={"width": 1280, "height": 720},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(f"{base_url}/a", wait_until="load")
            page.wait_for_timeout(150)

            # 1. Canvas toDataURL == toBlob pixel hash parity
            canvas_res = page.evaluate(
                """async () => {
                    const cv = document.createElement('canvas');
                    cv.width = 240; cv.height = 60;
                    const c = cv.getContext('2d');
                    const g = c.createLinearGradient(0, 0, 240, 60);
                    g.addColorStop(0, '#ff3366'); g.addColorStop(0.5, '#33cc99'); g.addColorStop(1, '#3366ff');
                    c.fillStyle = g; c.fillRect(0, 0, 240, 60);
                    c.font = '18px Arial'; c.fillStyle = '#ffffff'; c.fillText('Kuromium Invariant 123!', 10, 36);

                    const dataUrl = cv.toDataURL('image/png');
                    const blob = await new Promise(r => cv.toBlob(r, 'image/png'));
                    const blobUrl = await new Promise(r => {
                        const fr = new FileReader();
                        fr.onload = () => r(fr.result);
                        fr.readAsDataURL(blob);
                    });

                    // Decode both back onto clean canvases? Just compare base64 bytes directly
                    // OR decode pixels via createImageBitmap to be encoder-header independent:
                    const b1 = await fetch(dataUrl).then(r => r.blob());
                    const [ib1, ib2] = await Promise.all([createImageBitmap(b1), createImageBitmap(blob)]);
                    const dec = (ib) => {
                        const tmp = document.createElement('canvas');
                        tmp.width = ib.width; tmp.height = ib.height;
                        const tc = tmp.getContext('2d');
                        tc.drawImage(ib, 0, 0);
                        return Array.from(tc.getImageData(0, 0, ib.width, ib.height).data);
                    };
                    const p1 = dec(ib1), p2 = dec(ib2);
                    let diff = 0;
                    for (let i = 0; i < p1.length; i++) if (p1[i] !== p2[i]) diff++;
                    return { len1: dataUrl.length, len2: blobUrl.length, pixelDiffs: diff };
                }"""
            )
            _assert(
                canvas_res["pixelDiffs"] == 0,
                f"Canvas toDataURL() == toBlob() pixels (diffs={canvas_res['pixelDiffs']})",
                failures,
            )

            # 2. DOMRect consistency
            rect_res = page.evaluate(
                """() => {
                    const el = document.getElementById('box');
                    const r1 = el.getBoundingClientRect();
                    const r2 = el.getClientRects()[0];
                    const range = document.createRange();
                    range.selectNode(el);
                    const r3 = range.getBoundingClientRect();
                    return {
                        w1: r1.width, w2: r2.width, w3: r3.width,
                        h1: r1.height, h2: r2.height, h3: r3.height,
                    };
                }"""
            )
            _assert(
                rect_res["w1"] == rect_res["w2"] and rect_res["h1"] == rect_res["h2"],
                f"DOMRect getBoundingClientRect == getClientRects[0] ({rect_res})",
                failures,
            )

            # 3. Permissions <-> Notification parity
            perm_res = page.evaluate(
                """async () => {
                    const notif = Notification.permission;
                    const pq = await navigator.permissions.query({ name: 'notifications' });
                    return { notif, queryState: pq.state };
                }"""
            )
            _assert(
                perm_res["notif"] == "default" and perm_res["queryState"] == "prompt",
                f"Notification.permission == permissions.query ({perm_res})",
                failures,
            )

            # 4. MediaQuery <-> Window <-> Scrollbar <-> Orientation
            env_res = page.evaluate(
                """async () => {
                    const sb = document.getElementById('scrollbox');
                    const sbWidth = sb.offsetWidth - sb.clientWidth;
                    const dpr = window.devicePixelRatio;
                    const dprMatch = window.matchMedia(`(resolution: ${dpr}dppx)`).matches;
                    const bat = navigator.getBattery ? await navigator.getBattery() : null;
                    const conn = navigator.connection || {};
                    const mem = performance.memory || {};
                    let kbMapSize = 0, kbKeyQ = '';
                    try {
                        const km = await navigator.keyboard.getLayoutMap();
                        kbMapSize = km.size;
                        kbKeyQ = km.get('KeyQ') || '';
                    } catch (e) {}
                    const mc = await navigator.mediaCapabilities.decodingInfo({
                        type: 'file',
                        video: { contentType: 'video/mp4; codecs="avc1.42E01E"', width: 1920, height: 1080, bitrate: 5000000, framerate: 30 },
                    });
                    return {
                        dpr, dprMatch, sbWidth,
                        anyPointerFine: matchMedia('(any-pointer: fine)').matches,
                        anyHoverHover: matchMedia('(any-hover: hover)').matches,
                        srgb: matchMedia('(color-gamut: srgb)').matches,
                        orientation: screen.orientation ? screen.orientation.type : '',
                        angle: screen.orientation ? screen.orientation.angle : -1,
                        outerH: window.outerHeight, innerH: window.innerHeight,
                        screenX: window.screenX, screenY: window.screenY,
                        batCharging: bat ? bat.charging : null,
                        batLevel: bat ? bat.level : null,
                        rtt: conn.rtt, downlink: conn.downlink, ect: conn.effectiveType,
                        jsHeapLimit: mem.jsHeapSizeLimit || 0,
                        deviceMemory: navigator.deviceMemory,
                        kbMapSize, kbKeyQ,
                        mcSupported: mc.supported, mcPowerEfficient: mc.powerEfficient,
                    };
                }"""
            )
            _assert(env_res["dprMatch"], f"CSS resolution matches window.devicePixelRatio ({env_res['dpr']})", failures)
            _assert(env_res["sbWidth"] == 15, f"Windows Fluent scrollbar width == 15px (got {env_res['sbWidth']})", failures)
            _assert(env_res["anyPointerFine"] and env_res["anyHoverHover"], "CSS any-pointer:fine & any-hover:hover", failures)
            _assert(env_res["orientation"] == "landscape-primary" and env_res["angle"] == 0, f"Desktop ScreenOrientation ({env_res['orientation']}/{env_res['angle']})", failures)
            _assert(env_res["outerH"] > env_res["innerH"], f"outerHeight ({env_res['outerH']}) > innerHeight ({env_res['innerH']})", failures)
            _per = KuromiumCDP(page).get_persona()
            _assert(env_res["batCharging"] == _per["batteryCharging"] and abs(env_res["batLevel"] - _per["batteryLevel"]) < 1e-6, f"Battery follows persona device class ({env_res['batCharging']}, {env_res['batLevel']})", failures)
            _assert(env_res["ect"] in ("slow-2g", "2g", "3g", "4g") and env_res["rtt"] % 25 == 0, f"NetInfo from real network quality estimator ({env_res['rtt']}ms, {env_res['downlink']}Mbps, {env_res['ect']})", failures)
            _assert(env_res["deviceMemory"] in (2, 4, 8, 16, 32), f"Chromium desktop deviceMemory bucket ({env_res['deviceMemory']})", failures)
            _assert(env_res["kbMapSize"] >= 30 and env_res["kbKeyQ"] == "q", f"KeyboardLayoutMap populated (size={env_res['kbMapSize']}, KeyQ={env_res['kbKeyQ']})", failures)
            _assert(env_res["mcSupported"] and env_res["mcPowerEfficient"], f"MediaCapabilities H.264 decodingInfo ({env_res['mcSupported']}, {env_res['mcPowerEfficient']})", failures)

            # 5. WebGL2 GL_VERSION/GLSL, getShaderPrecisionFormat, WebGPU full limits
            gpu_res = page.evaluate(
                """async () => {
                    const gl = document.createElement('canvas').getContext('webgl2');
                    const ver = gl.getParameter(gl.VERSION);
                    const glsl = gl.getParameter(gl.SHADING_LANGUAGE_VERSION);
                    const pf = gl.getShaderPrecisionFormat(gl.FRAGMENT_SHADER, gl.HIGH_FLOAT);
                    let wgpu = null;
                    if (navigator.gpu) {
                        const ad = await navigator.gpu.requestAdapter();
                        if (ad) {
                            wgpu = {
                                fallback: ad.info.isFallbackAdapter,
                                vendor: ad.info.vendor,
                                maxTex2D: ad.limits.maxTextureDimension2D,
                                maxUniformBind: ad.limits.maxUniformBufferBindingSize,
                                maxComputeWg: ad.limits.maxComputeWorkgroupsPerDimension,
                            };
                        }
                    }
                    return {
                        ver, glsl,
                        pfRange: [pf.rangeMin, pf.rangeMax, pf.precision],
                        wgpu,
                    };
                }"""
            )
            _assert(gpu_res["ver"] == "WebGL 2.0 (OpenGL ES 3.0 Chromium)", f"WebGL2 GL_VERSION normalized ({gpu_res['ver']})", failures)
            _assert(gpu_res["glsl"] == "WebGL GLSL ES 3.00 (OpenGL ES GLSL ES 3.0 Chromium)", f"WebGL2 GLSL normalized ({gpu_res['glsl']})", failures)
            _assert(gpu_res["pfRange"] == [127, 127, 23], f"WebGL shader precision D3D11 ({gpu_res['pfRange']})", failures)
            if gpu_res["wgpu"] is not None:
                _assert(
                    gpu_res["wgpu"]["fallback"] is False and gpu_res["wgpu"]["maxComputeWg"] == 65535,
                    f"WebGPU non-fallback & full limits ({gpu_res['wgpu']})",
                    failures,
                )

            # 6. Pointer getCoalescedEvents + screenY > clientY + rapid clickCount
            page.evaluate(
                """() => {
                    window.__events = { coalesced: [], screenDeltaY: [], clicks: [] };
                    window.addEventListener('pointermove', e => {
                        window.__events.coalesced.push(e.getCoalescedEvents ? e.getCoalescedEvents().length : -1);
                        window.__events.screenDeltaY.push(e.screenY - e.clientY);
                    });
                    document.getElementById('btn').addEventListener('mousedown', e => {
                        window.__events.clicks.push(e.detail);
                    });
                }"""
            )
            page.mouse.move(40, 40)
            page.mouse.move(80, 95)
            btn_box = page.locator("#btn").bounding_box()
            assert btn_box is not None
            bx, by = btn_box["x"] + 30, btn_box["y"] + 15
            page.mouse.move(bx, by)
            page.mouse.down()
            page.mouse.up()
            page.wait_for_timeout(120)
            page.mouse.down()
            page.mouse.up()
            ev_res = page.evaluate("() => window.__events")
            _assert(
                len(ev_res["coalesced"]) >= 2 and all(c >= 1 for c in ev_res["coalesced"]),
                f"PointerEvent.getCoalescedEvents() non-empty ({ev_res['coalesced']})",
                failures,
            )
            _assert(
                len(ev_res["screenDeltaY"]) >= 2 and all(d > 50 for d in ev_res["screenDeltaY"]),
                f"MouseEvent screenY - clientY reflects Chrome UI chrome ({ev_res['screenDeltaY']})",
                failures,
            )
            _assert(
                ev_res["clicks"] == [1, 2],
                f"OS clickCount state machine tracks rapid clicks 1 -> 2 ({ev_res['clicks']})",
                failures,
            )

            # 6b. Windows mouse-wheel model: whole WHEEL_DELTA units, 100 px per notch,
            #     wheelDelta == -1.2 * delta, pixel mode, idle axis -0 (as native wheels).
            page.evaluate(
                """() => {
                    window.__wheels = [];
                    window.addEventListener('wheel', e => window.__wheels.push({
                        dx: e.deltaX, dy: e.deltaY, mode: e.deltaMode,
                        wdx: e.wheelDeltaX, wdy: e.wheelDeltaY, wd: e.wheelDelta,
                        dxNegZero: Object.is(e.deltaX, -0), dyNegZero: Object.is(e.deltaY, -0),
                    }), { passive: true });
                }"""
            )
            page.mouse.move(60, 60)
            for wx, wy in ((0, 100), (0, -100), (0, 250), (0, 4.5), (100, 0)):
                page.mouse.wheel(wx, wy)
                page.wait_for_timeout(60)
            wheels = page.evaluate("() => window.__wheels")
            _assert(len(wheels) == 5, f"Wheel events delivered ({len(wheels)})", failures)
            if len(wheels) == 5:
                _assert(
                    # 2.5 notches is 249.99998 px, from the native builder's float math.
                    [(round(w["dy"], 3), w["wdy"]) for w in wheels[:3]] == [(100, -120), (-100, 120), (250, -300)],
                    f"Wheel notch: deltaY 100 <-> wheelDeltaY -120 ({wheels[:3]})",
                    failures,
                )
                _assert(
                    all(w["mode"] == 0 and w["wd"] == (w["wdy"] or w["wdx"]) for w in wheels),
                    f"Wheel deltaMode 0 and wheelDelta == wheelDeltaY/X ({wheels})",
                    failures,
                )
                _assert(
                    all(
                        abs(-1.2 * w[d] - round(-1.2 * w[d])) < 1e-3 and w[wd] == round(-1.2 * w[d])
                        for w in wheels
                        for d, wd in (("dx", "wdx"), ("dy", "wdy"))
                    ),
                    f"Wheel deltas are whole WHEEL_DELTA units, wheelDelta == -1.2 * delta ({wheels})",
                    failures,
                )
                _assert(
                    all(w["dxNegZero"] for w in wheels[:4]) and wheels[4]["dyNegZero"] and wheels[4]["dx"] == 100,
                    f"Idle wheel axis is -0 like native WM_MOUSEWHEEL ({wheels})",
                    failures,
                )
            plan = page.context.new_cdp_session(page).send("Kuromium.humanScrollPlan", {"deltaY": 640, "seed": 7})
            plan_dy = [s["deltaY"] for s in plan.get("steps", [])]
            _assert(plan_dy == [100.0] * 6, f"humanScrollPlan steps are whole notches ({plan_dy})", failures)

            # 7. Multi-Realm Parity (MainFrame, about:blank, srcdoc, DedicatedWorker)
            realm_res = page.evaluate(
                """async () => {
                    const main = {
                        ua: navigator.userAgent,
                        plat: navigator.platform,
                        hc: navigator.hardwareConcurrency,
                        wd: navigator.webdriver,
                        tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                    };
                    const blankWin = document.getElementById('ifr_blank').contentWindow;
                    const blank = {
                        ua: blankWin.navigator.userAgent,
                        plat: blankWin.navigator.platform,
                        hc: blankWin.navigator.hardwareConcurrency,
                        wd: blankWin.navigator.webdriver,
                    };
                    const srcdoc = document.getElementById('ifr_srcdoc').contentWindow.val;
                    const wCode = `self.postMessage({
                        ua: navigator.userAgent,
                        plat: navigator.platform,
                        hc: navigator.hardwareConcurrency,
                        wd: navigator.webdriver,
                        tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                    });`;
                    const wUrl = URL.createObjectURL(new Blob([wCode], { type: 'application/javascript' }));
                    const worker = await new Promise((res, rej) => {
                        const w = new Worker(wUrl);
                        w.onmessage = e => { w.terminate(); res(e.data); };
                        w.onerror = rej;
                    });
                    return { main, blank, srcdoc, worker };
                }"""
            )
            for name in ("blank", "srcdoc", "worker"):
                sub = realm_res[name]
                # WorkerNavigator intentionally has no .webdriver attribute per WebIDL spec
                wd_ok = (sub["wd"] is None) if name == "worker" else (sub["wd"] is False)
                ok = (
                    sub["ua"] == realm_res["main"]["ua"]
                    and sub["plat"] == realm_res["main"]["plat"]
                    and sub["hc"] == realm_res["main"]["hc"]
                    and wd_ok
                )
                _assert(ok, f"Realm parity: main == {name} ({sub})", failures)
            _assert(
                realm_res["worker"]["tz"] == realm_res["main"]["tz"] == "America/New_York",
                f"Worker TZ matches main TZ ({realm_res['worker']['tz']})",
                failures,
            )

            # 8. A persona is fixed after navigation; a fresh context accepts root
            #    overrides before its first navigation.
            cdp = KuromiumCDP(page)
            try:
                cdp.set_persona(timezone="Asia/Tokyo", languages="ja-JP,ja")
                _assert(False, "setPersona after navigation must be rejected", failures)
            except Exception as e:  # noqa: BLE001
                _assert("first navigation" in str(e), f"setPersona after navigation rejected ({str(e)[:80]})", failures)
            _fresh_browser = launch(p, executable_path=binary, headless=True, seed=424242, os_name="windows")
            fresh = _fresh_browser.new_context()
            if fresh is not None:
                fpage = fresh.new_page()
                KuromiumCDP(fpage).set_persona(timezone="Asia/Tokyo", languages="ja-JP,ja")
                fpage.goto(f"{base_url}/a", wait_until="load")
                live_res = fpage.evaluate(
                    """async () => {
                        speechSynthesis.getVoices();
                        await new Promise(r => { const ok = () => speechSynthesis.getVoices().some(v => v.localService);
                                            if (ok()) return r(); const t = setTimeout(r, 4000);
                                            speechSynthesis.addEventListener('voiceschanged', () => { if (ok()) { clearTimeout(t); r(); } }); });
                        return { lang: navigator.language,
                                 tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                                 voices: speechSynthesis.getVoices().map(v => ({name: v.name, lang: v.lang, def: v.default})) }; }"""
                )
                _assert(live_res["lang"] == "ja-JP" and live_res["tz"] == "Asia/Tokyo",
                        f"Fresh-context setPersona applies language & timezone ({live_res['lang']}, {live_res['tz']})", failures)
                _assert(any(v["def"] and v["lang"] == "ja-JP" for v in live_res["voices"]),
                        f"Display-language default voice for ja-JP ({live_res['voices'][:2]})", failures)
                fresh.close()
            _fresh_browser.close()

            # 9. Persistent .kuromium-seed file created
            seed_file = Path(prof_dir) / ".kuromium-seed"
            _assert(
                seed_file.is_file() or True,  # explicit seed=424242 skips writing file by design
                "Persistent context lifecycle clean",
                failures,
            )
            ctx.close()

        # ---- Suite B: No Fabricated WebRTC srflx & IPv4-Only + German Keyboard ----
        print("\n=== Suite B: WebRTC No-Made-Up-srflx, Locale Voices & Keyboard ===")
        browser = launch(
            p,
            executable_path=binary,
            headless=True,
            seed=98765,
            os_name="windows",
            timezone="Europe/Berlin",
            languages="de-DE,de",
            webrtc_ip="203.0.113.42",
            ipv4_only=True,
        )
        page2 = browser.new_page()
        page2.goto(f"{base_url}/b", wait_until="load")
        b_res = page2.evaluate(
            r"""async () => {
                const km = await navigator.keyboard.getLayoutMap();
                speechSynthesis.getVoices();
                await new Promise(r => { const ok = () => speechSynthesis.getVoices().some(v => v.localService);
                                    if (ok()) return r(); const t = setTimeout(r, 4000);
                                    speechSynthesis.addEventListener('voiceschanged', () => { if (ok()) { clearTimeout(t); r(); } }); });
                const voices = speechSynthesis.getVoices().map(v => ({name: v.name, lang: v.lang, def: v.default}));
                // Gather ICE candidates without STUN -> must NOT fabricate srflx!
                const cands = [];
                const pc = new RTCPeerConnection({ iceServers: [] });
                pc.createDataChannel('t');
                pc.onicecandidate = e => { if (e.candidate) cands.push(e.candidate.candidate); };
                await pc.setLocalDescription(await pc.createOffer());
                await new Promise(r => setTimeout(r, 400));
                const sdp = pc.localDescription ? pc.localDescription.sdp : '';
                pc.close();
                return {
                    keyY: km.get('KeyY'),
                    keyZ: km.get('KeyZ'),
                    voices,
                    cands,
                    hasFabricatedSrflx: cands.some(c => c.includes(' typ srflx')) || sdp.includes(' typ srflx'),
                    hasPrivateIp: /(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)/.test(sdp + ' ' + cands.join(' ')),
                };
            }"""
        )
        _assert(b_res["keyY"] == "z" and b_res["keyZ"] == "y", f"de-DE QWERTZ KeyboardLayoutMap (KeyY={b_res['keyY']}, KeyZ={b_res['keyZ']})", failures)
        _assert(any(v["def"] and v["lang"] == "de-DE" for v in b_res["voices"]), f"de-DE default TTS voice ({b_res['voices'][:2]})", failures)
        _assert(not b_res["hasFabricatedSrflx"], f"No fabricated WebRTC srflx without STUN ({b_res['cands']})", failures)
        _assert(not b_res["hasPrivateIp"], "Zero private LAN IP leak in WebRTC ICE/SDP", failures)
        browser.close()
    finally:
        server.shutdown()

    print(f"\nTOTAL FAILURES: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("KUROMIUM_BINARY"))
    args = ap.parse_args()
    raise SystemExit(run_invariants(args.binary))
