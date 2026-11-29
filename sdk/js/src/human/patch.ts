/**
 * Transparent Playwright proxy patching for TypeScript/Node.js.
 * Parity port of Python `kuromium/human/patch.py`.
 */

import { resolveHumanConfig } from "./config.ts";
import type { HumanConfig, HumanPreset } from "./config.ts";
import { HumanEngine } from "./engine.ts";

export interface PatchOptions {
  preset?: HumanPreset;
  config?: Partial<HumanConfig>;
}

function selectorOfLocator(loc: any): string | undefined {
  if (typeof loc?._selector === "string") return loc._selector;
  if (typeof loc?._impl_obj?._selector === "string") return loc._impl_obj._selector;
  return undefined;
}

function frameOfLocator(loc: any): any {
  if (loc?._frame) return loc._frame;
  if (loc?._impl_obj?._frame?._object) return loc._impl_obj._frame._object;
  return undefined;
}

function patchLocator(loc: any, engine: HumanEngine): any {
  if (!loc || loc._kuromiumHumanized) return loc;
  const origClick = loc.click.bind(loc);
  const origDblclick = loc.dblclick.bind(loc);
  const origHover = loc.hover.bind(loc);
  const origFill = loc.fill.bind(loc);
  const origType = loc.type?.bind(loc);
  const origPressSeq = loc.pressSequentially?.bind(loc);
  const origCheck = loc.check.bind(loc);
  const origUncheck = loc.uncheck.bind(loc);
  const origLocator = loc.locator.bind(loc);

  loc.click = async (opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force && !opts.trial) {
      return engine.click(sel, {
        frame,
        button: opts.button ?? "left",
        clickCount: opts.clickCount ?? 1,
        timeout: Number(opts.timeout ?? 30000),
      });
    }
    return origClick(opts);
  };

  loc.dblclick = async (opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force) {
      return engine.click(sel, {
        frame,
        button: opts.button ?? "left",
        clickCount: 2,
        timeout: Number(opts.timeout ?? 30000),
      });
    }
    return origDblclick(opts);
  };

  loc.hover = async (opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force) {
      return engine.hover(sel, { frame, timeout: Number(opts.timeout ?? 30000) });
    }
    return origHover(opts);
  };

  loc.fill = async (value: string, opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force) {
      return engine.fill(sel, value, { frame, timeout: Number(opts.timeout ?? 30000) });
    }
    return origFill(value, opts);
  };

  if (origType) {
    loc.type = async (text: string, opts: Record<string, any> = {}) => {
      const sel = selectorOfLocator(loc);
      const frame = frameOfLocator(loc);
      if (sel) {
        await engine.click(sel, { frame, timeout: Number(opts.timeout ?? 30000) });
        return engine.typeText(text);
      }
      return origType(text, opts);
    };
  }

  if (origPressSeq) {
    loc.pressSequentially = async (text: string, opts: Record<string, any> = {}) => {
      const sel = selectorOfLocator(loc);
      const frame = frameOfLocator(loc);
      if (sel) {
        await engine.click(sel, { frame, timeout: Number(opts.timeout ?? 30000) });
        return engine.typeText(text);
      }
      return origPressSeq(text, opts);
    };
  }

  loc.check = async (opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force) {
      return engine.check(sel, true, { frame, timeout: Number(opts.timeout ?? 30000) });
    }
    return origCheck(opts);
  };

  loc.uncheck = async (opts: Record<string, any> = {}) => {
    const sel = selectorOfLocator(loc);
    const frame = frameOfLocator(loc);
    if (sel && !opts.force) {
      return engine.check(sel, false, { frame, timeout: Number(opts.timeout ?? 30000) });
    }
    return origUncheck(opts);
  };

  loc.locator = (...args: any[]) => patchLocator(origLocator(...args), engine);
  loc._kuromiumHumanized = true;
  return loc;
}

export function patchPage(page: any, opts: PatchOptions = {}): HumanEngine {
  if (page?._kuromiumHumanEngine) return page._kuromiumHumanEngine;
  const cfg = resolveHumanConfig(opts.preset, opts.config);
  const engine = new HumanEngine(page, cfg, page.mouse, page.keyboard);

  const origClick = page.click.bind(page);
  const origDblclick = page.dblclick.bind(page);
  const origHover = page.hover.bind(page);
  const origFill = page.fill.bind(page);
  const origType = page.type?.bind(page);
  const origCheck = page.check.bind(page);
  const origUncheck = page.uncheck.bind(page);
  const origLocator = page.locator.bind(page);

  page.click = async (selector: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force && !callOpts.trial) {
      return engine.click(selector, {
        button: callOpts.button ?? "left",
        clickCount: callOpts.clickCount ?? 1,
        timeout: Number(callOpts.timeout ?? 30000),
      });
    }
    return origClick(selector, callOpts);
  };

  page.dblclick = async (selector: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force) {
      return engine.click(selector, {
        button: callOpts.button ?? "left",
        clickCount: 2,
        timeout: Number(callOpts.timeout ?? 30000),
      });
    }
    return origDblclick(selector, callOpts);
  };

  page.hover = async (selector: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force) {
      return engine.hover(selector, { timeout: Number(callOpts.timeout ?? 30000) });
    }
    return origHover(selector, callOpts);
  };

  page.fill = async (selector: string, value: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force) {
      return engine.fill(selector, value, { timeout: Number(callOpts.timeout ?? 30000) });
    }
    return origFill(selector, value, callOpts);
  };

  if (origType) {
    page.type = async (selector: string, text: string, callOpts: Record<string, any> = {}) => {
      await engine.click(selector, { timeout: Number(callOpts.timeout ?? 30000) });
      return engine.typeText(text);
    };
  }

  page.check = async (selector: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force) {
      return engine.check(selector, true, { timeout: Number(callOpts.timeout ?? 30000) });
    }
    return origCheck(selector, callOpts);
  };

  page.uncheck = async (selector: string, callOpts: Record<string, any> = {}) => {
    if (!callOpts.force) {
      return engine.check(selector, false, { timeout: Number(callOpts.timeout ?? 30000) });
    }
    return origUncheck(selector, callOpts);
  };

  page.locator = (...args: any[]) => patchLocator(origLocator(...args), engine);
  page._kuromiumHumanEngine = engine;
  return engine;
}

export function patchContext(context: any, opts: PatchOptions = {}): any {
  if (!context || context._kuromiumHumanized) return context;
  const cfg = resolveHumanConfig(opts.preset, opts.config);
  const origNewPage = context.newPage.bind(context);

  context.newPage = async (...args: any[]) => {
    const p = await origNewPage(...args);
    patchPage(p, { config: cfg });
    return p;
  };

  const pages = typeof context.pages === "function" ? context.pages() : context.pages;
  for (const existing of pages ?? []) {
    patchPage(existing, { config: cfg });
  }
  context._kuromiumHumanized = true;
  return context;
}

export function patchBrowser(browser: any, opts: PatchOptions = {}): any {
  if (!browser || browser._kuromiumHumanized) return browser;
  const cfg = resolveHumanConfig(opts.preset, opts.config);
  const origNewContext = browser.newContext.bind(browser);
  const origNewPage = browser.newPage.bind(browser);

  browser.newContext = async (...args: any[]) => {
    const ctx = await origNewContext(...args);
    return patchContext(ctx, { config: cfg });
  };

  browser.newPage = async (...args: any[]) => {
    const p = await origNewPage(...args);
    patchPage(p, { config: cfg });
    return p;
  };

  browser._kuromiumHumanized = true;
  return browser;
}
