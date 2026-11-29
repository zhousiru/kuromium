#!/usr/bin/env python3
"""Widevine end-to-end check (optional suite: run_all.py --include-widevine).

Needs a user-provided Widevine CDM (KUROMIUM_WIDEVINE_CDM=<dir with manifest.json>,
or WidevineCdm/ next to the binary or in ~/.kuromium). Verifies
requestMediaKeySystemAccess('com.widevine.alpha') + createMediaKeys() in a
non-persistent (Playwright incognito) context and in a persistent profile on its
first and second launch. Kuromium never ships the CDM.
"""
import argparse
import http.server
import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))
import kuromium  # noqa: E402
from kuromium.widevine import resolve_widevine_cdm_dir  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
PAGE=b"<!doctype html><title>t</title>x"
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type","text/html"); self.send_header("Content-Length",str(len(PAGE))); self.end_headers(); self.wfile.write(PAGE)
srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{srv.server_address[1]}/w"
JS="""async () => {
  const cfg = [{ initDataTypes: ['cenc'], videoCapabilities: [{ contentType: 'video/mp4; codecs="avc1.42E01E"' }],
                 audioCapabilities: [{ contentType: 'audio/mp4; codecs="mp4a.40.2"' }] }];
  try { const a = await navigator.requestMediaKeySystemAccess('com.widevine.alpha', cfg);
        const k = await a.createMediaKeys(); const s = k.createSession();
        return { ok: true, ks: a.keySystem, robust: (await navigator.requestMediaKeySystemAccess('com.widevine.alpha',
                 [{ videoCapabilities: [{ contentType: 'video/mp4; codecs="avc1.42E01E"', robustness: 'SW_SECURE_DECODE' }] }]).then(() => true, () => false)),
                 session: typeof s.generateRequest };
  } catch (e) { return { ok: false, err: e.name + ': ' + e.message }; } }"""
ap = argparse.ArgumentParser()
ap.add_argument("--binary", required=True)
args = ap.parse_args()
if resolve_widevine_cdm_dir(args.binary) is None:
    sys.exit("FAIL: no Widevine CDM found (set KUROMIUM_WIDEVINE_CDM)")
out = {}
with sync_playwright() as p:
    b = kuromium.launch(p, executable_path=args.binary, headless=True, os_name="windows", seed=999)
    pg = b.new_page(); pg.goto(url); out["non_persistent"] = pg.evaluate(JS); b.close()
    with tempfile.TemporaryDirectory() as prof:
        for run in (1, 2):
            ctx = kuromium.launch_persistent_context(p, prof, executable_path=args.binary, headless=True, os_name="windows", seed=999)
            pg = ctx.pages[0] if ctx.pages else ctx.new_page(); pg.goto(url)
            out[f"persistent_launch{run}"] = pg.evaluate(JS); ctx.close()
print(json.dumps(out, indent=1))
bad = [k for k, v in out.items() if not (v.get("ok") and v.get("ks") == "com.widevine.alpha")]
print(f"TOTAL FAILURES: {len(bad)}" + (f" ({', '.join(bad)})" if bad else ""))
sys.exit(1 if bad else 0)
