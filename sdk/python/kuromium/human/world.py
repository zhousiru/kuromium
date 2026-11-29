"""Isolated-World DOM & selector inspection via CDP (zero main-world JS leaks).

Inspired by CloakBrowser's MIT `human/world.py` + `human/injected.py`:
  - Creates a dedicated V8 Isolated World per frame via `Page.createIsolatedWorld`.
  - Runs all selector resolution, bounding-box inspection, visibility/hit-target
    checks, focus checks, and cross-iframe offset accumulation inside that isolated
    world so page scripts that monkey-patch `document.querySelector`,
    `Element.prototype.getBoundingClientRect`, or `Function.prototype.call` NEVER
    observe automation DOM probes.
  - When Playwright's `InjectedScript` bundle is available, loads it inside the
    isolated world with `_setupGlobalListenersRemovalDetection` and
    `_setupHitTargetInterceptors` neutered so zero listeners touch `window`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_LITERAL_START = re.compile(r"""\bsource\d*\s*[=:]\s*(['"`])""")
_INJECTED_CACHE: dict[str, str | None] = {}
_ISO_GLOBAL = "__kuromiumIso"


def _read_js_literal(text: str, start: int) -> str:
    quote = text[start]
    i = start + 1
    n = len(text)
    while i < n and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return text[start : i + 1]


def _find_playwright_injected_source() -> str | None:
    if "src" in _INJECTED_CACHE:
        return _INJECTED_CACHE["src"]
    try:
        import playwright  # type: ignore

        lib_dir = Path(playwright.__file__).parent / "driver" / "package" / "lib"
        if not lib_dir.is_dir():
            _INJECTED_CACHE["src"] = None
            return None
        bundle = lib_dir / "coreBundle.js"
        if bundle.is_file():
            text = bundle.read_text("utf-8", errors="ignore")
            pos = text.find("generated/injectedScriptSource.ts")
            if pos >= 0:
                m = _LITERAL_START.search(text, pos)
                if m:
                    lit = _read_js_literal(text, m.start(1))
                    decoded = json.loads(lit) if lit.startswith('"') else None
                    if decoded:
                        _INJECTED_CACHE["src"] = decoded
                        return decoded
        for f in sorted(lib_dir.rglob("injectedScriptSource.js")):
            text = f.read_text("utf-8", errors="ignore")
            m = _LITERAL_START.search(text)
            if m:
                lit = _read_js_literal(text, m.start(1))
                if lit.startswith('"'):
                    decoded = json.loads(lit)
                    _INJECTED_CACHE["src"] = decoded
                    return decoded
    except Exception:
        pass
    _INJECTED_CACHE["src"] = None
    return None


def _build_bootstrap_js() -> str:
    pw_src = _find_playwright_injected_source()
    pw_install = ""
    if pw_src:
        pw_install = (
            "try {\n"
            "  const module = { exports: {} }; const exports = module.exports;\n"
            f"  {pw_src}\n"
            "  const exp = module.exports.InjectedScript;\n"
            "  const C = (exp && exp.prototype && exp.prototype.querySelectorAll) ? exp : exp();\n"
            "  C.prototype._setupGlobalListenersRemovalDetection = function () {};\n"
            "  C.prototype._setupHitTargetInterceptors = function () {};\n"
            "  const o = { isUnderTest: false, sdkLanguage: 'python', testIdAttributeName: 'data-testid',"
            " stableRafCount: 1, browserName: 'chromium', isUtilityWorld: true, customEngines: [] };\n"
            "  pwInj = C.length > 2 ? new C(globalThis, o.isUnderTest, o.sdkLanguage, o.testIdAttributeName,"
            " o.stableRafCount, o.browserName, o.customEngines) : new C(globalThis, o);\n"
            "} catch (_) { pwInj = null; }\n"
        )

    return (
        "(() => {\n"
        f"if (globalThis.{_ISO_GLOBAL}) return true;\n"
        "let pwInj = null;\n"
        f"{pw_install}"
        "function resolveOne(sel) {\n"
        "  if (pwInj) {\n"
        "    try {\n"
        "      const parsed = pwInj.parseSelector(sel);\n"
        "      const el = pwInj.querySelector(parsed, document, false);\n"
        "      if (el) return el;\n"
        "    } catch (_) {}\n"
        "  }\n"
        "  if (sel.startsWith('text=')) {\n"
        "    const needle = sel.slice(5).replace(/^[\"']|[\"']$/g, '').trim();\n"
        "    const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_ELEMENT);\n"
        "    let best = null;\n"
        "    while (walker.nextNode()) {\n"
        "      const el = walker.currentNode;\n"
        "      const tag = el.tagName;\n"
        "      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;\n"
        "      const st = getComputedStyle(el);\n"
        "      if (st.display === 'none' || st.visibility === 'hidden') continue;\n"
        "      const txt = (el.innerText || el.textContent || '').trim();\n"
        "      if (txt === needle || txt.includes(needle)) best = el;\n"
        "    }\n"
        "    return best;\n"
        "  }\n"
        "  return document.querySelector(sel);\n"
        "}\n"
        "function contentBox(el) {\n"
        "  const r = el.getBoundingClientRect();\n"
        "  if (r.width > 0 || r.height > 0) return { x: r.left, y: r.top, width: r.width, height: r.height };\n"
        "  if (getComputedStyle(el).display === 'contents') {\n"
        "    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;\n"
        "    const range = document.createRange();\n"
        "    range.selectNodeContents(el);\n"
        "    for (const cr of range.getClientRects()) {\n"
        "      if (cr.width <= 0 && cr.height <= 0) continue;\n"
        "      x0 = Math.min(x0, cr.left); y0 = Math.min(y0, cr.top);\n"
        "      x1 = Math.max(x1, cr.right); y1 = Math.max(y1, cr.bottom);\n"
        "    }\n"
        "    if (x1 > x0 && y1 > y0) return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };\n"
        "  }\n"
        "  return { x: r.left, y: r.top, width: r.width, height: r.height };\n"
        "}\n"
        "function inspect(sel) {\n"
        "  const el = resolveOne(sel);\n"
        "  if (!el) return { found: false };\n"
        "  const st = getComputedStyle(el);\n"
        "  const box = contentBox(el);\n"
        "  const vw = window.innerWidth || document.documentElement.clientWidth;\n"
        "  const vh = window.innerHeight || document.documentElement.clientHeight;\n"
        "  const visible = st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0 && box.width > 0 && box.height > 0;\n"
        "  const cx = box.x + box.width * 0.5;\n"
        "  const cy = box.y + box.height * 0.5;\n"
        "  const inViewport = cx >= 0 && cy >= 0 && cx <= vw && cy <= vh;\n"
        "  let hitOk = false;\n"
        "  if (visible && inViewport) {\n"
        "    const topEl = document.elementFromPoint(cx, cy);\n"
        "    hitOk = !topEl || topEl === el || el.contains(topEl) || topEl.contains(el);\n"
        "  }\n"
        "  const tag = el.tagName;\n"
        "  const inputType = tag === 'INPUT' ? (el.getAttribute('type') || 'text').toLowerCase() : '';\n"
        "  const isEditable = tag === 'TEXTAREA' || el.isContentEditable || (tag === 'INPUT' && !['checkbox','radio','button','submit','reset','file','hidden'].includes(inputType));\n"
        "  return {\n"
        "    found: true, visible, inViewport, hitOk,\n"
        "    box, viewport: { width: vw, height: vh },\n"
        "    focused: document.activeElement === el,\n"
        "    checked: !!el.checked,\n"
        "    tag, inputType, isEditable,\n"
        "    scrollX: window.scrollX, scrollY: window.scrollY,\n"
        "  };\n"
        "}\n"
        "function frameOffset(frameUrl, frameName) {\n"
        "  const vw = window.innerWidth || document.documentElement.clientWidth;\n"
        "  const vh = window.innerHeight || document.documentElement.clientHeight;\n"
        "  for (const ifr of document.querySelectorAll('iframe, frame')) {\n"
        "    try {\n"
        "      const src = ifr.src || '';\n"
        "      const nm = ifr.name || '';\n"
        "      if ((frameName && nm === frameName) || (frameUrl && src && frameUrl.includes(src))) {\n"
        "        const r = ifr.getBoundingClientRect();\n"
        "        const st = getComputedStyle(ifr);\n"
        "        const bl = parseFloat(st.borderLeftWidth || '0') + parseFloat(st.paddingLeft || '0');\n"
        "        const bt = parseFloat(st.borderTopWidth || '0') + parseFloat(st.paddingTop || '0');\n"
        "        return { x: r.left + bl, y: r.top + bt, vw, vh };\n"
        "      }\n"
        "    } catch (_) {}\n"
        "  }\n"
        "  return { x: 0, y: 0, vw, vh };\n"
        "}\n"
        f"Object.defineProperty(globalThis, {json.dumps(_ISO_GLOBAL)}, {{ value: {{ inspect, frameOffset }} }});\n"
        "return true;\n"
        "})()"
    )


class SyncIsolatedWorld:
    """Manages per-frame CDP isolated worlds for synchronous Playwright pages."""

    def __init__(self, page: Any, cdp: Any) -> None:
        self.page = page
        self.cdp = cdp
        self._ctx_by_frame: dict[str, int] = {}
        self._bootstrapped: set[int] = set()

    def _find_frame_id(self, frame: Any | None = None) -> str:
        tree = self.cdp.send("Page.getFrameTree")
        root = tree["frameTree"]
        if frame is None or frame == self.page.main_frame:
            return root["frame"]["id"]
        target_url = frame.url
        target_name = frame.name

        def walk(node: dict[str, Any]) -> str | None:
            f = node["frame"]
            if (target_name and f.get("name") == target_name) or (
                target_url and f.get("url") == target_url
            ):
                return f["id"]
            for ch in node.get("childFrames") or []:
                found = walk(ch)
                if found:
                    return found
            return None

        return walk(root) or root["frame"]["id"]

    def _ensure_context(self, frame_id: str) -> int:
        ctx_id = self._ctx_by_frame.get(frame_id)
        if ctx_id is not None and ctx_id in self._bootstrapped:
            # Quick liveness check
            try:
                res = self.cdp.send(
                    "Runtime.evaluate",
                    {
                        "contextId": ctx_id,
                        "expression": f"Boolean(globalThis.{_ISO_GLOBAL})",
                        "returnByValue": True,
                    },
                )
                if res.get("result", {}).get("value") is True:
                    return ctx_id
            except Exception:
                pass
        created = self.cdp.send(
            "Page.createIsolatedWorld",
            {"frameId": frame_id, "worldName": "", "grantUniveralAccess": False},
        )
        ctx_id = int(created["executionContextId"])
        self._ctx_by_frame[frame_id] = ctx_id
        self.cdp.send(
            "Runtime.evaluate",
            {
                "contextId": ctx_id,
                "expression": _build_bootstrap_js(),
                "returnByValue": True,
            },
        )
        self._bootstrapped.add(ctx_id)
        return ctx_id

    def eval_in_frame(self, expression: str, frame: Any | None = None) -> Any:
        fid = self._find_frame_id(frame)
        ctx_id = self._ensure_context(fid)
        res = self.cdp.send(
            "Runtime.evaluate",
            {"contextId": ctx_id, "expression": expression, "returnByValue": True},
        )
        return res.get("result", {}).get("value")

    def inspect_selector(self, selector: str, frame: Any | None = None) -> dict[str, Any]:
        info = self.eval_in_frame(
            f"globalThis.{_ISO_GLOBAL}.inspect({json.dumps(selector)})",
            frame=frame,
        )
        if not isinstance(info, dict):
            return {"found": False}
        if info.get("found") and frame is not None and frame != self.page.main_frame:
            # Accumulate ancestor iframe offsets so mouse coordinates land in top viewport!
            ox, oy = 0.0, 0.0
            top_vw = float(info.get("viewport", {}).get("width", 1280))
            top_vh = float(info.get("viewport", {}).get("height", 720))
            cur = frame
            while cur is not None and cur != self.page.main_frame:
                parent = cur.parent_frame
                if parent is None:
                    break
                off = self.eval_in_frame(
                    f"globalThis.{_ISO_GLOBAL}.frameOffset({json.dumps(cur.url)}, {json.dumps(cur.name)})",
                    frame=parent,
                )
                if isinstance(off, dict):
                    ox += float(off.get("x", 0.0))
                    oy += float(off.get("y", 0.0))
                    if parent == self.page.main_frame and off.get("vw") and off.get("vh"):
                        top_vw = float(off["vw"])
                        top_vh = float(off["vh"])
                cur = parent
            box = info["box"]
            box["x"] = float(box["x"]) + ox
            box["y"] = float(box["y"]) + oy
            cx = box["x"] + float(box["width"]) * 0.5
            cy = box["y"] + float(box["height"]) * 0.5
            info["viewport"] = {"width": top_vw, "height": top_vh}
            info["inViewport"] = (0.0 <= cx <= top_vw) and (0.0 <= cy <= top_vh)
        return info


class AsyncIsolatedWorld:
    """Async counterpart of SyncIsolatedWorld for `async_playwright`."""

    def __init__(self, page: Any, cdp: Any) -> None:
        self.page = page
        self.cdp = cdp
        self._ctx_by_frame: dict[str, int] = {}
        self._bootstrapped: set[int] = set()

    async def _find_frame_id(self, frame: Any | None = None) -> str:
        tree = await self.cdp.send("Page.getFrameTree")
        root = tree["frameTree"]
        if frame is None or frame == self.page.main_frame:
            return root["frame"]["id"]
        target_url = frame.url
        target_name = frame.name

        def walk(node: dict[str, Any]) -> str | None:
            f = node["frame"]
            if (target_name and f.get("name") == target_name) or (
                target_url and f.get("url") == target_url
            ):
                return f["id"]
            for ch in node.get("childFrames") or []:
                found = walk(ch)
                if found:
                    return found
            return None

        return walk(root) or root["frame"]["id"]

    async def _ensure_context(self, frame_id: str) -> int:
        ctx_id = self._ctx_by_frame.get(frame_id)
        if ctx_id is not None and ctx_id in self._bootstrapped:
            try:
                res = await self.cdp.send(
                    "Runtime.evaluate",
                    {
                        "contextId": ctx_id,
                        "expression": f"Boolean(globalThis.{_ISO_GLOBAL})",
                        "returnByValue": True,
                    },
                )
                if res.get("result", {}).get("value") is True:
                    return ctx_id
            except Exception:
                pass
        created = await self.cdp.send(
            "Page.createIsolatedWorld",
            {"frameId": frame_id, "worldName": "", "grantUniveralAccess": False},
        )
        ctx_id = int(created["executionContextId"])
        self._ctx_by_frame[frame_id] = ctx_id
        await self.cdp.send(
            "Runtime.evaluate",
            {
                "contextId": ctx_id,
                "expression": _build_bootstrap_js(),
                "returnByValue": True,
            },
        )
        self._bootstrapped.add(ctx_id)
        return ctx_id

    async def eval_in_frame(self, expression: str, frame: Any | None = None) -> Any:
        fid = await self._find_frame_id(frame)
        ctx_id = await self._ensure_context(fid)
        res = await self.cdp.send(
            "Runtime.evaluate",
            {"contextId": ctx_id, "expression": expression, "returnByValue": True},
        )
        return res.get("result", {}).get("value")

    async def inspect_selector(self, selector: str, frame: Any | None = None) -> dict[str, Any]:
        info = await self.eval_in_frame(
            f"globalThis.{_ISO_GLOBAL}.inspect({json.dumps(selector)})",
            frame=frame,
        )
        if not isinstance(info, dict):
            return {"found": False}
        if info.get("found") and frame is not None and frame != self.page.main_frame:
            ox, oy = 0.0, 0.0
            top_vw = float(info.get("viewport", {}).get("width", 1280))
            top_vh = float(info.get("viewport", {}).get("height", 720))
            cur = frame
            while cur is not None and cur != self.page.main_frame:
                parent = cur.parent_frame
                if parent is None:
                    break
                off = await self.eval_in_frame(
                    f"globalThis.{_ISO_GLOBAL}.frameOffset({json.dumps(cur.url)}, {json.dumps(cur.name)})",
                    frame=parent,
                )
                if isinstance(off, dict):
                    ox += float(off.get("x", 0.0))
                    oy += float(off.get("y", 0.0))
                    if parent == self.page.main_frame and off.get("vw") and off.get("vh"):
                        top_vw = float(off["vw"])
                        top_vh = float(off["vh"])
                cur = parent
            box = info["box"]
            box["x"] = float(box["x"]) + ox
            box["y"] = float(box["y"]) + oy
            cx = box["x"] + float(box["width"]) * 0.5
            cy = box["y"] + float(box["height"]) * 0.5
            info["viewport"] = {"width": top_vw, "height": top_vh}
            info["inViewport"] = (0.0 <= cx <= top_vw) and (0.0 <= cy <= top_vh)
        return info
