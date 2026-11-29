/**
 * Isolated-World DOM & selector inspection via CDP (zero main-world JS leaks).
 *
 * Parity port of Python `kuromium/human/world.py`:
 *   - Creates a dedicated V8 Isolated World per frame via `Page.createIsolatedWorld`.
 *   - Runs all selector resolution, bounding-box inspection, visibility/hit-target
 *     checks, focus checks, and cross-iframe offset accumulation inside that isolated
 *     world so page scripts that monkey-patch `document.querySelector`,
 *     `Element.prototype.getBoundingClientRect`, or `Function.prototype.call` NEVER
 *     observe automation DOM probes.
 */

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const LITERAL_START_RE = /\bsource\d*\s*[=:]\s*(['"`])/;
const ISO_GLOBAL = "__kuromiumIso";
let cachedInjectedSource: string | null | undefined = undefined;

export interface SelectorInspection {
  found: boolean;
  visible?: boolean;
  inViewport?: boolean;
  hitOk?: boolean;
  box?: { x: number; y: number; width: number; height: number };
  viewport?: { width: number; height: number };
  focused?: boolean;
  checked?: boolean;
  tag?: string;
  inputType?: string;
  isEditable?: boolean;
  scrollX?: number;
  scrollY?: number;
}

export interface CdpLike {
  send: (method: string, params?: Record<string, any>) => Promise<any>;
}

function readJsLiteral(text: string, start: number): string {
  const quote = text[start];
  let i = start + 1;
  while (i < text.length && text[i] !== quote) {
    i += text[i] === "\\" ? 2 : 1;
  }
  return text.slice(start, i + 1);
}

function findFilesRecursive(dir: string, targetName: string): string[] {
  const out: string[] = [];
  let entries: fs.Dirent[];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const ent of entries) {
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      out.push(...findFilesRecursive(full, targetName));
    } else if (ent.isFile() && ent.name === targetName) {
      out.push(full);
    }
  }
  return out.sort();
}

function findPlaywrightInjectedSource(): string | null {
  if (cachedInjectedSource !== undefined) return cachedInjectedSource;
  try {
    const req = createRequire(import.meta.url);
    const pkgPath = req.resolve("playwright-core/package.json");
    const libDir = path.join(path.dirname(pkgPath), "lib");
    if (!fs.existsSync(libDir)) {
      cachedInjectedSource = null;
      return null;
    }

    const coreBundle = path.join(libDir, "coreBundle.js");
    if (fs.existsSync(coreBundle)) {
      const text = fs.readFileSync(coreBundle, "utf-8");
      const pos = text.indexOf("generated/injectedScriptSource.ts");
      if (pos >= 0) {
        const match = LITERAL_START_RE.exec(text.slice(pos));
        if (match && match.index !== undefined) {
          const lit = readJsLiteral(text, pos + match.index + match[0].length - 1);
          if (lit.startsWith('"')) {
            const decoded = JSON.parse(lit);
            if (typeof decoded === "string" && decoded.length > 0) {
              cachedInjectedSource = decoded;
              return decoded;
            }
          }
        }
      }
    }

    for (const file of findFilesRecursive(libDir, "injectedScriptSource.js")) {
      const text = fs.readFileSync(file, "utf-8");
      const match = LITERAL_START_RE.exec(text);
      if (match && match.index !== undefined) {
        const lit = readJsLiteral(text, match.index + match[0].length - 1);
        if (lit.startsWith('"')) {
          const decoded = JSON.parse(lit);
          if (typeof decoded === "string" && decoded.length > 0) {
            cachedInjectedSource = decoded;
            return decoded;
          }
        }
      }
    }
  } catch {
    // playwright-core not resolvable from current module context
  }
  cachedInjectedSource = null;
  return null;
}

