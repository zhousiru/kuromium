/**
 * Kuromium TypeScript/Node SDK — full-parity stealth Chromium controller for
 * Playwright, Puppeteer, and raw CDP.
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";
import {
  HUMAN_PRESETS,
  HumanEngine,
  IsolatedWorld,
  patchBrowser,
  patchContext,
  patchPage,
  resolveHumanConfig,
} from "./human/index.ts";
import type { CdpLike, HumanConfig, HumanPreset, PatchOptions, SelectorInspection } from "./human/index.ts";

export {
  HUMAN_PRESETS,
  HumanEngine,
  IsolatedWorld,
  patchBrowser,
  patchContext,
  patchPage,
  resolveHumanConfig,
};
export type { CdpLike, HumanConfig, HumanPreset, PatchOptions, SelectorInspection };

export type GpuMode = "swiftshader" | "hardware" | "auto";

export interface KuromiumLaunchOptions {
  executablePath?: string;
  headless?: boolean;
  seed?: number | string;
  os?: "Windows" | "macOS" | "Linux";
  timezone?: string;
  languages?: string;
  locale?: string;
  timezoneId?: string;
  webrtcIp?: string;
  geo?: { latitude: number; longitude: number; accuracy?: number };
  noiseMode?: "deterministic" | "off";
  audioNoise?: boolean;
  rectsNoise?: boolean;
  colorScheme?: "light" | "dark";
  keyboardLayout?: string;
  ipv4Only?: boolean;
  socks5Udp?: boolean;
  remoteDns?: boolean;
  gpuMode?: GpuMode;
  persona?: Record<string, unknown>;
  proxy?: string | { server: string; username?: string; password?: string; bypass?: string };
  humanize?: boolean;
  humanPreset?: HumanPreset;
  humanConfig?: Partial<HumanConfig>;
  args?: string[];
}

const KUROMIUM_OPTION_KEYS = new Set<string>([
  "executablePath",
  "headless",
  "seed",
  "os",
  "timezone",
  "languages",
  "locale",
  "timezoneId",
  "webrtcIp",
  "geo",
  "noiseMode",
  "audioNoise",
  "rectsNoise",
  "colorScheme",
  "keyboardLayout",
  "ipv4Only",
  "socks5Udp",
  "remoteDns",
  "gpuMode",
  "persona",
  "proxy",
  "humanize",
  "humanPreset",
  "humanConfig",
  "args",
]);

function splitLaunchOptions(opts: Record<string, any> = {}): {
  kuromiumOpts: KuromiumLaunchOptions;
  pwOpts: Record<string, any>;
} {
  const kuromiumOpts: Record<string, any> = {};
  const pwOpts: Record<string, any> = {};
  for (const [k, v] of Object.entries(opts)) {
    if (KUROMIUM_OPTION_KEYS.has(k)) {
      kuromiumOpts[k] = v;
    } else {
      pwOpts[k] = v;
    }
  }
  return { kuromiumOpts: kuromiumOpts as KuromiumLaunchOptions, pwOpts };
}

export function resolveBinaryPath(explicit?: string): string {
  if (explicit) return explicit;
  if (process.env.KUROMIUM_BINARY) return process.env.KUROMIUM_BINARY;
  const home = os.homedir();
  const candidates = [
    "/work/chromium/src/out/release/kuromium",
    "/work/chromium/src/out/dev/kuromium",
    path.join(home, "build", "kuromium", "chromium", "src", "out", "release", "kuromium"),
    path.join(home, "build", "kuromium", "chromium", "src", "out", "dev", "kuromium"),
    path.join(home, ".kuromium", "kuromium"),
    "/opt/kuromium/kuromium",
    "/usr/local/bin/kuromium",
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  throw new Error("Kuromium binary not found. Pass executablePath or set KUROMIUM_BINARY.");
}

export function ensurePersistentSeed(userDataDir: string, explicitSeed?: number | string): number | string {
  if (explicitSeed !== undefined) return explicitSeed;
  const seedFile = path.join(userDataDir, ".kuromium-seed");
  try {
    const raw = fs.readFileSync(seedFile, "ascii").trim();
    if (/^\d+$/.test(raw)) return raw;
  } catch {
    // create below
  }
  fs.mkdirSync(userDataDir, { recursive: true });
  const seed = String(crypto.randomInt(100000, 2 ** 47));
  const tmp = path.join(userDataDir, `.kuromium-seed.${crypto.randomUUID()}.tmp`);
  try {
    fs.writeFileSync(tmp, `${seed}\n`, "ascii");
    try {
      fs.linkSync(tmp, seedFile);
    } catch {
      if (!fs.existsSync(seedFile)) {
        fs.writeFileSync(seedFile, `${seed}\n`, { encoding: "ascii", flag: "wx" });
      }
    }
  } finally {
    try {
      fs.unlinkSync(tmp);
    } catch {
      // ignore
    }
  }
  try {
    return fs.readFileSync(seedFile, "ascii").trim() || seed;
  } catch {
    return seed;
  }
}

export function seedWidevineHint(userDataDir: string, binaryPath: string): string | null {
  if (process.platform !== "linux") return null;
  const disabled = (process.env.KUROMIUM_WIDEVINE ?? "").trim().toLowerCase();
  if (["0", "false", "off", "no"].includes(disabled)) return null;
  const cacheDir = process.env.KUROMIUM_CACHE_DIR || path.join(os.homedir(), ".kuromium");
  const candidates = process.env.KUROMIUM_WIDEVINE_CDM
    ? [process.env.KUROMIUM_WIDEVINE_CDM]
    : [path.join(path.dirname(binaryPath), "WidevineCdm"), path.join(cacheDir, "WidevineCdm")];
  for (const dir of candidates) {
    if (dir && fs.existsSync(path.join(dir, "manifest.json"))) {
      const resolved = fs.realpathSync(dir);
      const hintDir = path.join(userDataDir, "WidevineCdm");
      fs.mkdirSync(hintDir, { recursive: true });
      const hintFile = path.join(hintDir, "latest-component-updated-widevine-cdm");
      fs.writeFileSync(hintFile, JSON.stringify({ Path: resolved }), "utf-8");
      return hintFile;
    }
  }
  return null;
}

export function buildLaunchOptions(opts: KuromiumLaunchOptions = {}) {
  const headless = opts.headless ?? true;
  const gpuMode: GpuMode = opts.gpuMode ?? "swiftshader";
  const hasDri =
    process.platform === "linux" &&
    fs.existsSync("/dev/dri") &&
    fs.readdirSync("/dev/dri").some((n) => n.startsWith("renderD"));
  const useSwiftshader = gpuMode === "swiftshader" || (gpuMode === "auto" && !hasDri);

  const args: string[] = ["--no-sandbox", "--disable-dev-shm-usage"];
  if (useSwiftshader) {
    args.push(
      "--use-angle=swiftshader",
      "--enable-unsafe-swiftshader",
      "--enable-unsafe-webgpu",
      "--enable-features=Vulkan",
      "--use-webgpu-adapter=swiftshader",
      "--kuromium-gpu-mode=swiftshader",
    );
  } else {
    args.push("--kuromium-gpu-mode=hardware");
  }
  if (headless) args.push("--headless=new");

  const proxyObj = typeof opts.proxy === "string" ? { server: opts.proxy } : opts.proxy;
  if (proxyObj?.server && (opts.remoteDns ?? true) && proxyObj.server.toLowerCase().startsWith("socks")) {
    args.push("--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1");
  }

  if (opts.persona) {
    const tmp = path.join(os.tmpdir(), `kuromium-js-${crypto.randomUUID()}.kuromium-tmp.json`);
    fs.writeFileSync(tmp, JSON.stringify(opts.persona), "utf-8");
    args.push(`--kuromium-persona-file=${tmp}`);
  }

  const tz = opts.timezone ?? opts.timezoneId;
  const langs =
    opts.languages ??
    (opts.locale ? `${opts.locale},${opts.locale.split("-")[0]}` : undefined);

  if (opts.seed !== undefined) args.push(`--kuromium-seed=${opts.seed}`);
  if (opts.os) args.push(`--kuromium-os=${opts.os}`);
  if (tz) args.push(`--kuromium-timezone=${tz}`);
  if (langs) args.push(`--kuromium-languages=${langs}`);
  if (opts.webrtcIp) args.push(`--kuromium-webrtc-ip=${opts.webrtcIp}`);
  if (opts.geo) {
    args.push(`--kuromium-geo=${opts.geo.latitude},${opts.geo.longitude},${opts.geo.accuracy ?? 50}`);
  }
  if (opts.noiseMode) args.push(`--kuromium-noise-mode=${opts.noiseMode}`);
  if (opts.audioNoise !== undefined) args.push(`--kuromium-audio-noise=${opts.audioNoise ? "on" : "off"}`);
  if (opts.rectsNoise !== undefined) args.push(`--kuromium-rects-noise=${opts.rectsNoise ? "on" : "off"}`);
  if (opts.colorScheme) args.push(`--kuromium-color-scheme=${opts.colorScheme}`);
  if (opts.keyboardLayout) args.push(`--kuromium-keyboard-layout=${opts.keyboardLayout}`);
  if (opts.ipv4Only) args.push("--kuromium-ipv4-only");
  if (opts.socks5Udp) args.push("--kuromium-socks5-udp");
  if (opts.args) args.push(...opts.args);

  const ignoreDefaultArgs = [
    "--enable-automation",
    "--disable-popup-blocking",
    "--disable-ipc-flooding-protection",
    "--hide-scrollbars",
  ];
  if (!useSwiftshader) ignoreDefaultArgs.push("--enable-unsafe-swiftshader");

  return {
    executablePath: resolveBinaryPath(opts.executablePath),
    headless,
    ignoreDefaultArgs,
    args,
    ...(proxyObj ? { proxy: proxyObj } : {}),
  };
}

export async function getPersona(cdpSession: CdpLike, scope?: string) {
  return cdpSession.send("Kuromium.getPersona", scope ? { scope } : {});
}

export async function setPersona(cdpSession: CdpLike, overrides: Record<string, unknown>) {
  return cdpSession.send("Kuromium.setPersona", overrides);
}

export async function onRestore(cdpSession: CdpLike, params: Record<string, unknown> = {}) {
  return cdpSession.send("Kuromium.onRestore", params);
}

/**
 * Isolated-World selector inspection (zero main-world DOM monkey-patch leaks).
 */
