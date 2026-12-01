import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  HUMAN_PRESETS,
  HumanEngine,
  IsolatedWorld,
  buildLaunchOptions,
  getTabLifecycle,
  humanScroll,
  humanScrollPlan,
  humanTypePlan,
  launch,
  launchPersistentContext,
  resolveHumanConfig,
  setFreezingVote,
  setWindowState,
} from "../src/index.ts";

function createMockHarness(opts: { os?: string; initiallyInViewport?: boolean } = {}) {
  const events: Array<{ type: string; data: any }> = [];
  let inViewport = opts.initiallyInViewport ?? true;
  let checked = false;
  let focused = false;
  let ctxCounter = 100;
  const evalExprs: string[] = [];

  const mainFrame = {
    url: () => "https://example.test/",
    name: () => "",
    parentFrame: () => null,
  };
  const childFrame = {
    url: () => "https://example.test/inner.html",
    name: () => "inner_frame",
    parentFrame: () => mainFrame,
  };

  const cdpSession = {
    async send(method: string, params: Record<string, any> = {}) {
      events.push({ type: `cdp:${method}`, data: params });
      if (method === "Kuromium.getPersona") {
        return { os: opts.os ?? "Windows" };
      }
      if (method === "Kuromium.humanTrajectory") {
        return {
          points: [
            { x: (params.fromX + params.toX) * 0.5, y: (params.fromY + params.toY) * 0.5, dtMs: 2 },
            { x: params.toX, y: params.toY, dtMs: 2 },
          ],
        };
      }
      if (method === "Kuromium.humanScrollPlan") {
        return {
          steps: [
            { deltaY: params.deltaY * 0.5, dtMs: 2 },
            { deltaY: params.deltaY * 0.5, dtMs: 2 },
          ],
        };
      }
      if (method === "Kuromium.humanTypePlan") {
        return {
          steps: Array.from({ length: String(params.text ?? "").length }, () => ({ delayMs: 2, holdMs: 2 })),
        };
      }
      if (method === "Page.getFrameTree") {
        return {
          frameTree: {
            frame: { id: "F_MAIN", url: mainFrame.url(), name: "" },
            childFrames: [{ frame: { id: "F_CHILD", url: childFrame.url(), name: "inner_frame" }, childFrames: [] }],
          },
        };
      }
      if (method === "Page.createIsolatedWorld") {
        ctxCounter += 1;
        return { executionContextId: ctxCounter };
      }
      if (method === "Runtime.evaluate") {
        const expr = String(params.expression ?? "");
        evalExprs.push(expr);
        if (expr.includes("Boolean(globalThis.__kuromiumIso)")) return { result: { value: true } };
        if (expr.includes("frameOffset(")) {
          return { result: { value: { x: 100, y: 200, vw: 1280, vh: 720 } } };
        }
        if (expr.includes(".inspect(")) {
          if (expr.includes('"#missing"')) return { result: { value: { found: false } } };
          const inputType = expr.includes('"#pwd"') ? "password" : "text";
          return {
            result: {
              value: {
                found: true,
                visible: true,
                inViewport,
                hitOk: true,
                box: { x: 40, y: inViewport ? 60 : 1200, width: 120, height: 36 },
                viewport: { width: 1280, height: 720 },
                focused,
                checked,
                tag: inputType === "password" ? "INPUT" : "BUTTON",
                inputType,
                isEditable: inputType === "password",
              },
            },
          };
        }
        return { result: { value: true } };
      }
      return {};
    },
  };

  function makeLocator(selector: string, frame: any = mainFrame): any {
    const loc: any = {
      _selector: selector,
      _frame: frame,
      async click(callOpts: any = {}) {
        events.push({ type: "orig_loc_click", data: { selector, callOpts } });
      },
      async dblclick(callOpts: any = {}) {
        events.push({ type: "orig_loc_dblclick", data: { selector, callOpts } });
      },
      async hover(callOpts: any = {}) {
        events.push({ type: "orig_loc_hover", data: { selector, callOpts } });
      },
      async fill(v: string, callOpts: any = {}) {
        events.push({ type: "orig_loc_fill", data: { selector, v, callOpts } });
      },
      async type(t: string, callOpts: any = {}) {
        events.push({ type: "orig_loc_type", data: { selector, t, callOpts } });
      },
      async pressSequentially(t: string, callOpts: any = {}) {
        events.push({ type: "orig_loc_press_seq", data: { selector, t, callOpts } });
      },
      async check(callOpts: any = {}) {
        events.push({ type: "orig_loc_check", data: { selector, callOpts } });
      },
      async uncheck(callOpts: any = {}) {
        events.push({ type: "orig_loc_uncheck", data: { selector, callOpts } });
      },
      locator(sub: string) {
        return makeLocator(`${selector} >> ${sub}`, frame);
      },
    };
    return loc;
  }

  const page: any = {
    mainFrame: () => mainFrame,
    context: () => context,
    mouse: {
      async move(x: number, y: number) {
        events.push({ type: "mouse:move", data: { x, y } });
      },
      async down(opts?: any) {
        events.push({ type: "mouse:down", data: opts });
        focused = true;
        checked = !checked;
      },
      async up(opts?: any) {
        events.push({ type: "mouse:up", data: opts });
      },
      async wheel(dx: number, dy: number) {
        events.push({ type: "mouse:wheel", data: { dx, dy } });
        if (dy > 0) inViewport = true;
      },
    },
    keyboard: {
      async down(key: string) {
        events.push({ type: "key:down", data: key });
      },
      async up(key: string) {
        events.push({ type: "key:up", data: key });
      },
      async press(key: string) {
        events.push({ type: "key:press", data: key });
      },
    },
    async click(sel: string, callOpts: any = {}) {
      events.push({ type: "orig_page_click", data: { sel, callOpts } });
    },
    async dblclick(sel: string) {
      events.push({ type: "orig_page_dblclick", data: sel });
    },
    async hover(sel: string) {
      events.push({ type: "orig_page_hover", data: sel });
    },
    async fill(sel: string, val: string) {
      events.push({ type: "orig_page_fill", data: { sel, val } });
    },
    async type(sel: string, val: string) {
      events.push({ type: "orig_page_type", data: { sel, val } });
    },
    async check(sel: string) {
      events.push({ type: "orig_page_check", data: sel });
    },
    async uncheck(sel: string) {
      events.push({ type: "orig_page_uncheck", data: sel });
    },
    locator(sel: string) {
      return makeLocator(sel);
    },
  };

  const context: any = {
    pages: [page],
    async newCDPSession() {
      return cdpSession;
    },
    async newPage() {
      return page;
    },
    async close() {},
  };

  const browser: any = {
    async newContext() {
      return context;
    },
    async newPage() {
      return page;
    },
    async close() {},
  };

  return { events, page, context, browser, cdpSession, mainFrame, childFrame, evalExprs };
}