function buildBootstrapJs(): string {
  const pwSrc = findPlaywrightInjectedSource();
  let pwInstall = "";
  if (pwSrc) {
    pwInstall =
      "try {\n" +
      "  const module = { exports: {} }; const exports = module.exports;\n" +
      `  ${pwSrc}\n` +
      "  const exp = module.exports.InjectedScript;\n" +
      "  const C = (exp && exp.prototype && exp.prototype.querySelectorAll) ? exp : exp();\n" +
      "  C.prototype._setupGlobalListenersRemovalDetection = function () {};\n" +
      "  C.prototype._setupHitTargetInterceptors = function () {};\n" +
      "  const o = { isUnderTest: false, sdkLanguage: 'javascript', testIdAttributeName: 'data-testid'," +
      " stableRafCount: 1, browserName: 'chromium', isUtilityWorld: true, customEngines: [] };\n" +
      "  pwInj = C.length > 2 ? new C(globalThis, o.isUnderTest, o.sdkLanguage, o.testIdAttributeName," +
      " o.stableRafCount, o.browserName, o.customEngines) : new C(globalThis, o);\n" +
      "} catch (_) { pwInj = null; }\n";
  }

  return (
    "(() => {\n" +
    `if (globalThis.${ISO_GLOBAL}) return true;\n` +
    "let pwInj = null;\n" +
    pwInstall +
    "function resolveOne(sel) {\n" +
    "  if (pwInj) {\n" +
    "    try {\n" +
    "      const parsed = pwInj.parseSelector(sel);\n" +
    "      const el = pwInj.querySelector(parsed, document, false);\n" +
    "      if (el) return el;\n" +
    "    } catch (_) {}\n" +
    "  }\n" +
    "  if (sel.startsWith('text=')) {\n" +
    "    const needle = sel.slice(5).replace(/^[\"']|[\"']$/g, '').trim();\n" +
    "    const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_ELEMENT);\n" +
    "    let best = null;\n" +
    "    while (walker.nextNode()) {\n" +
    "      const el = walker.currentNode;\n" +
    "      const tag = el.tagName;\n" +
    "      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;\n" +
    "      const st = getComputedStyle(el);\n" +
    "      if (st.display === 'none' || st.visibility === 'hidden') continue;\n" +
    "      const txt = (el.innerText || el.textContent || '').trim();\n" +
    "      if (txt === needle || txt.includes(needle)) best = el;\n" +
    "    }\n" +
    "    return best;\n" +
    "  }\n" +
    "  return document.querySelector(sel);\n" +
    "}\n" +
    "function contentBox(el) {\n" +
    "  const r = el.getBoundingClientRect();\n" +
    "  if (r.width > 0 || r.height > 0) return { x: r.left, y: r.top, width: r.width, height: r.height };\n" +
    "  if (getComputedStyle(el).display === 'contents') {\n" +
    "    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;\n" +
    "    const range = document.createRange();\n" +
    "    range.selectNodeContents(el);\n" +
    "    for (const cr of range.getClientRects()) {\n" +
    "      if (cr.width <= 0 && cr.height <= 0) continue;\n" +
    "      x0 = Math.min(x0, cr.left); y0 = Math.min(y0, cr.top);\n" +
    "      x1 = Math.max(x1, cr.right); y1 = Math.max(y1, cr.bottom);\n" +
    "    }\n" +
    "    if (x1 > x0 && y1 > y0) return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };\n" +
    "  }\n" +
    "  return { x: r.left, y: r.top, width: r.width, height: r.height };\n" +
    "}\n" +
    "function inspect(sel) {\n" +
    "  const el = resolveOne(sel);\n" +
    "  if (!el) return { found: false };\n" +
    "  const st = getComputedStyle(el);\n" +
    "  const box = contentBox(el);\n" +
    "  const vw = window.innerWidth || document.documentElement.clientWidth;\n" +
    "  const vh = window.innerHeight || document.documentElement.clientHeight;\n" +
    "  const visible = st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0 && box.width > 0 && box.height > 0;\n" +
    "  const cx = box.x + box.width * 0.5;\n" +
    "  const cy = box.y + box.height * 0.5;\n" +
    "  const inViewport = cx >= 0 && cy >= 0 && cx <= vw && cy <= vh;\n" +
    "  let hitOk = false;\n" +
    "  if (visible && inViewport) {\n" +
    "    const topEl = document.elementFromPoint(cx, cy);\n" +
    "    hitOk = !topEl || topEl === el || el.contains(topEl) || topEl.contains(el);\n" +
    "  }\n" +
    "  const tag = el.tagName;\n" +
    "  const inputType = tag === 'INPUT' ? (el.getAttribute('type') || 'text').toLowerCase() : '';\n" +
    "  const isEditable = tag === 'TEXTAREA' || el.isContentEditable || (tag === 'INPUT' && !['checkbox','radio','button','submit','reset','file','hidden'].includes(inputType));\n" +
    "  return {\n" +
    "    found: true, visible, inViewport, hitOk,\n" +
    "    box, viewport: { width: vw, height: vh },\n" +
    "    focused: document.activeElement === el,\n" +
    "    checked: !!el.checked,\n" +
    "    tag, inputType, isEditable,\n" +
    "    scrollX: window.scrollX, scrollY: window.scrollY,\n" +
    "  };\n" +
    "}\n" +
    "function frameOffset(frameUrl, frameName) {\n" +
    "  const vw = window.innerWidth || document.documentElement.clientWidth;\n" +
    "  const vh = window.innerHeight || document.documentElement.clientHeight;\n" +
    "  for (const ifr of document.querySelectorAll('iframe, frame')) {\n" +
    "    try {\n" +
    "      const src = ifr.src || '';\n" +
    "      const nm = ifr.name || '';\n" +
    "      if ((frameName && nm === frameName) || (frameUrl && src && frameUrl.includes(src))) {\n" +
    "        const r = ifr.getBoundingClientRect();\n" +
    "        const st = getComputedStyle(ifr);\n" +
    "        const bl = parseFloat(st.borderLeftWidth || '0') + parseFloat(st.paddingLeft || '0');\n" +
    "        const bt = parseFloat(st.borderTopWidth || '0') + parseFloat(st.paddingTop || '0');\n" +
    "        return { x: r.left + bl, y: r.top + bt, vw, vh };\n" +
    "      }\n" +
    "    } catch (_) {}\n" +
    "  }\n" +
    "  return { x: 0, y: 0, vw, vh };\n" +
    "}\n" +
    `Object.defineProperty(globalThis, ${JSON.stringify(ISO_GLOBAL)}, { value: { inspect, frameOffset } });\n` +
    "return true;\n" +
    "})()"
  );
}