export async function inspectInIsolatedWorld(
  cdpSession: CdpLike,
  selector: string,
  page?: any,
  frame?: any,
): Promise<SelectorInspection> {
  if (page) {
    const world = new IsolatedWorld(page, cdpSession);
    return world.inspectSelector(selector, frame);
  }
  const { frameTree } = await cdpSession.send("Page.getFrameTree");
  const { executionContextId } = await cdpSession.send("Page.createIsolatedWorld", {
    frameId: frameTree.frame.id,
    worldName: "",
    grantUniveralAccess: false,
  });
  const expr = `(() => {
    const el = document.querySelector(${JSON.stringify(selector)});
    if (!el) return { found: false };
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return {
      found: true,
      visible: st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0,
      box: { x: r.left, y: r.top, width: r.width, height: r.height }
    };
  })()`;
  const res = await cdpSession.send("Runtime.evaluate", {
    contextId: executionContextId,
    expression: expr,
    returnByValue: true,
  });
  return res?.result?.value ?? { found: false };
}

export async function humanMove(
  page: any,
  cdpSession: CdpLike,
  from: { x: number; y: number },
  to: { x: number; y: number },
) {
  const { points } = await cdpSession.send("Kuromium.humanTrajectory", {
    fromX: from.x,
    fromY: from.y,
    toX: to.x,
    toY: to.y,
  });
  for (const pt of points ?? []) {
    await page.mouse.move(pt.x, pt.y);
    await new Promise((r) => setTimeout(r, Math.max(2, pt.dtMs)));
  }
}

