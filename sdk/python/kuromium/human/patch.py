"""Transparent Sync & Async Playwright proxy patching (CloakBrowser MIT pattern).

When `humanize=True` is passed to `kuromium.launch(...)` / `launch_async(...)` /
`launch_persistent_context(...)`, standard Playwright calls (`page.click`,
`page.fill`, `page.hover`, `locator.click`, `locator.fill`, `frame.click`, etc.)
automatically route through the Isolated-World humanization engine with zero
changes to user code.
"""

from __future__ import annotations

from typing import Any

from .config import HumanConfig, HumanPreset, resolve_config
from .engine import AsyncHumanEngine, SyncHumanEngine


def _selector_of_locator(loc: Any) -> str | None:
    impl = getattr(loc, "_impl_obj", None)
    return getattr(impl, "_selector", None) if impl is not None else None


def _frame_of_locator(loc: Any) -> Any | None:
    impl = getattr(loc, "_impl_obj", None)
    if impl is None:
        return None
    f_impl = getattr(impl, "_frame", None)
    return getattr(f_impl, "_object", None) if f_impl is not None else None


def _patch_locator_sync(loc: Any, engine: SyncHumanEngine) -> Any:
    if getattr(loc, "_kuromium_humanized", False):
        return loc
    orig_click = loc.click
    orig_dblclick = loc.dblclick
    orig_hover = loc.hover
    orig_fill = loc.fill
    orig_type = loc.type
    orig_press_seq = loc.press_sequentially
    orig_check = loc.check
    orig_uncheck = loc.uncheck
    orig_locator = loc.locator

    def _sel_frame() -> tuple[str | None, Any | None]:
        return _selector_of_locator(loc), _frame_of_locator(loc)

    def click(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force") and not kwargs.get("trial"):
            return engine.click(
                sel,
                frame=fr,
                button=kwargs.get("button", "left"),
                click_count=kwargs.get("click_count", 1),
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return orig_click(**kwargs)

    def dblclick(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return engine.click(
                sel,
                frame=fr,
                button=kwargs.get("button", "left"),
                click_count=2,
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return orig_dblclick(**kwargs)

    def hover(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return engine.hover(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_hover(**kwargs)

    def fill(value: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return engine.fill(sel, value, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_fill(value, **kwargs)

    def type_fn(text: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel:
            engine.click(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
            return engine.type_text(text)
        return orig_type(text, **kwargs)

    def press_seq(text: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel:
            engine.click(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
            return engine.type_text(text)
        return orig_press_seq(text, **kwargs)

    def check(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return engine.check(sel, True, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_check(**kwargs)

    def uncheck(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return engine.check(sel, False, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_uncheck(**kwargs)

    def sub_locator(*args: Any, **kwargs: Any) -> Any:
        return _patch_locator_sync(orig_locator(*args, **kwargs), engine)

    loc.click = click
    loc.dblclick = dblclick
    loc.hover = hover
    loc.fill = fill
    loc.type = type_fn
    loc.press_sequentially = press_seq
    loc.check = check
    loc.uncheck = uncheck
    loc.locator = sub_locator
    loc._kuromium_humanized = True
    return loc


def patch_page(
    page: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> SyncHumanEngine:
    if getattr(page, "_kuromium_human_engine", None) is not None:
        return page._kuromium_human_engine
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    engine = SyncHumanEngine(page, cfg, page.mouse, page.keyboard)
    orig_click = page.click
    orig_dblclick = page.dblclick
    orig_hover = page.hover
    orig_fill = page.fill
    orig_type = page.type
    orig_check = page.check
    orig_uncheck = page.uncheck
    orig_locator = page.locator

    def click(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force") and not kwargs.get("trial"):
            return engine.click(
                selector,
                button=kwargs.get("button", "left"),
                click_count=kwargs.get("click_count", 1),
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return orig_click(selector, **kwargs)

    def dblclick(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return engine.click(
                selector,
                button=kwargs.get("button", "left"),
                click_count=2,
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return orig_dblclick(selector, **kwargs)

    def hover(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return engine.hover(selector, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_hover(selector, **kwargs)

    def fill(selector: str, value: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return engine.fill(selector, value, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_fill(selector, value, **kwargs)

    def type_fn(selector: str, text: str, **kwargs: Any) -> Any:
        engine.click(selector, timeout=float(kwargs.get("timeout", 30000.0)))
        return engine.type_text(text)

    def check(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return engine.check(selector, True, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_check(selector, **kwargs)

    def uncheck(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return engine.check(selector, False, timeout=float(kwargs.get("timeout", 30000.0)))
        return orig_uncheck(selector, **kwargs)

    def locator(*args: Any, **kwargs: Any) -> Any:
        return _patch_locator_sync(orig_locator(*args, **kwargs), engine)

    page.click = click
    page.dblclick = dblclick
    page.hover = hover
    page.fill = fill
    page.type = type_fn
    page.check = check
    page.uncheck = uncheck
    page.locator = locator
    page._kuromium_human_engine = engine
    return engine


def patch_context(
    context: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> Any:
    if getattr(context, "_kuromium_humanized", False):
        return context
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    orig_new_page = context.new_page

    def new_page(*args: Any, **kwargs: Any) -> Any:
        p = orig_new_page(*args, **kwargs)
        patch_page(p, config=cfg)
        return p

    context.new_page = new_page
    for existing in getattr(context, "pages", []):
        patch_page(existing, config=cfg)
    context._kuromium_humanized = True
    return context


def patch_browser(
    browser: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> Any:
    if getattr(browser, "_kuromium_humanized", False):
        return browser
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    orig_new_context = browser.new_context
    orig_new_page = browser.new_page

    def new_context(*args: Any, **kwargs: Any) -> Any:
        ctx = orig_new_context(*args, **kwargs)
        return patch_context(ctx, config=cfg)

    def new_page(*args: Any, **kwargs: Any) -> Any:
        p = orig_new_page(*args, **kwargs)
        patch_page(p, config=cfg)
        return p

    browser.new_context = new_context
    browser.new_page = new_page
    browser._kuromium_humanized = True
    return browser


# ---------------- Async counterparts ----------------


def _patch_locator_async(loc: Any, engine: AsyncHumanEngine) -> Any:
    if getattr(loc, "_kuromium_humanized", False):
        return loc
    orig_click = loc.click
    orig_dblclick = loc.dblclick
    orig_hover = loc.hover
    orig_fill = loc.fill
    orig_type = loc.type
    orig_press_seq = loc.press_sequentially
    orig_check = loc.check
    orig_uncheck = loc.uncheck
    orig_locator = loc.locator

    def _sel_frame() -> tuple[str | None, Any | None]:
        return _selector_of_locator(loc), _frame_of_locator(loc)

    async def click(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force") and not kwargs.get("trial"):
            return await engine.click(
                sel,
                frame=fr,
                button=kwargs.get("button", "left"),
                click_count=kwargs.get("click_count", 1),
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return await orig_click(**kwargs)

    async def dblclick(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return await engine.click(
                sel,
                frame=fr,
                button=kwargs.get("button", "left"),
                click_count=2,
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return await orig_dblclick(**kwargs)

    async def hover(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return await engine.hover(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_hover(**kwargs)

    async def fill(value: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return await engine.fill(sel, value, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_fill(value, **kwargs)

    async def type_fn(text: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel:
            await engine.click(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
            return await engine.type_text(text)
        return await orig_type(text, **kwargs)

    async def press_seq(text: str, **kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel:
            await engine.click(sel, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
            return await engine.type_text(text)
        return await orig_press_seq(text, **kwargs)

    async def check(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return await engine.check(sel, True, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_check(**kwargs)

    async def uncheck(**kwargs: Any) -> Any:
        sel, fr = _sel_frame()
        if sel and not kwargs.get("force"):
            return await engine.check(sel, False, frame=fr, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_uncheck(**kwargs)

    def sub_locator(*args: Any, **kwargs: Any) -> Any:
        return _patch_locator_async(orig_locator(*args, **kwargs), engine)

    loc.click = click
    loc.dblclick = dblclick
    loc.hover = hover
    loc.fill = fill
    loc.type = type_fn
    loc.press_sequentially = press_seq
    loc.check = check
    loc.uncheck = uncheck
    loc.locator = sub_locator
    loc._kuromium_humanized = True
    return loc


def patch_page_async(
    page: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> AsyncHumanEngine:
    if getattr(page, "_kuromium_human_engine", None) is not None:
        return page._kuromium_human_engine
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    engine = AsyncHumanEngine(page, cfg, page.mouse, page.keyboard)
    orig_click = page.click
    orig_dblclick = page.dblclick
    orig_hover = page.hover
    orig_fill = page.fill
    orig_type = page.type
    orig_check = page.check
    orig_uncheck = page.uncheck
    orig_locator = page.locator

    async def click(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force") and not kwargs.get("trial"):
            return await engine.click(
                selector,
                button=kwargs.get("button", "left"),
                click_count=kwargs.get("click_count", 1),
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return await orig_click(selector, **kwargs)

    async def dblclick(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return await engine.click(
                selector,
                button=kwargs.get("button", "left"),
                click_count=2,
                timeout=float(kwargs.get("timeout", 30000.0)),
            )
        return await orig_dblclick(selector, **kwargs)

    async def hover(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return await engine.hover(selector, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_hover(selector, **kwargs)

    async def fill(selector: str, value: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return await engine.fill(selector, value, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_fill(selector, value, **kwargs)

    async def type_fn(selector: str, text: str, **kwargs: Any) -> Any:
        await engine.click(selector, timeout=float(kwargs.get("timeout", 30000.0)))
        return await engine.type_text(text)

    async def check(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return await engine.check(selector, True, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_check(selector, **kwargs)

    async def uncheck(selector: str, **kwargs: Any) -> Any:
        if not kwargs.get("force"):
            return await engine.check(selector, False, timeout=float(kwargs.get("timeout", 30000.0)))
        return await orig_uncheck(selector, **kwargs)

    def locator(*args: Any, **kwargs: Any) -> Any:
        return _patch_locator_async(orig_locator(*args, **kwargs), engine)

    page.click = click
    page.dblclick = dblclick
    page.hover = hover
    page.fill = fill
    page.type = type_fn
    page.check = check
    page.uncheck = uncheck
    page.locator = locator
    page._kuromium_human_engine = engine
    return engine


def patch_context_async(
    context: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> Any:
    if getattr(context, "_kuromium_humanized", False):
        return context
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    orig_new_page = context.new_page

    async def new_page(*args: Any, **kwargs: Any) -> Any:
        p = await orig_new_page(*args, **kwargs)
        patch_page_async(p, config=cfg)
        return p

    context.new_page = new_page
    for existing in getattr(context, "pages", []):
        patch_page_async(existing, config=cfg)
    context._kuromium_humanized = True
    return context


def patch_browser_async(
    browser: Any,
    *,
    preset: HumanPreset = "default",
    config: dict[str, Any] | HumanConfig | None = None,
) -> Any:
    if getattr(browser, "_kuromium_humanized", False):
        return browser
    cfg = config if isinstance(config, HumanConfig) else resolve_config(preset, config)
    orig_new_context = browser.new_context
    orig_new_page = browser.new_page

    async def new_context(*args: Any, **kwargs: Any) -> Any:
        ctx = await orig_new_context(*args, **kwargs)
        return patch_context_async(ctx, config=cfg)

    async def new_page(*args: Any, **kwargs: Any) -> Any:
        p = await orig_new_page(*args, **kwargs)
        patch_page_async(p, config=cfg)
        return p

    browser.new_context = new_context
    browser.new_page = new_page
    browser._kuromium_humanized = True
    return browser
