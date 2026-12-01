#!/usr/bin/env python3
"""Windows Hello passkeys (ci/invariants.yml: windows-hello-passkeys-*).

Runs fully offline against a loopback relying party on http://localhost. Usage:
    python3 tests/verify_passkeys.py --binary /path/to/kuromium
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import http.server
import struct
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from playwright.async_api import async_playwright
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sdk" / "python"))
import kuromium  # noqa: E402

PAGE = b"<!doctype html><html><head><meta charset=utf-8><title>rp</title></head><body><input id=u autocomplete='username webauthn'></body></html>"

# Page-side relying party: create/get with a fixed option set, plus signature checks
# with WebCrypto against the public key returned at registration.
RP_JS = r"""
(() => {
  const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const unb64u = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  const rnd = (n) => crypto.getRandomValues(new Uint8Array(n));
  const err = (e) => ({ ok: false, name: e && e.name, message: String(e && e.message) });
  // DER ECDSA signature -> raw r||s (WebCrypto format).
  const derToRaw = (der) => {
    let i = 2; const parts = [];
    for (let k = 0; k < 2; k++) {
      i++; const len = der[i++]; let v = der.slice(i, i + len); i += len;
      while (v.length > 32 && v[0] === 0) v = v.slice(1);
      const out = new Uint8Array(32); out.set(v, 32 - v.length); parts.push(out);
    }
    const raw = new Uint8Array(64); raw.set(parts[0]); raw.set(parts[1], 32); return raw;
  };
  window.__rp = {
    keys: {},
    async create(opts = {}) {
      const t0 = performance.now();
      try {
        const c = await navigator.credentials.create({ publicKey: Object.assign({
          rp: { id: location.hostname, name: 'Kuromium RP' },
          user: { id: rnd(16), name: 'alice@example.test', displayName: 'Alice' },
          challenge: rnd(32), pubKeyCredParams: [{ type: 'public-key', alg: -7 }, { type: 'public-key', alg: -257 }],
          authenticatorSelection: { authenticatorAttachment: 'platform', residentKey: 'required', userVerification: 'required' },
          attestation: 'none', timeout: 60000, extensions: { credProps: true } }, opts) });
        const r = c.response;
        this.keys[c.id] = { spki: b64u(r.getPublicKey()), alg: r.getPublicKeyAlgorithm() };
        return { ok: true, ms: performance.now() - t0, id: c.id, attachment: c.authenticatorAttachment,
                 transports: r.getTransports(), alg: r.getPublicKeyAlgorithm(), ext: c.getClientExtensionResults(),
                 attObj: b64u(r.attestationObject), clientData: new TextDecoder().decode(r.clientDataJSON) };
      } catch (e) { return Object.assign(err(e), { ms: performance.now() - t0 }); }
    },
    async get(allow, mediation, abortable) {
      const t0 = performance.now();
      try {
        const o = { publicKey: { challenge: rnd(32), rpId: location.hostname, userVerification: 'required', timeout: 60000,
                                 allowCredentials: (allow || []).map(id => ({ type: 'public-key', id: unb64u(id) })) } };
        if (mediation) o.mediation = mediation;
        if (abortable) { window.__ac = new AbortController(); o.signal = window.__ac.signal; }
        const c = await navigator.credentials.get(o);
        const r = c.response;
        const ad = new Uint8Array(r.authenticatorData);
        const cdHash = new Uint8Array(await crypto.subtle.digest('SHA-256', r.clientDataJSON));
        const signed = new Uint8Array(ad.length + 32); signed.set(ad); signed.set(cdHash, ad.length);
        let verified = null;
        const k = this.keys[c.id];
        if (k && k.alg === -7) {
          const key = await crypto.subtle.importKey('spki', unb64u(k.spki), { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']);
          verified = await crypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, key, derToRaw(new Uint8Array(r.signature)), signed);
        }
        return { ok: true, ms: performance.now() - t0, id: c.id, attachment: c.authenticatorAttachment,
                 flags: ad[32], counter: (ad[33] << 24 | ad[34] << 16 | ad[35] << 8 | ad[36]) >>> 0, adLen: ad.length,
                 userHandle: r.userHandle ? b64u(r.userHandle) : null, verified };
      } catch (e) { return Object.assign(err(e), { ms: performance.now() - t0 }); }
    },
    async caps() {
      return { uvpaa: await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable(),
               cma: await PublicKeyCredential.isConditionalMediationAvailable(),
               caps: await PublicKeyCredential.getClientCapabilities() };
    },
  };
})();
"""


class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def _b64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _cbor(b: bytes, i: int = 0):
    ib = b[i]
    mt, ai = ib >> 5, ib & 31
    i += 1
    if ai < 24:
        v = ai
    elif ai == 24:
        v = b[i]; i += 1
    elif ai == 25:
        v = struct.unpack(">H", b[i:i + 2])[0]; i += 2
    elif ai == 26:
        v = struct.unpack(">I", b[i:i + 4])[0]; i += 4
    else:
        v = struct.unpack(">Q", b[i:i + 8])[0]; i += 8
    if mt == 0:
        return v, i
    if mt == 1:
        return -1 - v, i
    if mt == 2:
        return bytes(b[i:i + v]), i + v
    if mt == 3:
        return b[i:i + v].decode(), i + v
    if mt == 4:
        out = []
        for _ in range(v):
            x, i = _cbor(b, i); out.append(x)
        return out, i
    if mt == 5:
        out = {}
        for _ in range(v):
            k, i = _cbor(b, i); x, i = _cbor(b, i); out[k] = x
        return out, i
    return {20: False, 21: True, 22: None}.get(v, v), i


def decode_attestation(att_b64: str) -> dict:
    att, _ = _cbor(_b64u(att_b64))
    ad = att["authData"]
    flags = ad[32]
    aaguid = str(uuid.UUID(bytes=bytes(ad[37:53])))
    n = struct.unpack(">H", ad[53:55])[0]
    key, _ = _cbor(ad, 55 + n)
    return {"fmt": att["fmt"], "attStmt": att["attStmt"], "flags": flags, "counter": struct.unpack(">I", ad[33:37])[0],
            "aaguid": aaguid, "credIdLen": n, "coseAlg": key.get(3), "keys": list(att.keys())}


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
    url = f"http://localhost:{srv.server_address[1]}/rp"

    def open_page(ctx):
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto(url)
        pg.evaluate(RP_JS)
        return pg

    store = kuromium.MemoryPasskeyStore()
    with sync_playwright() as p, tempfile.TemporaryDirectory() as tmp:
        prof = Path(tmp) / "hello"

        def launch(**kw):
            return kuromium.launch_persistent_context(p, prof, executable_path=args.binary, headless=True,
                                                     os_name="windows", seed=5151, windows_hello=True, **kw)

        # --- windows-hello-passkeys-shape -------------------------------------
        ctx = launch()
        pg = open_page(ctx)
        before = pg.evaluate("__rp.caps()")
        pk = kuromium.attach_passkeys(ctx, store=store, allow_create=True, timing="fast")
        per = ctx.new_cdp_session(pg).send("Kuromium.getPersona", {})
        after = pg.evaluate("__rp.caps()")
        check(before == after and after["uvpaa"] is True and after["cma"] is True,
              f"attaching passkeys changes no capability (uvpaa={after['uvpaa']}, cma={after['cma']})")
        check(pk.info["available"] and pk.info["aaguid"] == per["webauthnAaguid"],
              f"Hello available, AAGUID from persona ({per['helloKeyProtection']} -> {per['webauthnAaguid']})")
        expected = {"vbs": "9ddd1817-af5a-4672-a2b9-3e3dd95000a9", "tpm": "08987058-cadc-4b81-b6e1-30de50dcbe96",
                    "software": "6028b017-b1d4-4c02-b4b3-afcdafc96bb2"}
        check(expected.get(per["helloKeyProtection"]) == per["webauthnAaguid"],
              "AAGUID is the Windows Hello authenticator of the key protection")

        c = pg.evaluate("__rp.create()")
        check(c["ok"], f"create(platform, rk, uv) resolves ({c.get('name')} {c.get('message', '')})")
        if not c["ok"]:
            ctx.close()
            print({"failures": failures})
            return 1
        a = decode_attestation(c["attObj"])
        check(a["fmt"] == "none" and a["attStmt"] == {} and a["keys"] == ["fmt", "attStmt", "authData"],
              f"none attestation, empty attStmt ({a['fmt']}, {a['keys']})")
        check(a["aaguid"] == per["webauthnAaguid"], f"AAGUID kept with attestation:none ({a['aaguid']})")
        check(a["flags"] == 0x45, f"flags UP|UV|AT, BE=BS=0 (0x{a['flags']:02x})")
        check(a["counter"] == 0 and a["credIdLen"] == 32 and a["coseAlg"] == -7 and c["alg"] == -7,
              f"counter 0, 32-byte credential ID, ES256 ({a['counter']}, {a['credIdLen']}, {a['coseAlg']})")
        check(c["attachment"] == "platform" and c["transports"] == ["internal"] and c["ext"] == {"credProps": {"rk": True}},
              f"platform / ['internal'] / credProps.rk ({c['attachment']}, {c['transports']}, {c['ext']})")
        rec = store.records.get(c["id"], {})
        check(bool(rec.get("privateKey")) and rec.get("deviceBinding") == pk.info["deviceBinding"]
              and rec.get("signCount") == 0, "new passkey stored (private key, device binding) before the page saw it")

        g1 = pg.evaluate("id => __rp.get([id])", c["id"])
        check(g1["ok"] and g1["verified"] is True and g1["flags"] == 0x05 and g1["counter"] == 1 and g1["adLen"] == 37,
              f"get(allowCredentials): valid ES256 signature, flags UP|UV, counter 1 ({g1})")
        g2 = pg.evaluate("__rp.get([])")
        check(g2["ok"] and g2["id"] == c["id"] and g2["counter"] == 2 and g2["userHandle"] and g2["attachment"] == "platform",
              f"discoverable get: same passkey, counter 2, userHandle ({g2.get('counter')})")
        check(store.records[c["id"]]["signCount"] == 2, "counter stored before each assertion is returned")

        ex = pg.evaluate("id => __rp.create({ excludeCredentials: [{ type: 'public-key', id: Uint8Array.from(atob(id.replace(/-/g,'+').replace(/_/g,'/')), c => c.charCodeAt(0)) }] })", c["id"])
        check(not ex["ok"] and ex["name"] == "InvalidStateError", f"excludeCredentials hit -> InvalidStateError ({ex.get('name')})")
        rs = pg.evaluate("__rp.create({ pubKeyCredParams: [{ type: 'public-key', alg: -257 }] })")
        check(rs["ok"] and rs["alg"] == -257 and decode_attestation(rs["attObj"])["coseAlg"] == -257,
              f"RS256-only RP gets an RS256 key ({rs.get('alg')})")
        pk.remove([rs["id"]])
        store.remove(rs["id"])

        # Persistence failure: the page sees NotAllowedError and nothing is kept.
        class FailingStore(kuromium.MemoryPasskeyStore):
            def save(self, record, op):
                raise OSError("disk full")

        pk._store = FailingStore()
        fc = pg.evaluate("__rp.create()")
        check(not fc["ok"] and fc["name"] == "NotAllowedError" and len(pk.list()) == 1,
              f"store failure -> NotAllowedError, credential dropped ({fc.get('name')}, {len(pk.list())} kept)")
        pk._store = store

        # Interception: a person answers the dialog.
        pk.configure(intercept=True)
        seen: list[dict] = []
        pk.on("request", lambda r: seen.append(r))
        pg.evaluate("() => { window.__p = __rp.create(); }")
        deadline = time.time() + 5
        while not seen and time.time() < deadline:
            pg.wait_for_timeout(50)
        check(bool(seen) and seen[0]["kind"] == "create" and seen[0]["awaiting"] and seen[0]["user"]["name"] == "alice@example.test",
              f"intercept: create announced ({seen[:1]})")
        opts = seen[0].get("options", {}) if seen else {}
        check(opts.get("attestation") == "none" and opts.get("userVerification") == "required"
              and opts.get("residentKey") == "required" and opts.get("authenticatorAttachment") == "platform"
              and opts.get("algorithms") == [-7, -257] and opts.get("extensions") == [],
              f"request announces what the RP asked for ({opts})")
        if seen:
            pk.cancel(seen[0]["requestId"])
        res = pg.evaluate("window.__p")
        check(not res["ok"] and res["name"] == "NotAllowedError", f"cancel -> NotAllowedError ({res.get('name')})")
        seen.clear()
        pg.evaluate("() => { window.__p = __rp.get([]); }")
        deadline = time.time() + 5
        while not seen and time.time() < deadline:
            pg.wait_for_timeout(50)
        if seen:
            pk.approve(seen[0]["requestId"], c["id"])
        res = pg.evaluate("window.__p")
        check(res.get("ok") and res["counter"] == 3 and res["verified"], f"approve -> assertion, counter 3 ({res.get('counter')})")
        pk.configure(intercept=False)

        # Conditional mediation (autofill): pending until the user picks the passkey.
        seen.clear()
        pg.evaluate("() => { window.__p = __rp.get([], 'conditional'); }")
        deadline = time.time() + 5
        while not seen and time.time() < deadline:
            pg.wait_for_timeout(50)
        check(bool(seen) and seen[0]["kind"] == "conditionalGet" and seen[0]["candidates"]
              and seen[0]["candidates"][0]["credentialId"] == c["id"],
              f"conditional get waits with the passkey in the autofill list ({seen[:1]})")
        pg.wait_for_timeout(300)
        pg.click("#u")
        pk.select_autofill(c["id"])
        res = pg.evaluate("window.__p")
        check(res.get("ok") and res["counter"] == 4, f"autofill selection -> assertion, counter 4 ({res.get('counter')})")

        # Human timing (default): a get takes seconds, like typing a PIN.
        pk.configure(timing="human")
        t = pg.evaluate("__rp.get([])")
        check(t["ok"] and 2000 <= t["ms"] <= 7500, f"human-timed get: dialog opens, PIN typed ({t['ms']:.0f} ms)")
        pk.configure(timing="fast")
        spki = pg.evaluate("id => __rp.keys[id].spki", c["id"])
        ctx.close()

        # --- windows-hello-passkeys-persist (next launch, same device) ----------
        ctx = launch()
        pg = open_page(ctx)
        pg.evaluate("([id, spki]) => { __rp.keys[id] = { spki, alg: -7 }; }", [c["id"], spki])
        pk = kuromium.attach_passkeys(ctx, store=store, timing="fast")
        check(pk.rejected == [] and len(pk.list()) == 1, f"records reloaded from the store ({pk.rejected})")
        g = pg.evaluate("__rp.get([])")
        check(g["ok"] and g["counter"] == 6 and g["verified"] is True,
              f"same key and continuing counter after relaunch ({g.get('counter')}, verified={g.get('verified')})")
        nc = pg.evaluate("__rp.create()")
        check(not nc["ok"] and nc["name"] == "NotAllowedError", f"create declined without allow_create ({nc.get('name')})")
        bad = dict(store.records[c["id"]], deviceBinding="0" * 32, credentialId="AAAA")
        r = pk.add([bad])
        check(r["rejected"] and r["rejected"][0]["reason"] == "bindingMismatch", f"record from another device refused ({r})")
        ctx.close()

        # --- windows-hello-passkeys-dialog (real-lifecycle mode) ---------------
        # Windows: the dialog takes the foreground (blur, still visible); closing it
        # gives it back (focus) just before the promise settles. A page abort settles
        # the promise but leaves the dialog up; meanwhile new requests fail at once.
        ctx = launch(strip_automation_lifecycle=True)
        pg = open_page(ctx)
        pg.evaluate("([id, spki]) => { __rp.keys[id] = { spki, alg: -7 }; }", [c["id"], spki])
        pg.evaluate("""() => { window.__ev = []; const log = (e) => __ev.push(e.type === 'visibilitychange'
            ? 'visibility:' + document.visibilityState : e.type);
            addEventListener('focus', log); addEventListener('blur', log);
            document.addEventListener('visibilitychange', log); }""")
        pk = kuromium.attach_passkeys(ctx, store=store, timing="fast")
        pg.bring_to_front()
        pg.wait_for_timeout(300)
        pg.evaluate("__ev.length = 0")
        r = pg.evaluate("async () => { const r = await __rp.get([]); __ev.push('settled'); return r; }")
        pg.wait_for_timeout(200)
        ev, focus = pg.evaluate("__ev"), pg.evaluate("document.hasFocus()")
        check(r["ok"] and ev == ["blur", "focus", "settled"] and focus,
              f"dialog: blur, then focus, then the promise settles; no visibility change ({ev}, hasFocus={focus})")

        pk.configure(intercept=True)
        seen, ended, closed = [], [], []
        pk.on("request", seen.append)
        pk.on("ended", ended.append)
        pk.on("dialogClosed", closed.append)
        pg.evaluate("__ev.length = 0")
        pg.evaluate("() => { window.__p = __rp.get([], null, true); }")
        deadline = time.time() + 5
        while not seen and time.time() < deadline:
            pg.wait_for_timeout(50)
        pg.wait_for_timeout(200)
        pg.evaluate("__ac.abort()")
        res = pg.evaluate("window.__p")
        pg.wait_for_timeout(200)
        focus = pg.evaluate("document.hasFocus()")
        check(not res["ok"] and res["name"] == "AbortError" and not focus and ended and ended[-1]["outcome"] == "aborted"
              and ended[-1]["dialogOpen"], f"page abort: AbortError at once, dialog stays up, page stays blurred ({res.get('name')}, hasFocus={focus})")
        busy = pg.evaluate("__rp.get([])")
        check(not busy["ok"] and busy["name"] == "NotAllowedError" and busy["ms"] < 1000 and seen[-1]["kind"] == "busy",
              f"while the dialog is up, a new request fails at once ({busy.get('name')}, {busy['ms']:.0f} ms, {seen[-1]['kind']})")
        pk.cancel(seen[0]["requestId"])
        pg.wait_for_timeout(300)
        ev, focus = pg.evaluate("__ev"), pg.evaluate("document.hasFocus()")
        check(closed and closed[0]["requestId"] == seen[0]["requestId"] and focus and ev == ["blur", "focus"],
              f"dismissing the left-open dialog returns the foreground ({ev}, hasFocus={focus})")
        pk.configure(intercept=False)
        ok = pg.evaluate("__rp.get([])")
        check(ok["ok"], "requests work again once the dialog is gone")
        ctx.close()

        # --- windows-hello-passkeys-unavailable --------------------------------
        prof2 = Path(tmp) / "nohello"
        ctx = kuromium.launch_persistent_context(p, prof2, executable_path=args.binary, headless=True,
                                                 os_name="windows", seed=5252, windows_hello=False)
        pg = open_page(ctx)
        pk = kuromium.attach_passkeys(ctx, allow_create=True, timing="fast")
        caps = pg.evaluate("__rp.caps()")
        u = pg.evaluate("__rp.create()")
        check(caps["uvpaa"] is False and not u["ok"] and u["name"] == "NotAllowedError",
              f"no Windows Hello: UVPAA false, create -> NotAllowedError ({u.get('name')})")
        ctx.close()

    # --- async SDK (attach_passkeys_async, async store) -------------------------
    class AsyncStore:
        def __init__(self):
            self.records = {}

        async def load(self):
            return list(self.records.values())

        async def save(self, record, op):
            await asyncio.sleep(0)
            self.records[record["credentialId"]] = {**self.records.get(record["credentialId"], {}), **record}

    async def run_async() -> None:
        astore = AsyncStore()
        async with async_playwright() as ap:
            with tempfile.TemporaryDirectory() as tmp:
                ctx = await kuromium.launch_persistent_context_async(ap, Path(tmp) / "a", executable_path=args.binary,
                                                                     headless=True, os_name="windows", seed=5353,
                                                                     windows_hello=True)
                pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
                await pg.goto(url)
                await pg.evaluate(RP_JS)
                kinds = []

                async def on_request(r):
                    kinds.append(r["kind"])

                pk = await kuromium.attach_passkeys_async(ctx, store=astore, allow_create=True, timing="fast")
                pk.on("request", on_request)
                c = await pg.evaluate("__rp.create()")
                g = await pg.evaluate("__rp.get([])")
                await asyncio.sleep(0.1)
                rec = astore.records.get(c.get("id"), {})
                check(c["ok"] and g["ok"] and g["verified"] and rec.get("privateKey") and rec.get("signCount") == 1
                      and kinds == ["create", "get"] and len(await pk.list()) == 1,
                      f"async SDK: create + get with an async store (signCount={rec.get('signCount')}, {kinds})")
                await ctx.close()

    asyncio.run(run_async())

    print({"failures": failures})
    print(f"TOTAL FAILURES: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