export async function humanClick(
  page: any,
  cdpSession: CdpLike,
  selector: string,
  from = { x: 80, y: 80 },
) {
  const info = await inspectInIsolatedWorld(cdpSession, selector, page);
  if (!info.found || !info.box) throw new Error(`Element not found: ${selector}`);
  const tx = info.box.x + info.box.width * (0.35 + Math.random() * 0.3);
  const ty = info.box.y + info.box.height * (0.35 + Math.random() * 0.3);
  await humanMove(page, cdpSession, from, { x: tx, y: ty });
  await new Promise((r) => setTimeout(r, 45 + Math.random() * 30));
  await page.mouse.down();
  await new Promise((r) => setTimeout(r, 78 + Math.random() * 45));
  await page.mouse.up();
  return { x: tx, y: ty };
}

export async function humanScrollPlan(
  cdpSession: CdpLike,
  deltaY: number,
  seed?: number,
): Promise<Array<{ deltaY: number; dtMs: number }>> {
  const res = await cdpSession.send("Kuromium.humanScrollPlan", {
    deltaY,
    ...(seed !== undefined ? { seed } : {}),
  });
  return res?.steps ?? [];
}

export async function humanTypePlan(
  cdpSession: CdpLike,
  text: string,
  seed?: number,
): Promise<Array<{ delayMs: number; holdMs: number }>> {
  const res = await cdpSession.send("Kuromium.humanTypePlan", {
    text,
    ...(seed !== undefined ? { seed } : {}),
  });
  return res?.steps ?? [];
}