export class IsolatedWorld {
  private readonly page: any;
  private readonly cdp: CdpLike;
  private readonly ctxByFrame = new Map<string, number>();
  private readonly bootstrapped = new Set<number>();

  constructor(page: any, cdp: CdpLike) {
    this.page = page;
    this.cdp = cdp;
  }

  private async findFrameId(frame?: any): Promise<string> {
    const tree = await this.cdp.send("Page.getFrameTree");
    const root = tree.frameTree;
    const mainFrame = typeof this.page.mainFrame === "function" ? this.page.mainFrame() : null;
    if (!frame || (mainFrame && frame === mainFrame)) {
      return root.frame.id;
    }

    const targetUrl = typeof frame.url === "function" ? frame.url() : frame.url;
    const targetName = typeof frame.name === "function" ? frame.name() : frame.name;

    const walk = (node: any): string | null => {
      const f = node.frame;
      if ((targetName && f.name === targetName) || (targetUrl && f.url === targetUrl)) {
        return f.id;
      }
      for (const ch of node.childFrames ?? []) {
        const found = walk(ch);
        if (found) return found;
      }
      return null;
    };

    return walk(root) ?? root.frame.id;
  }

  private async ensureContext(frameId: string): Promise<number> {
    const existing = this.ctxByFrame.get(frameId);
    if (existing !== undefined && this.bootstrapped.has(existing)) {
      try {
        const res = await this.cdp.send("Runtime.evaluate", {
          contextId: existing,
          expression: `Boolean(globalThis.${ISO_GLOBAL})`,
          returnByValue: true,
        });
        if (res?.result?.value === true) return existing;
      } catch {
        // context died across navigation
      }
    }

    const created = await this.cdp.send("Page.createIsolatedWorld", {
      frameId,
      worldName: "",
      grantUniveralAccess: false,
    });
    const ctxId = Number(created.executionContextId);
    this.ctxByFrame.set(frameId, ctxId);
    await this.cdp.send("Runtime.evaluate", {
      contextId: ctxId,
      expression: buildBootstrapJs(),
      returnByValue: true,
    });
    this.bootstrapped.add(ctxId);
    return ctxId;
  }

  async evalInFrame(expression: string, frame?: any): Promise<any> {
    const fid = await this.findFrameId(frame);
    const ctxId = await this.ensureContext(fid);
    const res = await this.cdp.send("Runtime.evaluate", {
      contextId: ctxId,
      expression,
      returnByValue: true,
    });
    return res?.result?.value;
  }

  async inspectSelector(selector: string, frame?: any): Promise<SelectorInspection> {
    const info = await this.evalInFrame(
      `globalThis.${ISO_GLOBAL}.inspect(${JSON.stringify(selector)})`,
      frame,
    );
    if (!info || typeof info !== "object") return { found: false };

    const mainFrame = typeof this.page.mainFrame === "function" ? this.page.mainFrame() : null;
    if (info.found && frame && mainFrame && frame !== mainFrame) {
      let ox = 0;
      let oy = 0;
      let topVw = Number(info.viewport?.width ?? 1280);
      let topVh = Number(info.viewport?.height ?? 720);
      let cur = frame;
      while (cur && cur !== mainFrame) {
        const parent = typeof cur.parentFrame === "function" ? cur.parentFrame() : cur.parentFrame;
        if (!parent) break;
        const curUrl = typeof cur.url === "function" ? cur.url() : cur.url ?? "";
        const curName = typeof cur.name === "function" ? cur.name() : cur.name ?? "";
        const off = await this.evalInFrame(
          `globalThis.${ISO_GLOBAL}.frameOffset(${JSON.stringify(curUrl)}, ${JSON.stringify(curName)})`,
          parent,
        );
        if (off && typeof off === "object") {
          ox += Number(off.x ?? 0);
          oy += Number(off.y ?? 0);
          if (parent === mainFrame && off.vw && off.vh) {
            topVw = Number(off.vw);
            topVh = Number(off.vh);
          }
        }
        cur = parent;
      }
      if (info.box) {
        info.box.x = Number(info.box.x) + ox;
        info.box.y = Number(info.box.y) + oy;
        const cx = info.box.x + Number(info.box.width) * 0.5;
        const cy = info.box.y + Number(info.box.height) * 0.5;
        info.viewport = { width: topVw, height: topVh };
        info.inViewport = cx >= 0 && cx <= topVw && cy >= 0 && cy <= topVh;
      }
    }
    return info as SelectorInspection;
  }
}
