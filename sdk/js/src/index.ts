/**
 * Kuromium TypeScript/Node SDK — full-parity stealth Chromium controller for
 * Playwright, Puppeteer, and raw CDP (RFC-0001 Wave 5 & Wave 7).
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";

export type GpuMode = "swiftshader" | "hardware" | "auto";
export type HumanPreset = "default" | "careful" | "fast";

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
  args?: string[];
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
      // race winner or filesystem without hard links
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

export async function getPersona(cdpSession: { send: (m: string, p?: any) => Promise<any> }) {
  return cdpSession.send("Kuromium.getPersona", {});
}

export async function setPersona(
  cdpSession: { send: (m: string, p?: any) => Promise<any> },
  overrides: Record<string, unknown>,
) {
  return cdpSession.send("Kuromium.setPersona", overrides);
}

export async function onRestore(
  cdpSession: { send: (m: string, p?: any) => Promise<any> },
  params: Record<string, unknown> = {},
) {
  return cdpSession.send("Kuromium.onRestore", params);
}

/**
 * Isolated-World selector inspection (zero main-world DOM monkey-patch leaks).
 */
export async function inspectInIsolatedWorld(
  cdpSession: { send: (m: string, p?: any) => Promise<any> },
  selector: string,
): Promise<{ found: boolean; visible?: boolean; box?: { x: number; y: number; width: number; height: number } }> {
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
  cdpSession: { send: (m: string, p?: any) => Promise<any> },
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
  cdpSession: { send: (m: string, p?: any) => Promise<any> },
  selector: string,
  from = { x: 80, y: 80 },
) {
  const info = await inspectInIsolatedWorld(cdpSession, selector);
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

export async function launch(playwrightChromium: any, opts: KuromiumLaunchOptions = {}) {
  const launchOpts = buildLaunchOptions(opts);
  return playwrightChromium.launch(launchOpts);
}

export async function launchPersistentContext(
  playwrightChromium: any,
  userDataDir: string,
  opts: KuromiumLaunchOptions & Record<string, unknown> = {},
) {
  const seed = ensurePersistentSeed(userDataDir, opts.seed);
  const launchOpts = buildLaunchOptions({ ...opts, seed });
  seedWidevineHint(userDataDir, launchOpts.executablePath);
  return playwrightChromium.launchPersistentContext(userDataDir, launchOpts);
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