test("resolveHumanConfig merges presets cleanly", () => {
  const def = resolveHumanConfig();
  assert.equal(def.minMoveSteps, HUMAN_PRESETS.default.minMoveSteps);
  const fast = resolveHumanConfig("fast", { typoChance: 0.05 });
  assert.equal(fast.minMoveSteps, 8);
  assert.equal(fast.typoChance, 0.05);
});

test("launch & launchPersistentContext strip kuromium options and patch when humanize=true", async () => {
  const launchedCalls: Array<{ kind: string; opts: any; userDataDir?: string }> = [];
  const harness = createMockHarness();
  const mockChromium = {
    async launch(opts: any) {
      launchedCalls.push({ kind: "launch", opts });
      return harness.browser;
    },
    async launchPersistentContext(userDataDir: string, opts: any) {
      launchedCalls.push({ kind: "persistent", userDataDir, opts });
      return harness.context;
    },
  };

  const browser = await launch(mockChromium, {
    executablePath: "/bin/true",
    seed: 123,
    locale: "ja-JP",
    timezoneId: "Asia/Tokyo",
    humanize: true,
    humanPreset: "fast",
    slowMo: 25,
  });

  assert.equal(launchedCalls[0].opts.slowMo, 25);
  assert.equal(launchedCalls[0].opts.humanize, undefined);
  assert.ok(launchedCalls[0].opts.args.includes("--kuromium-languages=ja-JP,ja"));
  assert.ok(launchedCalls[0].opts.args.includes("--kuromium-timezone=Asia/Tokyo"));
  assert.equal(browser._kuromiumHumanized, true);

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "kuromium-js-test-"));
  try {
    const ctx = await launchPersistentContext(mockChromium, tmpDir, {
      executablePath: "/bin/true",
      humanize: true,
      humanPreset: "fast",
      viewport: { width: 1440, height: 900 },
    });
    assert.ok(fs.existsSync(path.join(tmpDir, ".kuromium-seed")));
    assert.deepEqual(launchedCalls[1].opts.viewport, { width: 1440, height: 900 });
    assert.equal(launchedCalls[1].opts.humanize, undefined);
    assert.equal(ctx._kuromiumHumanized, true);

    const p = await ctx.newPage();
    await p.click("#btn");
    assert.equal(
      harness.events.some((e) => e.type === "orig_page_click"),
      false,
    );
    assert.ok(harness.events.some((e) => e.type === "cdp:Kuromium.humanTrajectory"));
    assert.ok(harness.events.some((e) => e.type === "mouse:down"));

    // force: true falls back to native Playwright click
    await p.locator("#btn").click({ force: true });
    assert.ok(harness.events.some((e) => e.type === "orig_loc_click"));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("HumanEngine scrolls element into view, types with macOS select-all, and disables typos on password", async () => {
  const harness = createMockHarness({ os: "macOS", initiallyInViewport: false });
  const fast = resolveHumanConfig("fast", {
    keyDelayMsMin: 1,
    keyDelayMsMax: 2,
    keyHoldMsMin: 1,
    keyHoldMsMax: 2,
    scrollStepMsMin: 1,
    scrollStepMsMax: 2,
    dwellBeforeClickMsMin: 1,
    dwellBeforeClickMsMax: 2,
    clickHoldMsMin: 1,
    clickHoldMsMax: 2,
    typoChance: 1.0, // would always trigger typo if not suppressed on password input
  });
  const engine = new HumanEngine(harness.page, fast);

  await engine.fill("#pwd", "Ab1!");
  assert.ok(harness.events.some((e) => e.type === "mouse:wheel"));
  assert.ok(harness.events.some((e) => e.type === "key:press" && e.data === "Meta+a"));
  assert.equal(
    harness.events.some((e) => e.type === "key:press" && e.data === "Backspace" && false),
    false,
  );
  // Only the clear Backspace (1), no typo Backspace!
  const backspaces = harness.events.filter((e) => e.type === "key:press" && e.data === "Backspace");
  assert.equal(backspaces.length, 1);
  assert.ok(harness.events.some((e) => e.type === "key:down" && e.data === "Shift"));

  // Explicit scroll helper
  const before = harness.events.length;
  await humanScroll(harness.page, 240, { preset: "fast", config: { scrollStepMsMin: 1, scrollStepMsMax: 2 } });
  const wheels = harness.events.slice(before).filter((e) => e.type === "mouse:wheel");
  // 240 px rounds to two whole 100 px notches, one axis per step.
  assert.deepEqual(
    wheels.map((e) => [e.data.dx, e.data.dy]),
    [[0, 100], [0, 100]],
  );
  // Scroll-into-view wheels are whole notches too.
  assert.ok(
    harness.events
      .filter((e) => e.type === "mouse:wheel")
      .every((e) => Math.abs(e.data.dx) % 100 === 0 && Math.abs(e.data.dy) % 100 === 0),
  );
});

test("IsolatedWorld accumulates cross-iframe offsets and CDP plan wrappers forward params", async () => {
  const harness = createMockHarness();
  const world = new IsolatedWorld(harness.page, harness.cdpSession);
  const info = await world.inspectSelector("#inner_btn", harness.childFrame);
  assert.equal(info.found, true);
  // box.x = 40 + 100 iframe offset, box.y = 60 + 200 iframe offset
  assert.equal(info.box?.x, 140);
  assert.equal(info.box?.y, 260);
  assert.equal(info.inViewport, true);

  const scrollSteps = await humanScrollPlan(harness.cdpSession, 300, 99);
  assert.equal(scrollSteps.length, 2);
  const typeSteps = await humanTypePlan(harness.cdpSession, "abc", 99);
  assert.equal(typeSteps.length, 3);

  const opts = buildLaunchOptions({ executablePath: "/bin/true", proxy: "socks5://127.0.0.1:1080" });
  assert.ok(opts.args.some((a: string) => a.startsWith("--host-resolver-rules=")));
});

test("launch options reject undeliverable roots and silent font_dir", () => {
  if (os.arch() !== "arm64") {
    assert.throws(() => buildLaunchOptions({ os: "macos", executablePath: "/x/kuromium" }), /arm64 host/);
  }
  assert.throws(() => buildLaunchOptions({ fontDir: "/fonts", executablePath: "/x/chrome" }), /launcher wrapper/);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "kuro-wrap-"));
  fs.mkdirSync(path.join(dir, "fonts"));
  fs.writeFileSync(path.join(dir, "fonts", "fonts-real.conf.template"), "");
  fs.writeFileSync(path.join(dir, "kuromium"), "");
  const o = buildLaunchOptions({ fontDir: "/fonts", executablePath: path.join(dir, "kuromium") });
  assert.equal(o.env?.KUROMIUM_FONT_DIR, "/fonts");
  assert.ok(!buildLaunchOptions({ executablePath: "/x/kuromium" }).args.includes("--kuromium-strip-automation-lifecycle"));
  assert.ok(buildLaunchOptions({ executablePath: "/x/kuromium", stripAutomationLifecycle: true }).args
    .includes("--kuromium-strip-automation-lifecycle"));
});

test("tab lifecycle wrappers forward Kuromium.* commands", async () => {
  const sent: Array<[string, unknown]> = [];
  const cdp = { send: async (m: string, p: unknown) => (sent.push([m, p]), { visibility: "hidden", freezingVote: true }) };
  await setWindowState(cdp, "occluded");
  await setWindowState(cdp, "active", "T1");
  await setFreezingVote(cdp, true, "T2");
  await getTabLifecycle(cdp);
  await getTabLifecycle(cdp, "T3");
  assert.deepEqual(sent, [
    ["Kuromium.setWindowState", { state: "occluded" }],
    ["Kuromium.setWindowState", { state: "active", targetId: "T1" }],
    ["Kuromium.setFreezingVote", { vote: true, targetId: "T2" }],
    ["Kuromium.getTabLifecycle", {}],
    ["Kuromium.getTabLifecycle", { targetId: "T3" }],
  ]);
});
