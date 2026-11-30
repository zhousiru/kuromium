/**
 * Async humanized input engine backed by Isolated World + C++ kinematics.
 * Parity port of Python `kuromium/human/engine.py`.
 */

import type { HumanConfig } from "./config.ts";
import { IsolatedWorld } from "./world.ts";
import type { CdpLike, SelectorInspection } from "./world.ts";

const NO_TYPO_INPUT_TYPES = new Set(["number", "email", "password", "tel", "url", "date", "time"]);

const ADJACENT_KEYS: Record<string, string> = {
  a: "qwsz", b: "vghn", c: "xdfv", d: "erfcxs", e: "wsdr",
  f: "rtgvcd", g: "tyhbvf", h: "yujnbg", i: "ujko", j: "uikmnh",
  k: "iolmj", l: "opk", m: "njk", n: "bhjm", o: "iklp",
  p: "ol", q: "wa", r: "edft", s: "awedxz", t: "rfgy",
  u: "yhji", v: "cfgb", w: "qase", x: "zsdc", y: "tghu", z: "asx",
};

interface TrajectoryPoint {
  x: number;
  y: number;
  dtMs: number;
}

function randUniform(lo: number, hi: number): number {
  return lo + Math.random() * (hi - lo);
}

function randGaussian(mean: number, stdDev: number): number {
  const u1 = Math.max(1e-9, Math.random());
  const u2 = Math.random();
  return mean + stdDev * Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
}

function bezierPoints(
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  cfg: HumanConfig,
): TrajectoryPoint[] {
  const dist = Math.hypot(x1 - x0, y1 - y0);
  const steps = Math.max(cfg.minMoveSteps, Math.min(cfg.maxMoveSteps, Math.trunc(dist / 22.0) + cfg.minMoveSteps));
  const spread = Math.max(18.0, dist * 0.22);
  const c1x = x0 + (x1 - x0) * randUniform(0.22, 0.38) + randUniform(-spread, spread);
  const c1y = y0 + (y1 - y0) * randUniform(0.22, 0.38) + randUniform(-spread, spread);
  const c2x = x0 + (x1 - x0) * randUniform(0.62, 0.8) + randUniform(-spread * 0.6, spread * 0.6);
  const c2y = y0 + (y1 - y0) * randUniform(0.62, 0.8) + randUniform(-spread * 0.6, spread * 0.6);

  const pts: TrajectoryPoint[] = [];
  for (let i = 1; i <= steps; i++) {
    const u = i / steps;
    const t = u * u * u * (10.0 + u * (-15.0 + 6.0 * u));
    const mt = 1.0 - t;
    const px = mt ** 3 * x0 + 3 * mt ** 2 * t * c1x + 3 * mt * t ** 2 * c2x + t ** 3 * x1;
    const py = mt ** 3 * y0 + 3 * mt ** 2 * t * c1y + 3 * mt * t ** 2 * c2y + t ** 3 * y1;
    const speedFactor = 1.0 - 0.45 * Math.sin(Math.PI * u);
    const dt = Math.max(4.0, 14.0 * speedFactor + randUniform(-2.0, 4.0));
    pts.push({ x: px, y: py, dtMs: dt });
  }

  if (dist > 80.0 && Math.random() < cfg.overshootChance) {
    const ang = Math.atan2(y1 - y0, x1 - x0) + randUniform(-0.35, 0.35);
    const over = randUniform(cfg.overshootPxMin, cfg.overshootPxMax);
    const ox = x1 + Math.cos(ang) * over;
    const oy = y1 + Math.sin(ang) * over;
    pts.push({ x: ox, y: oy, dtMs: randUniform(10.0, 22.0) });
    pts.push({ x: (ox + x1) * 0.5, y: (oy + y1) * 0.5, dtMs: randUniform(14.0, 26.0) });
    pts.push({ x: x1, y: y1, dtMs: randUniform(14.0, 28.0) });
  }
  return pts;
}

function pickTargetPoint(box: { x: number; y: number; width: number; height: number }): { x: number; y: number } {
  const rx = Math.min(0.82, Math.max(0.18, randGaussian(0.5, 0.12)));
  const ry = Math.min(0.82, Math.max(0.18, randGaussian(0.5, 0.12)));
  return {
    x: Number(box.x) + Number(box.width) * rx,
    y: Number(box.y) + Number(box.height) * ry,
  };
}

/**
 * One-notch wheel steps covering (dx, dy), rounded to whole notches. A mouse wheel
 * moves in whole notches (100 px each at the Windows defaults), so a request is
 * rounded to the nearest notch count, with at least one notch for any request
 * larger than 1 px. Each step drives a single axis, like WM_MOUSEWHEEL / WM_MOUSEHWHEEL.
 */
