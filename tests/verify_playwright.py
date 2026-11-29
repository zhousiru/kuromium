#!/usr/bin/env python3
"""Playwright smoke & Milestone 1-4 stealth verification suite for Kuromium."""

from __future__ import annotations

import argparse
import http.server
import json
import re
import sys
import threading
from playwright.sync_api import sync_playwright


class _CaptureHandler(http.server.BaseHTTPRequestHandler):
    captured_headers: dict[str, str] = {}

    def do_GET(self) -> None:
        if self.path == "/probe":
            _CaptureHandler.captured_headers = {
                k.lower(): v for k, v in self.headers.items()
            }
            body = b"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>Kuromium Probe</title></head>
<body>
  <h1 id="title">Kuromium M3+M4 Probe</h1>
  <div id="rect-box" style="width:123px;height:45px;font-family:Arial,sans-serif;">Hello Kuromium</div>
</body>
</html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header(
                "Accept-CH",
                "Sec-CH-UA-Platform-Version, Sec-CH-UA-Arch, Sec-CH-UA-Bitness, Sec-CH-UA-Full-Version-List",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


LAN_IP_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")


def run_audio_fp(page) -> float:
    return page.evaluate(
        """async () => {
          const ctx = new OfflineAudioContext(1, 4410, 44100);
          const osc = ctx.createOscillator();
          osc.type = 'triangle';
          osc.frequency.value = 10000;
          const comp = ctx.createDynamicsCompressor();
          osc.connect(comp);
          comp.connect(ctx.destination);
          osc.start(0);
          const buf = await ctx.startRendering();
          const data = buf.getChannelData(0);
          let sum = 0;
          for (let i = 450; i < 4410; i++) sum += Math.abs(data[i]);
          return sum;
        }"""
    )


def run_webrtc_probe(page) -> dict:
    return page.evaluate(
        """async () => {
          const pc = new RTCPeerConnection({ iceServers: [] });
          const candidates = [];
          pc.createDataChannel('probe');
          pc.onicecandidate = (e) => {
            if (e.candidate && e.candidate.candidate) {
              candidates.push(e.candidate.candidate);
            }
          };
          const offer = await pc.createOffer();
          await pc.setLocalDescription(offer);
          await new Promise((r) => setTimeout(r, 400));
          const sdp = pc.localDescription ? pc.localDescription.sdp : '';
          pc.close();
          return { candidates, sdp };
        }"""
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True, help="Path to kuromium or chrome binary")
    parser.add_argument("--extra-arg", action="append", default=[], help="Extra launch args")
    args = parser.parse_args()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base_args = [
        "--headless=new",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--enable-unsafe-webgpu",
        "--enable-features=Vulkan",
        "--use-webgpu-adapter=swiftshader",
        "--kuromium-seed=123456789",
        *args.extra_arg,
    ]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=args.binary,
                headless=True,
                ignore_default_args=["--enable-automation"],
                args=base_args,
            )
            context = browser.new_context(viewport={"width": 1280, "height": 720})
            page = context.new_page()

            page.goto(f"http://127.0.0.1:{port}/probe", wait_until="domcontentloaded")
            page.goto(f"http://127.0.0.1:{port}/probe", wait_until="domcontentloaded")

            results = page.evaluate(
                """async () => {
                  const video = document.createElement('video');
                  const canvas = document.createElement('canvas');
                  const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
                  let glVendor = null, glRenderer = null, glMaxTex = null, glMaxVUniforms = null, glExtCount = 0, glMaxViewport = null, glPointRange = null, glLodBias = null, glMaxVBlocks = null, glMaxElemIdx = null;
                  if (gl) {
                    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                    glVendor = dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR);
                    glRenderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
                    glMaxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
                    glMaxVUniforms = gl.getParameter(gl.MAX_VERTEX_UNIFORM_VECTORS);
                    glMaxViewport = Array.from(gl.getParameter(gl.MAX_VIEWPORT_DIMS) || []);
                    glPointRange = Array.from(gl.getParameter(gl.ALIASED_POINT_SIZE_RANGE) || []);
                    glLodBias = gl.getParameter(gl.MAX_TEXTURE_LOD_BIAS);
                    glMaxVBlocks = gl.getParameter(gl.MAX_VERTEX_UNIFORM_BLOCKS);
                    glMaxElemIdx = gl.getParameter(gl.MAX_ELEMENT_INDEX);
                    glExtCount = (gl.getSupportedExtensions() || []).length;
                  }

                  let webgpu = null;
                  if (navigator.gpu) {
                    const adapter = await navigator.gpu.requestAdapter();
                    if (adapter) {
                      const info = adapter.info;
                      webgpu = {
                        vendor: info.vendor,
                        architecture: info.architecture,
                        device: info.device,
                        description: info.description,
                        isFallbackAdapter: info.isFallbackAdapter,
                        maxTextureDimension2D: adapter.limits.maxTextureDimension2D,
                      };
                    }
                  }

                  // Canvas solid-fill canary + determinism
                  const canary = document.createElement('canvas');
                  canary.width = 16; canary.height = 16;
                  const cctx = canary.getContext('2d');
                  cctx.fillStyle = '#ff0000';
                  cctx.fillRect(0, 0, 16, 16);
                  const cdata = cctx.getImageData(0, 0, 16, 16).data;
                  let canaryPure = true;
                  for (let i = 0; i < cdata.length; i += 4) {
                    if (cdata[i] !== 255 || cdata[i+1] !== 0 || cdata[i+2] !== 0 || cdata[i+3] !== 255) {
                      canaryPure = false;
                      break;
                    }
                  }

                  function drawRichCanvas() {
                    const c = document.createElement('canvas');
                    c.width = 120; c.height = 40;
                    const ctx = c.getContext('2d');
                    const grad = ctx.createLinearGradient(0, 0, 120, 40);
                    grad.addColorStop(0, '#123456');
                    grad.addColorStop(1, '#abcdef');
                    ctx.fillStyle = grad;
                    ctx.fillRect(0, 0, 120, 40);
                    ctx.fillStyle = '#f60';
                    ctx.font = '16px Arial';
                    ctx.fillText('Kuromium FP!', 8, 26);
                    return c;
                  }
                  const rich1 = drawRichCanvas();
                  const dataUrl1 = rich1.toDataURL('image/png');
                  const dataUrl2 = drawRichCanvas().toDataURL('image/png');
                  const img1 = rich1.getContext('2d').getImageData(0, 0, 120, 40);
                  const roundtripCanvas = document.createElement('canvas');
                  roundtripCanvas.width = 120; roundtripCanvas.height = 40;
                  roundtripCanvas.getContext('2d').putImageData(img1, 0, 0);
                  const dataUrlRoundtrip = roundtripCanvas.toDataURL('image/png');

                  // Font gate width test (blocked Linux font falls back identically to monospace)
                  const fc = document.createElement('canvas').getContext('2d');
                  fc.font = '48px monospace';
                  const monoW = fc.measureText('mmmmmmmmmmlli').width;
                  fc.font = '48px "Liberation Sans", monospace';
                  const libSansW = fc.measureText('mmmmmmmmmmlli').width;
                  let localLibMonoLoaded = false;
                  try {
                    const ff = new FontFace('probeLibMono', 'local("Liberation Mono")');
                    await ff.load();
                    localLibMonoLoaded = true;
                  } catch (e) {
                    localLibMonoLoaded = false;
                  }
                  let localWinFontsLoaded = [];
                  for (const fname of ['Arial', 'Calibri', 'Segoe UI', 'Times New Roman', 'Consolas']) {
                    try {
                      const ff = new FontFace('probe_' + fname.replace(/\\s+/g, ''), `local("${fname}")`);
                      await ff.load();
                      localWinFontsLoaded.push(fname);
                    } catch (e) {}
                  }

                  // CSS System color ActiveText (Windows COLOR_HOTLIGHT = rgb(0, 102, 204))
                  const colorProbe = document.createElement('span');
                  colorProbe.style.color = 'ActiveText';
                  colorProbe.style.font = 'menu';
                  document.body.appendChild(colorProbe);
                  const csProbe = getComputedStyle(colorProbe);
                  const activeTextColor = csProbe.color;
                  const menuFontFamily = csProbe.fontFamily;
                  const menuFontSize = csProbe.fontSize;
                  colorProbe.remove();

                  // Native Blob line endings (Windows CRLF => size 4)
                  const nativeBlobSize = new Blob(['a\\nb'], { endings: 'native' }).size;

                  // WebShare presence on Windows/macOS persona
                  const webShare = {
                    hasShare: typeof navigator.share === 'function',
                    hasCanShare: typeof navigator.canShare === 'function',
                    canShareSample: typeof navigator.canShare === 'function'
                      ? navigator.canShare({ title: 'Test', text: 'Hello', url: 'https://example.com' })
                      : false,
                  };

                  // AudioContext hardware parity
                  let audioCtxInfo = null;
                  try {
                    const actx = new AudioContext();
                    audioCtxInfo = {
                      sampleRate: actx.sampleRate,
                      baseLatency: actx.baseLatency,
                      outputLatency: actx.outputLatency,
                      maxChannelCount: actx.destination.maxChannelCount,
                    };
                    await actx.close();
                  } catch (e) {}

                  // Silent speechSynthesis.speak() simulation (start -> end without error)
                  const speechSpeak = await new Promise((resolve) => {
                    if (!window.speechSynthesis) return resolve({ ok: false });
                    const u = new SpeechSynthesisUtterance('hi');
                    let started = false, ended = false, errored = false;
                    const t = setTimeout(() => resolve({ started, ended, errored, timeout: true }), 2000);
                    u.onstart = () => { started = true; };
                    u.onerror = () => { errored = true; clearTimeout(t); resolve({ started, ended, errored }); };
                    u.onend = () => { ended = true; clearTimeout(t); resolve({ started, ended, errored }); };
                    window.speechSynthesis.speak(u);
                  });

                  // IPC flooding protection check (Chromium silently throttles replaceState past ~100/10s)
                  let ipcFloodThrottled = false;
                  try {
                    for (let i = 0; i < 300; i++) {
                      history.replaceState(null, '', '#p' + i);
                    }
                    ipcFloodThrottled = location.hash !== '#p299';
                  } catch (e) {
                    ipcFloodThrottled = true;
                  }
                  history.replaceState(null, '', '/probe');

                  // ClientRects stability
                  const box = document.getElementById('rect-box');
                  const r1 = box.getBoundingClientRect();
                  const r2 = box.getBoundingClientRect();

                  // Runtime.enable traps
                  let prepareStackTraceTriggered = false;
                  const origPrepare = Error.prepareStackTrace;
                  Error.prepareStackTrace = () => { prepareStackTraceTriggered = true; return ''; };
                  console.debug(new Error('trap1'));
                  Error.prepareStackTrace = origPrepare;

                  let ownGetterTriggered = false;
                  const err2 = new Error('trap2');
                  Object.defineProperty(err2, 'stack', { get() { ownGetterTriggered = true; return ''; } });
                  console.debug(err2);

                  let protoGetterTriggered = false;
                  console.debug(Object.create({ get stack() { protoGetterTriggered = true; return ''; } }));

                  const uaDataHigh = navigator.userAgentData
                    ? await navigator.userAgentData.getHighEntropyValues([
                        'architecture', 'bitness', 'model', 'platform',
                        'platformVersion', 'fullVersionList', 'wow64'
                      ])
                    : null;

                  // M3: SpeechSynthesis, MediaDevices, Screen, Window chrome, Media queries, Notification
                  const voices = (window.speechSynthesis ? window.speechSynthesis.getVoices() : []).map(v => v.name);
                  const mediaDevices = navigator.mediaDevices
                    ? (await navigator.mediaDevices.enumerateDevices()).map(d => d.kind)
                    : [];

                  const screenInfo = {
                    width: screen.width,
                    height: screen.height,
                    availWidth: screen.availWidth,
                    availHeight: screen.availHeight,
                    colorDepth: screen.colorDepth,
                    dpr: window.devicePixelRatio,
                    innerWidth: window.innerWidth,
                    innerHeight: window.innerHeight,
                    outerWidth: window.outerWidth,
                    outerHeight: window.outerHeight,
                    pointerFine: window.matchMedia('(pointer: fine)').matches,
                    hoverHover: window.matchMedia('(hover: hover)').matches,
                    deviceWidthMatches: window.matchMedia(`(device-width: ${screen.width}px)`).matches,
                    deviceHeightMatches: window.matchMedia(`(device-height: ${screen.height}px)`).matches,
                    activeTextColor,
                    menuFontFamily,
                    menuFontSize,
                    nativeBlobSize,
                    webShare,
                    audioCtxInfo,
                    speechSpeak,
                    ipcFloodThrottled,
                    notificationPermission: typeof Notification !== 'undefined' ? Notification.permission : null,
                  };

                  // Worker parity
                  const workerCode = `
                    self.onmessage = async () => {
                      const high = self.navigator.userAgentData
                        ? await self.navigator.userAgentData.getHighEntropyValues(['platform', 'architecture', 'bitness'])
                        : null;
                      let wGlRenderer = null;
                      try {
                        const oc = new OffscreenCanvas(16, 16);
                        const gl = oc.getContext('webgl');
                        if (gl) {
                          const dbg = gl.getExtension('WEBGL_debug_renderer_info');
                          wGlRenderer = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : null;
                        }
                      } catch (e) {}
                      self.postMessage({
                        userAgent: self.navigator.userAgent,
                        platform: self.navigator.platform,
                        hardwareConcurrency: self.navigator.hardwareConcurrency,
                        deviceMemory: self.navigator.deviceMemory,
                        languages: Array.from(self.navigator.languages || []),
                        uaDataPlatform: high ? high.platform : null,
                        tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                        glRenderer: wGlRenderer,
                      });
                    };
                  `;
                  const workerUrl = URL.createObjectURL(new Blob([workerCode], { type: 'application/javascript' }));
                  const workerInfo = await new Promise((resolve, reject) => {
                    const w = new Worker(workerUrl);
                    w.onmessage = (e) => { w.terminate(); URL.revokeObjectURL(workerUrl); resolve(e.data); };
                    w.onerror = (e) => { w.terminate(); reject(e.message || 'worker error'); };
                    w.postMessage('go');
                  });

                  return {
                    title: document.querySelector('h1')?.textContent,
                    userAgent: navigator.userAgent,
                    platform: navigator.platform,
                    hardwareConcurrency: navigator.hardwareConcurrency,
                    deviceMemory: navigator.deviceMemory,
                    languages: Array.from(navigator.languages || []),
                    webdriver: navigator.webdriver,
                    pluginsCount: navigator.plugins.length,
                    uaDataBrands: navigator.userAgentData ? navigator.userAgentData.brands : null,
                    uaDataPlatform: navigator.userAgentData ? navigator.userAgentData.platform : null,
                    uaDataHigh,
                    tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
                    workerInfo,
                    cdpLeaks: { prepareStackTraceTriggered, ownGetterTriggered, protoGetterTriggered },
                    h264: video.canPlayType('video/mp4; codecs="avc1.42E01E"'),
                    aac: video.canPlayType('audio/mp4; codecs="mp4a.40.2"'),
                    webgl: { available: Boolean(gl), vendor: glVendor, renderer: glRenderer, maxTex: glMaxTex, maxVUniforms: glMaxVUniforms, maxViewport: glMaxViewport, pointRange: glPointRange, lodBias: glLodBias, maxVBlocks: glMaxVBlocks, maxElemIdx: glMaxElemIdx, extCount: glExtCount },
                    webgpu,
                    canvas: { canaryPure, canvasStable: dataUrl1 === dataUrl2, roundtripIdempotent: dataUrl1 === dataUrlRoundtrip, dataUrlHashHint: dataUrl1.slice(-32) },
                    fontGateBlockedLibSans: Math.abs(monoW - libSansW) < 0.01,
                    localLibMonoLoaded,
                    localWinFontsLoaded,
                    intlLocale: Intl.DateTimeFormat().resolvedOptions().locale,
                    rect: { width: r1.width, height: r1.height, stable: r1.width === r2.width && Math.abs(r1.width - 123) < 0.01 },
                    voices,
                    mediaDevices,
                    screenInfo,
                  };
                }"""
            )

            audio1 = run_audio_fp(page)
            audio2 = run_audio_fp(page)
            rtc_default = run_webrtc_probe(page)

            # Second origin (localhost) -> secure context for Notification + cross-origin Canvas/Audio unlinkability
            page.goto(f"http://localhost:{port}/probe", wait_until="domcontentloaded")
            other_canvas = page.evaluate(
                """() => {
                  const c = document.createElement('canvas');
                  c.width = 120; c.height = 40;
                  const ctx = c.getContext('2d');
                  const grad = ctx.createLinearGradient(0, 0, 120, 40);
                  grad.addColorStop(0, '#123456');
                  grad.addColorStop(1, '#abcdef');
                  ctx.fillStyle = grad;
                  ctx.fillRect(0, 0, 120, 40);
                  ctx.fillStyle = '#f60';
                  ctx.font = '16px Arial';
                  ctx.fillText('Kuromium FP!', 8, 26);
                  return {
                    hashHint: c.toDataURL('image/png').slice(-32),
                    notificationPermission: typeof Notification !== 'undefined' ? Notification.permission : null,
                  };
                }"""
            )
            audio_other = run_audio_fp(page)

            results["canvas"]["crossOriginDistinct"] = (
                other_canvas["hashHint"] != results["canvas"]["dataUrlHashHint"]
            )
            results["screenInfo"]["localhostNotificationPermission"] = other_canvas["notificationPermission"]
            results["audio"] = {
                "sum1": audio1,
                "sum2": audio2,
                "otherOriginSum": audio_other,
                "stable": audio1 == audio2 and audio1 > 0,
                "crossOriginDistinct": audio1 != audio_other,
            }
            results["webrtcDefault"] = {
                "candidateCount": len(rtc_default["candidates"]),
                "lanIpLeaked": bool(LAN_IP_RE.search(rtc_default["sdp"] + " " + " ".join(rtc_default["candidates"]))),
            }
            browser.close()

            # Second launch with spoofed WebRTC exit IP + non-US locale (ja-JP) + native Geolocation
            # + opt-in audio noise verification
            browser2 = p.chromium.launch(
                executable_path=args.binary,
                headless=True,
                ignore_default_args=["--enable-automation"],
                args=[
                    *base_args,
                    "--kuromium-webrtc-ip=203.0.113.42",
                    "--kuromium-languages=ja-JP,ja,en",
                    "--kuromium-geo=35.6762,139.6503,30",
                    "--kuromium-audio-noise=on",
                ],
            )
            ctx2 = browser2.new_context(permissions=["geolocation"])
            page2 = ctx2.new_page()
            page2.goto(f"http://localhost:{port}/probe", wait_until="domcontentloaded")
            audio_optin_localhost = run_audio_fp(page2)
            page2.goto(f"http://127.0.0.1:{port}/probe", wait_until="domcontentloaded")
            audio_optin_127 = run_audio_fp(page2)
            page2.goto(f"http://localhost:{port}/probe", wait_until="domcontentloaded")
            rtc_spoof = run_webrtc_probe(page2)
            joined_spoof = rtc_spoof["sdp"] + "\n" + "\n".join(rtc_spoof["candidates"])
            results["audioOptIn"] = {
                "localhostSum": audio_optin_localhost,
                "loopbackSum": audio_optin_127,
                "crossOriginDistinct": audio_optin_localhost != audio_optin_127,
            }
            results["webrtcSpoofed"] = {
                "candidateCount": len(rtc_spoof["candidates"]),
                "hasFabricatedSrflx": "typ srflx" in joined_spoof,
                "lanIpLeaked": bool(LAN_IP_RE.search(joined_spoof)),
            }
            results["localeCoherence"] = page2.evaluate(
                """async () => {
                  const storageQuota = navigator.storage ? (await navigator.storage.estimate()).quota : 0;
                  let webkitTempQuota = 0;
                  if (navigator.webkitTemporaryStorage && navigator.webkitTemporaryStorage.queryUsageAndQuota) {
                    webkitTempQuota = await new Promise((resolve) => {
                      navigator.webkitTemporaryStorage.queryUsageAndQuota((u, q) => resolve(q), () => resolve(0));
                    });
                  }
                  return {
                    navigatorLanguages: Array.from(navigator.languages || []),
                    intlLocale: Intl.DateTimeFormat().resolvedOptions().locale,
                    storageQuota,
                    webkitTempQuota,
                  };
                }"""
            )
            results["geolocation"] = page2.evaluate(
                """() => new Promise((resolve) => {
                  navigator.geolocation.getCurrentPosition(
                    (pos) => resolve({
                      lat: pos.coords.latitude,
                      lon: pos.coords.longitude,
                      acc: pos.coords.accuracy,
                    }),
                    (err) => resolve({ error: err.code, message: err.message }),
                    { timeout: 4000 }
                  );
                })"""
            )
            browser2.close()
    finally:
        server.shutdown()

    results["httpHeaders"] = {
        k: v
        for k, v in _CaptureHandler.captured_headers.items()
        if k in ("user-agent", "accept-language", "sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform")
    }
    print(json.dumps(results, indent=2, ensure_ascii=False))

    failures: list[str] = []

    # M1 assertions
    if results.get("webdriver") is not False:
        failures.append("webdriver !== false")
    if "HeadlessChrome" in str(results.get("userAgent", "")):
        failures.append("HeadlessChrome leaked")
    if results.get("platform") != "Win32" or results.get("uaDataPlatform") != "Windows":
        failures.append("Platform/UA-CH mismatch")
    if any((results.get("cdpLeaks") or {}).values()):
        failures.append(f"CDP Runtime.enable leak: {results.get('cdpLeaks')!r}")
    w = results.get("workerInfo") or {}
    for k in ("userAgent", "platform", "hardwareConcurrency", "deviceMemory", "languages", "tz"):
        if w.get(k) != results.get(k):
            failures.append(f"Worker {k} mismatch")

    # M2 assertions
    gl = results.get("webgl") or {}
    if not gl.get("available") or "SwiftShader" in str(gl.get("renderer", "")):
        failures.append(f"WebGL spoof failed: {gl!r}")
    if gl.get("maxViewport") != [32767, 32767] or gl.get("pointRange") != [1, 1024] or gl.get("lodBias") != 2 or gl.get("maxVBlocks") != 12 or gl.get("maxElemIdx") != 4294967294:
        failures.append(f"WebGL D3D11 parameter coherence failed: {gl!r}")
    if w.get("glRenderer") != gl.get("renderer"):
        failures.append("Worker OffscreenCanvas WebGL mismatch")
    wgpu = results.get("webgpu")
    if wgpu is not None and (wgpu.get("isFallbackAdapter") is not False or "swiftshader" in str(wgpu.get("description", "")).lower()):
        failures.append(f"WebGPU spoof failed: {wgpu!r}")
    cv = results.get("canvas") or {}
    if not (cv.get("canaryPure") and cv.get("canvasStable") and cv.get("roundtripIdempotent") and cv.get("crossOriginDistinct")):
        failures.append(f"Canvas checks failed: {cv!r}")
    if not results.get("fontGateBlockedLibSans"):
        failures.append("FontCache did not block Linux Liberation Sans under Windows persona")
    if results.get("localLibMonoLoaded"):
        failures.append("FontFace local('Liberation Mono') should be blocked under Windows persona")
    if len(results.get("localWinFontsLoaded") or []) < 5:
        failures.append(f"Expected bundled Windows local() fonts to resolve, got {results.get('localWinFontsLoaded')!r}")
    if not (results.get("rect") or {}).get("stable"):
        failures.append("ClientRects unstable")

    # M3 assertions
    aud = results.get("audio") or {}
    if not (aud.get("stable") and not aud.get("crossOriginDistinct")):
        failures.append(f"Default stock Audio determinism check failed (expected noise OFF by default): {aud!r}")
    aud_opt = results.get("audioOptIn") or {}
    if not aud_opt.get("crossOriginDistinct"):
        failures.append(f"Opt-in --kuromium-audio-noise=on cross-origin distinction failed: {aud_opt!r}")
    if len(results.get("voices") or []) < 3:
        failures.append(f"Expected OS-authentic speechSynthesis voices, got {results.get('voices')!r}")
    md = results.get("mediaDevices") or []
    if "audioinput" not in md or "audiooutput" not in md:
        failures.append(f"Expected desktop mediaDevices (mic + speakers; camera follows persona.hasWebcam), got {md!r}")
    sc = results.get("screenInfo") or {}
    taskbar_h = sc.get("height", 0) - sc.get("availHeight", 0)
    if not (32 <= taskbar_h <= 64):
        failures.append(f"Screen availHeight taskbar inset out of Windows 10/11 range (32..64): {sc!r}")
    if not (sc.get("outerWidth", 0) > sc.get("innerWidth", 0) and sc.get("outerHeight", 0) > sc.get("innerHeight", 0)):
        failures.append(f"outerWidth/outerHeight <= inner: {sc!r}")
    if not (sc.get("pointerFine") and sc.get("hoverHover")):
        failures.append(f"CSS pointer/hover media queries wrong: {sc!r}")
    if not (sc.get("deviceWidthMatches") and sc.get("deviceHeightMatches")):
        failures.append(f"CSS device-width/height media query mismatch: {sc!r}")
    if sc.get("activeTextColor") != "rgb(0, 102, 204)":
        failures.append(f"CSS ActiveText color mismatch for Windows persona: {sc.get('activeTextColor')!r}")
    if "Segoe UI" not in str(sc.get("menuFontFamily", "")) or sc.get("menuFontSize") != "12px":
        failures.append(f"CSS2 system font menu mismatch: {sc.get('menuFontFamily')!r} {sc.get('menuFontSize')!r}")
    if sc.get("nativeBlobSize") != 4:
        failures.append(f"Native Blob CRLF line endings failed for Windows persona: size={sc.get('nativeBlobSize')!r}")
    ws = sc.get("webShare") or {}
    if not (ws.get("hasShare") and ws.get("hasCanShare") and ws.get("canShareSample")):
        failures.append(f"WebShare missing under Windows persona: {ws!r}")
    ac = sc.get("audioCtxInfo") or {}
    if not (ac.get("baseLatency", 0) > 0 and ac.get("outputLatency", 0) > 0 and ac.get("maxChannelCount") == 2):
        failures.append(f"AudioContext hardware parity failed: {ac!r}")
    sp = sc.get("speechSpeak") or {}
    if not (sp.get("started") and sp.get("ended") and not sp.get("errored")):
        failures.append(f"speechSynthesis.speak() silent simulation failed: {sp!r}")
    if not sc.get("ipcFloodThrottled"):
        failures.append("IPC flooding protection should remain enabled (history.replaceState not throttled)")
    if sc.get("localhostNotificationPermission") != "default":
        failures.append(f"Notification.permission !== 'default': {sc.get('localhostNotificationPermission')!r}")
    loc = results.get("localeCoherence") or {}
    if not str(loc.get("intlLocale", "")).startswith("ja"):
        failures.append(f"Intl locale did not match --kuromium-languages=ja-JP: {loc!r}")
    # real Chrome 158 reports the upstream static quota (kStaticStorageQuota).
    if not 0 < int(loc.get("storageQuota", 0)) <= 10737418240 + 2**30:
        failures.append(f"Storage quota should be the upstream static quota: {loc!r}")
    if int(loc.get("webkitTempQuota", 0)) != int(loc.get("storageQuota", 0)):
        failures.append(f"webkitTemporaryStorage quota mismatch: {loc!r}")
    al = str((results.get("httpHeaders") or {}).get("accept-language", ""))
    if not al.startswith("ja-JP,ja"):
        failures.append(f"HTTP Accept-Language mismatch: {al!r}")
    geo = results.get("geolocation") or {}
    if abs(float(geo.get("lat", 0)) - 35.6762) > 0.01 or abs(float(geo.get("lon", 0)) - 139.6503) > 0.01:
        failures.append(f"Native C++ Geolocation spoof failed: {geo!r}")

    # M4 assertions
    if (results.get("webrtcDefault") or {}).get("lanIpLeaked"):
        failures.append(f"WebRTC default leaked LAN IP: {results.get('webrtcDefault')!r}")
    if (results.get("webrtcSpoofed") or {}).get("lanIpLeaked"):
        failures.append(f"WebRTC spoofed leaked LAN IP: {results.get('webrtcSpoofed')!r}")
    if (results.get("webrtcSpoofed") or {}).get("hasFabricatedSrflx"):
        failures.append(f"WebRTC must not fabricate srflx without STUN: {results.get('webrtcSpoofed')!r}")

    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1

    print("PASS: All Milestone 1 + 2 + 3 + 4 Playwright assertions passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
