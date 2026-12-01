/**
 * Kuromium TypeScript/Node SDK — full-parity stealth Chromium controller for
 * Playwright, Puppeteer, and raw CDP.
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";
import { spawnSync } from "node:child_process";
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
export { Passkeys, attachPasskeys } from "./passkeys.ts";
export type {
  PasskeyInfo,
  PasskeyOptions,
  PasskeyRecord,
  PasskeyRequest,
  PasskeyRequestEnded,
  PasskeyRequestKind,
  PasskeyStore,
} from "./passkeys.ts";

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
  /** Rejected: SOCKS5 UDP ASSOCIATE is not implemented. */
  socks5Udp?: boolean;
  remoteDns?: boolean;
  gpuMode?: GpuMode;
  /** Root variables only; derived keys are rejected. */
  persona?: Record<string, unknown>;
  devicePixelRatio?: number;
  deviceClass?: "desktop" | "laptop";
  catalogIndex?: number;
  uiLocale?: string;
  officeFonts?: boolean;
  windowsHello?: boolean;
  webcam?: boolean;
  bluetooth?: boolean;
  /** undefined = auto (user namespaces available). */
  sandbox?: boolean;
  /**
   * Real-Chrome tab lifecycle: drops Playwright's throttling/backgrounding/bfcache
   * switches and ignores its per-page focus emulation, so background tabs are
   * hidden, throttled and frozen by Chrome itself. Interact only with the front
   * tab (`page.bringToFront()` first), as a person would.
   */
  stripAutomationLifecycle?: boolean;
  /** Real Windows fonts directory (font mode "real"). */
  fontDir?: string;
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
  "devicePixelRatio",
  "deviceClass",
  "catalogIndex",
  "uiLocale",
  "officeFonts",
  "windowsHello",
  "webcam",
  "bluetooth",
  "sandbox",
  "stripAutomationLifecycle",
  "fontDir",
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
  const perMilestone: string[] = [];
  for (const root of ["/work/chromium/src/out", path.join(home, "build", "kuromium", "chromium", "src", "out")]) {
    try {
      const dirs = fs.readdirSync(root);
      for (const prefix of ["release-m", "dev-m"]) {
        for (const d of dirs.filter((n) => n.startsWith(prefix)).sort().reverse()) {
          perMilestone.push(path.join(root, d, "kuromium"));
        }
      }
    } catch {
      // root absent
    }
  }
  const candidates = [
    ...perMilestone,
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

export const PERSONA_ROOT_KEYS = new Set<string>([
  "seed", "os", "languages", "uiLocale", "timezone", "keyboardLayout",
  "prefersDarkMode", "colorScheme", "geoLatitude", "geoLongitude", "geoAccuracy",
  "geoEnabled", "webrtcPolicy", "webrtcPublicIp", "ipv4Only", "proxied", "noiseMode",
  "audioNoiseEnabled", "rectsNoiseEnabled", "hardwareGpuMode", "devicePixelRatio",
  "deviceClass", "catalogIndex", "officeFonts", "windowsHello", "hasWebcam",
  "bluetoothAvailable",
]);

/** Throws for derived/unknown persona keys (the browser rejects them as well). */
export function validateRootOverrides(overrides: Record<string, unknown>): Record<string, unknown> {
  const bad = Object.keys(overrides).filter((k) => k !== "scope" && !PERSONA_ROOT_KEYS.has(k));
  if (bad.length) {
    throw new Error(
      `Kuromium personas only accept root variables; derived keys are sampled by the browser: ${bad.sort().join(", ")}`,
    );
  }
  return overrides;
}

export function userNamespaceSandboxAvailable(): boolean {
  if (process.platform !== "linux") return true;
  try {
    return spawnSync("unshare", ["--user", "--map-root-user", "true"], { stdio: "ignore", timeout: 5000 }).status === 0;
  } catch {
    return false;
  }
}

const COMPAT_FONT_WARNING =
  "compat font mode: bundled open fonts approximate Windows Latin metrics and include no non-Latin script fonts (CJK, Thai, Indic, ...); pass fontDir (KUROMIUM_FONT_DIR) with a Windows Fonts directory for real fonts.";
let compatFontWarned = false;

/** `fontDir` is applied by the `kuromium` launcher wrapper; a bare `chrome` would silently ignore it. */
function checkFontWrapper(executablePath: string): void {
  const ok = path.basename(executablePath) === "kuromium" &&
    fs.existsSync(path.join(path.dirname(executablePath), "fonts", "fonts-real.conf.template"));
  if (!ok) {
    throw new Error(
      `fontDir needs the kuromium launcher wrapper (with fonts/fonts-real.conf.template next to it); ${executablePath} is not one. Point executablePath at <out dir or package>/kuromium.`,
    );
  }
}

export function buildLaunchOptions(opts: KuromiumLaunchOptions = {}) {
  if (opts.socks5Udp) {
    throw new Error(
      "socks5Udp is not supported: Kuromium does not implement SOCKS5 UDP ASSOCIATE, so WebRTC UDP would leave the proxy.",
    );
  }
  const headless = opts.headless ?? true;
  const gpuMode: GpuMode = opts.gpuMode ?? "swiftshader";
  const hasDri =
    process.platform === "linux" &&
    fs.existsSync("/dev/dri") &&
    fs.readdirSync("/dev/dri").some((n) => n.startsWith("renderD"));
  const useSwiftshader = gpuMode === "swiftshader" || (gpuMode === "auto" && !hasDri);

  const useSandbox = opts.sandbox ?? userNamespaceSandboxAvailable();
  const args: string[] = useSandbox ? ["--disable-dev-shm-usage"] : ["--no-sandbox", "--disable-dev-shm-usage"];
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
    validateRootOverrides(opts.persona);
    const tmp = path.join(os.tmpdir(), `kuromium-js-${crypto.randomUUID()}.kuromium-tmp.json`);
    fs.writeFileSync(tmp, JSON.stringify(opts.persona), "utf-8");
    args.push(`--kuromium-persona-file=${tmp}`);
  }

  const tz = opts.timezone ?? opts.timezoneId;
  const langs =
    opts.languages ??
    (opts.locale ? `${opts.locale},${opts.locale.split("-")[0]}` : undefined);

  if (opts.seed !== undefined) args.push(`--kuromium-seed=${opts.seed}`);
  if (opts.os) {
    if (["macos", "mac", "darwin"].includes(opts.os.toLowerCase()) && os.arch() !== "arm64") {
      throw new Error(
        "os='macos' needs an arm64 host: every macOS persona is Apple Silicon, whose UA-CH architecture is 'arm', and the CPU architecture stays locked to the host.",
      );
    }
    args.push(`--kuromium-os=${opts.os}`);
  }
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
  if (proxyObj?.server) args.push("--kuromium-proxied");
  if (opts.devicePixelRatio !== undefined) args.push(`--kuromium-dpr=${opts.devicePixelRatio}`);
  if (opts.deviceClass) args.push(`--kuromium-device-class=${opts.deviceClass}`);
  if (opts.catalogIndex !== undefined) args.push(`--kuromium-catalog-index=${opts.catalogIndex}`);
  if (opts.uiLocale) args.push(`--kuromium-ui-locale=${opts.uiLocale}`);
  for (const [flag, val] of [
    ["office-fonts", opts.officeFonts],
    ["windows-hello", opts.windowsHello],
    ["webcam", opts.webcam],
    ["bluetooth", opts.bluetooth],
  ] as const) {
    if (val !== undefined) args.push(`--kuromium-${flag}=${val ? "on" : "off"}`);
  }
  if (opts.stripAutomationLifecycle) args.push("--kuromium-strip-automation-lifecycle");
  if (opts.args) args.push(...opts.args);

  const ignoreDefaultArgs = [
    "--enable-automation",
    "--disable-popup-blocking",
    "--disable-ipc-flooding-protection",
    "--hide-scrollbars",
  ];
  if (!useSwiftshader) ignoreDefaultArgs.push("--enable-unsafe-swiftshader");

  const executablePath = resolveBinaryPath(opts.executablePath);
  if (opts.fontDir) checkFontWrapper(executablePath);
  else if (!process.env.KUROMIUM_FONT_DIR && !compatFontWarned) {
    compatFontWarned = true;
    process.emitWarning(COMPAT_FONT_WARNING);
  }
  return {
    executablePath,
    headless,
    ignoreDefaultArgs,
    args,
    chromiumSandbox: useSandbox,
    ...(opts.fontDir ? { env: { ...process.env, KUROMIUM_FONT_DIR: opts.fontDir } } : {}),
    ...(proxyObj ? { proxy: proxyObj } : {}),
  };
}