function wheelNotches(dx: number, dy: number, notchPx: number): Array<[number, number]> {
  const steps: Array<[number, number]> = [];
  for (const [value, isY] of [[dy, true], [dx, false]] as Array<[number, boolean]>) {
    if (Math.abs(value) <= 1.0) continue;
    const count = Math.max(1, Math.round(Math.abs(value) / notchPx));
    const step = Math.sign(value) * notchPx;
    for (let i = 0; i < count; i++) steps.push(isY ? [0, step] : [step, 0]);
  }
  return steps;
}

function sleepMs(ms: number): Promise<void> {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export class HumanEngine {
  readonly page: any;
  readonly cfg: HumanConfig;
  private readonly rawMouse: any;
  private readonly rawKeyboard: any;
  private cdp: CdpLike | null = null;
  private world: IsolatedWorld | null = null;
  private x: number;
  private y: number;
  private isMacos = false;

  constructor(page: any, cfg: HumanConfig, rawMouse?: any, rawKeyboard?: any) {
    this.page = page;
    this.cfg = cfg;
    this.rawMouse = rawMouse ?? page.mouse;
    this.rawKeyboard = rawKeyboard ?? page.keyboard;
    this.x = randUniform(45.0, 210.0);
    this.y = randUniform(45.0, 160.0);
  }

  private async ensureCdp(): Promise<CdpLike> {
    if (!this.cdp) {
      this.cdp = await this.page.context().newCDPSession(this.page);
      this.world = new IsolatedWorld(this.page, this.cdp!);
      try {
        const persona = await this.cdp!.send("Kuromium.getPersona", {});
        this.isMacos = persona?.os === "macOS";
      } catch {
        this.isMacos = false;
      }
    }
    return this.cdp!;
  }

  async moveTo(x: number, y: number): Promise<void> {
    const cdp = await this.ensureCdp();
    let pts: TrajectoryPoint[];
    try {
      const res = await cdp.send("Kuromium.humanTrajectory", {
        fromX: this.x,
        fromY: this.y,
        toX: Number(x),
        toY: Number(y),
        seed: Math.floor(Math.random() * 2 ** 31),
      });
      pts = res?.points?.length ? res.points : bezierPoints(this.x, this.y, x, y, this.cfg);
    } catch {
      pts = bezierPoints(this.x, this.y, x, y, this.cfg);
    }
    for (const pt of pts) {
      await this.rawMouse.move(Number(pt.x), Number(pt.y));
      await sleepMs(Math.max(2.0, Number(pt.dtMs ?? 12.0)));
    }
    this.x = Number(x);
    this.y = Number(y);
  }

  async scrollBy(dx: number, dy: number): Promise<void> {
    for (const [stepX, stepY] of wheelNotches(Number(dx), Number(dy), this.cfg.scrollNotchPx)) {
      await this.rawMouse.wheel(stepX, stepY);
      await sleepMs(randUniform(this.cfg.scrollStepMsMin, this.cfg.scrollStepMsMax));
    }
  }

  private async waitAndScrollIntoView(
    selector: string,
    opts: { frame?: any; timeout?: number } = {},
  ): Promise<SelectorInspection> {
    await this.ensureCdp();
    const timeoutMs = opts.timeout ?? 30000;
    const deadline = Date.now() + timeoutMs;
    let last: SelectorInspection = { found: false };

    while (Date.now() < deadline) {
      const info = await this.world!.inspectSelector(selector, opts.frame);
      last = info;
      if (info.found && info.visible && info.box && info.viewport) {
        const cx = Number(info.box.x) + Number(info.box.width) * 0.5;
        const cy = Number(info.box.y) + Number(info.box.height) * 0.5;
        const vw = Number(info.viewport.width);
        const vh = Number(info.viewport.height);
        if (!info.inViewport) {
          const dy = cy < 40.0 || cy > vh - 40.0 ? cy - vh * randUniform(0.35, 0.58) : 0.0;
          const dx = cx < 20.0 || cx > vw - 20.0 ? cx - vw * 0.5 : 0.0;
          if (this.x <= 0 || this.x >= vw || this.y <= 0 || this.y >= vh) {
            await this.moveTo(vw * 0.5, vh * 0.5);
          }
          await this.scrollBy(dx, dy);
          await sleepMs(randUniform(40.0, 90.0));
          continue;
        }
        return info;
      }
      await sleepMs(40.0);
    }

    throw new Error(`Kuromium humanize: selector ${JSON.stringify(selector)} not actionable (last=${JSON.stringify(last)})`);
  }

  async click(
    selector: string,
    opts: { frame?: any; button?: "left" | "right" | "middle"; clickCount?: number; timeout?: number } = {},
  ): Promise<void> {
    const info = await this.waitAndScrollIntoView(selector, opts);
    const { x: tx, y: ty } = pickTargetPoint(info.box!);
    await this.moveTo(tx, ty);
    await sleepMs(randUniform(this.cfg.dwellBeforeClickMsMin, this.cfg.dwellBeforeClickMsMax));
    const count = Math.max(1, Math.trunc(opts.clickCount ?? 1));
    const button = opts.button ?? "left";
    for (let i = 0; i < count; i++) {
      await this.rawMouse.down({ button, clickCount: i + 1 });
      await sleepMs(randUniform(this.cfg.clickHoldMsMin, this.cfg.clickHoldMsMax));
      await this.rawMouse.up({ button, clickCount: i + 1 });
      if (i + 1 < count) {
        await sleepMs(randUniform(this.cfg.dblclickGapMsMin, this.cfg.dblclickGapMsMax));
      }
    }
  }

  async hover(selector: string, opts: { frame?: any; timeout?: number } = {}): Promise<void> {
    const info = await this.waitAndScrollIntoView(selector, opts);
    const { x: tx, y: ty } = pickTargetPoint(info.box!);
    await this.moveTo(tx, ty);
  }

  async typeText(text: string, opts: { allowTypos?: boolean } = {}): Promise<void> {
    const allowTypos = opts.allowTypos ?? true;
    let held: string | null = null;

    for (const ch of text) {
      const lower = ch.toLowerCase();
      const adj = ADJACENT_KEYS[lower];
      if (allowTypos && this.cfg.typoChance > 0 && adj && Math.random() < this.cfg.typoChance) {
        let wrong = adj[Math.floor(Math.random() * adj.length)];
        if (ch !== lower) wrong = wrong.toUpperCase();
        if (held) {
          await this.rawKeyboard.up(held);
          held = null;
        }
        await this.rawKeyboard.down(wrong);
        await sleepMs(randUniform(this.cfg.keyHoldMsMin, this.cfg.keyHoldMsMax));
        await this.rawKeyboard.up(wrong);
        await sleepMs(randUniform(this.cfg.typoPauseMsMin, this.cfg.typoPauseMsMax));
        await this.rawKeyboard.press("Backspace");
        await sleepMs(randUniform(this.cfg.keyDelayMsMin, this.cfg.keyDelayMsMax));
      }

      const delay = randUniform(this.cfg.keyDelayMsMin, this.cfg.keyDelayMsMax);
      const hold = randUniform(this.cfg.keyHoldMsMin, this.cfg.keyHoldMsMax);
      const isUpperAlpha = /^[A-Z]$/.test(ch);

      if (held && Math.random() < this.cfg.rolloverChance) {
        await sleepMs(delay * 0.55);
        if (isUpperAlpha) await this.rawKeyboard.down("Shift");
        await this.rawKeyboard.down(ch);
        await sleepMs(randUniform(12.0, 32.0));
        await this.rawKeyboard.up(held);
        held = ch;
        if (isUpperAlpha) {
          await sleepMs(hold * 0.5);
          await this.rawKeyboard.up(ch);
          await this.rawKeyboard.up("Shift");
          held = null;
        }
      } else {
        if (held) {
          await this.rawKeyboard.up(held);
          held = null;
        }
        await sleepMs(delay);
        if (isUpperAlpha) await this.rawKeyboard.down("Shift");
        await this.rawKeyboard.down(ch);
        await sleepMs(hold);
        await this.rawKeyboard.up(ch);
        if (isUpperAlpha) await this.rawKeyboard.up("Shift");
      }
    }

    if (held) {
      await sleepMs(randUniform(this.cfg.keyHoldMsMin, this.cfg.keyHoldMsMax));
      await this.rawKeyboard.up(held);
    }
  }

  async fill(
    selector: string,
    value: string,
    opts: { frame?: any; timeout?: number } = {},
  ): Promise<void> {
    const info = await this.waitAndScrollIntoView(selector, opts);
    if (!info.focused) {
      await this.click(selector, opts);
    }
    const selectAll = this.isMacos ? "Meta+a" : "Control+a";
    await this.rawKeyboard.press(selectAll);
    await sleepMs(randUniform(35.0, 85.0));
    await this.rawKeyboard.press("Backspace");
    await sleepMs(randUniform(45.0, 110.0));
    const allowTypos = !NO_TYPO_INPUT_TYPES.has(info.inputType ?? "");
    if (value) {
      await this.typeText(value, { allowTypos });
    }
  }

  async check(
    selector: string,
    desired: boolean,
    opts: { frame?: any; timeout?: number } = {},
  ): Promise<void> {
    const info = await this.waitAndScrollIntoView(selector, opts);
    if (Boolean(info.checked) !== desired) {
      await this.click(selector, opts);
    }
  }
}