export async function humanScroll(
  page: any,
  deltaY: number,
  opts: { deltaX?: number; preset?: HumanPreset; config?: Partial<HumanConfig> } = {},
) {
  const engine: HumanEngine =
    page?._kuromiumHumanEngine ??
    new HumanEngine(page, resolveHumanConfig(opts.preset, opts.config));
  await engine.scrollBy(opts.deltaX ?? 0, deltaY);
}

export async function humanFill(
  page: any,
  selector: string,
  value: string,
  opts: { frame?: any; timeout?: number; preset?: HumanPreset; config?: Partial<HumanConfig> } = {},
) {
  const engine: HumanEngine =
    page?._kuromiumHumanEngine ??
    new HumanEngine(page, resolveHumanConfig(opts.preset, opts.config));
  await engine.fill(selector, value, { frame: opts.frame, timeout: opts.timeout });
}

export async function humanType(
  page: any,
  text: string,
  opts: { allowTypos?: boolean; preset?: HumanPreset; config?: Partial<HumanConfig> } = {},
) {
  const engine: HumanEngine =
    page?._kuromiumHumanEngine ??
    new HumanEngine(page, resolveHumanConfig(opts.preset, opts.config));
  await engine.typeText(text, { allowTypos: opts.allowTypos });
}

export async function launch(
  playwrightChromium: any,
  opts: KuromiumLaunchOptions & Record<string, unknown> = {},
) {
  const { kuromiumOpts, pwOpts } = splitLaunchOptions(opts);
  const launchOpts = { ...buildLaunchOptions(kuromiumOpts), ...pwOpts };
  const browser = await playwrightChromium.launch(launchOpts);
  if (kuromiumOpts.humanize) {
    patchBrowser(browser, {
      preset: kuromiumOpts.humanPreset,
      config: kuromiumOpts.humanConfig,
    });
  }
  return browser;
}

export async function launchContext(
  playwrightChromium: any,
  opts: KuromiumLaunchOptions & Record<string, unknown> = {},
) {
  const { viewport, ...rest } = opts;
  const browser = await launch(playwrightChromium, rest);
  const ctxOpts: Record<string, unknown> = {};
  if (viewport !== undefined) ctxOpts.viewport = viewport;
  const ctx = await browser.newContext(ctxOpts);
  const origClose = ctx.close.bind(ctx);
  ctx.close = async () => {
    try {
      await origClose();
    } finally {
      await browser.close();
    }
  };
  return ctx;
}

export async function launchPersistentContext(
  playwrightChromium: any,
  userDataDir: string,
  opts: KuromiumLaunchOptions & Record<string, unknown> = {},
) {
  const { kuromiumOpts, pwOpts } = splitLaunchOptions(opts);
  const seed = ensurePersistentSeed(userDataDir, kuromiumOpts.seed);
  const launchOpts = { ...buildLaunchOptions({ ...kuromiumOpts, seed }), ...pwOpts };
  seedWidevineHint(userDataDir, launchOpts.executablePath);
  const ctx = await playwrightChromium.launchPersistentContext(userDataDir, launchOpts);
  if (kuromiumOpts.humanize) {
    patchContext(ctx, {
      preset: kuromiumOpts.humanPreset,
      config: kuromiumOpts.humanConfig,
    });
  }
  return ctx;
}

export async function stealthScreenshot(
  page: { screenshot: (opts?: Record<string, unknown>) => Promise<unknown> },
  options: Record<string, unknown> = {},
) {
  return page.screenshot({ caret: "initial", ...options });
}

export function verifyEd25519Manifest(
  manifestBytes: Buffer,
  signatureB64: string,
  publicKeyPem: string,
): boolean {
  return crypto.verify(null, manifestBytes, publicKeyPem, Buffer.from(signatureB64, "base64"));
}