const VIEWPORT_KEYS = ["viewport", "screen", "deviceScaleFactor", "isMobile"];

/** default to the real persona-sized window, not a 1280x720 viewport. */
export function defaultRealWindow(browser: any): any {
  for (const name of ["newContext", "newPage"]) {
    const orig = browser?.[name]?.bind(browser);
    if (!orig) continue;
    browser[name] = (ctxOpts: Record<string, unknown> = {}) =>
      orig(VIEWPORT_KEYS.some((k) => k in ctxOpts) ? ctxOpts : { viewport: null, ...ctxOpts });
  }
  return browser;
}

export async function getPersona(cdpSession: CdpLike, scope?: string) {
  return cdpSession.send("Kuromium.getPersona", scope ? { scope } : {});
}

/** Only on a fresh (not yet navigated) context; root variables only. A persona is fixed once its context navigated. */
export async function setPersona(cdpSession: CdpLike, overrides: Record<string, unknown>) {
  return cdpSession.send("Kuromium.setPersona", validateRootOverrides(overrides));
}

/** Desktop states of the browser window that holds a tab (Windows semantics). */
export type WindowState = "active" | "inactive" | "occluded" | "minimized";

export interface TabLifecycle {
  /** Chromium's WebContents visibility: "occluded" pages are hidden to the page. */
  visibility: "visible" | "hidden" | "occluded";
  windowState?: WindowState;
  /** Whether this tab carries a Kuromium.setFreezingVote vote. */
  freezingVote: boolean;
  /** Performance-manager lifecycle state is frozen. */
  frozen?: boolean;
  /** Chrome's reasons the page cannot be frozen right now (e.g. "visible", "recently visible"). */
  cannotFreezeReasons?: string[];
}

/**
 * Put the browser window holding a tab into a desktop state: "active" (foreground),
 * "inactive" (another app in front, Chrome uncovered: blur only), "occluded"
 * (covered: blur, then hidden), "minimized". Only the window's front tab is
 * affected; nothing is frozen. `targetId` is any tab of the window (default: the
 * page session's own tab); `Browser.getWindowForTarget` gives the window id.
 */
export async function setWindowState(
  cdpSession: CdpLike,
  state: WindowState,
  targetId?: string,
): Promise<TabLifecycle> {
  return cdpSession.send("Kuromium.setWindowState", targetId ? { state, targetId } : { state });
}

/**
 * Cast (or release) the freezing vote Chrome casts for tabs of a collapsed tab
 * group. Chrome then freezes the tab once its own policy allows it (hidden for
 * 5 minutes, not audible, no WebRTC/Web Locks/...), and unfreezes it whenever
 * it becomes visible.
 */
export async function setFreezingVote(
  cdpSession: CdpLike,
  vote: boolean,
  targetId?: string,
): Promise<TabLifecycle> {
  return cdpSession.send("Kuromium.setFreezingVote", targetId ? { vote, targetId } : { vote });
}

/** Browser-side lifecycle state of a tab, read without touching the page. */
export async function getTabLifecycle(cdpSession: CdpLike, targetId?: string): Promise<TabLifecycle> {
  return cdpSession.send("Kuromium.getTabLifecycle", targetId ? { targetId } : {});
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
  const browser = defaultRealWindow(await playwrightChromium.launch(launchOpts));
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
  const launchOpts: Record<string, any> = { ...buildLaunchOptions({ ...kuromiumOpts, seed }), ...pwOpts };
  if (!VIEWPORT_KEYS.some((k) => k in pwOpts)) launchOpts.viewport = null;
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
