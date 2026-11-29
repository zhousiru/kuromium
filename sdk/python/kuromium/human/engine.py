"""Sync & Async humanized input engines backed by Isolated World + C++ kinematics."""

from __future__ import annotations

import asyncio
import math
import random
import time
from typing import Any

from .config import HumanConfig
from .world import AsyncIsolatedWorld, SyncIsolatedWorld

_NO_TYPO_INPUT_TYPES = frozenset({"number", "email", "password", "tel", "url", "date", "time"})
_ADJACENT_KEYS: dict[str, str] = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "erfcxs", "e": "wsdr",
    "f": "rtgvcd", "g": "tyhbvf", "h": "yujnbg", "i": "ujko", "j": "uikmnh",
    "k": "iolmj", "l": "opk", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu", "z": "asx",
}


def _bezier_points(
    x0: float, y0: float, x1: float, y1: float, cfg: HumanConfig, rng: random.Random
) -> list[dict[str, float]]:
    dist = math.hypot(x1 - x0, y1 - y0)
    steps = max(cfg.min_move_steps, min(cfg.max_move_steps, int(dist / 22.0) + cfg.min_move_steps))
    spread = max(18.0, dist * 0.22)
    c1x = x0 + (x1 - x0) * rng.uniform(0.22, 0.38) + rng.uniform(-spread, spread)
    c1y = y0 + (y1 - y0) * rng.uniform(0.22, 0.38) + rng.uniform(-spread, spread)
    c2x = x0 + (x1 - x0) * rng.uniform(0.62, 0.80) + rng.uniform(-spread * 0.6, spread * 0.6)
    c2y = y0 + (y1 - y0) * rng.uniform(0.62, 0.80) + rng.uniform(-spread * 0.6, spread * 0.6)

    pts: list[dict[str, float]] = []
    for i in range(1, steps + 1):
        u = i / steps
        # Minimum-jerk / Fitts ease-in-out
        t = u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        mt = 1.0 - t
        px = mt**3 * x0 + 3 * mt**2 * t * c1x + 3 * mt * t**2 * c2x + t**3 * x1
        py = mt**3 * y0 + 3 * mt**2 * t * c1y + 3 * mt * t**2 * c2y + t**3 * y1
        speed_factor = 1.0 - 0.45 * math.sin(math.pi * u)
        dt = max(4.0, (14.0 * speed_factor) + rng.uniform(-2.0, 4.0))
        pts.append({"x": px, "y": py, "dtMs": dt})

    if dist > 80.0 and rng.random() < cfg.overshoot_chance:
        ang = math.atan2(y1 - y0, x1 - x0) + rng.uniform(-0.35, 0.35)
        over = rng.uniform(cfg.overshoot_px_min, cfg.overshoot_px_max)
        ox = x1 + math.cos(ang) * over
        oy = y1 + math.sin(ang) * over
        pts.append({"x": ox, "y": oy, "dtMs": rng.uniform(10.0, 22.0)})
        pts.append({"x": (ox + x1) * 0.5, "y": (oy + y1) * 0.5, "dtMs": rng.uniform(14.0, 26.0)})
        pts.append({"x": x1, "y": y1, "dtMs": rng.uniform(14.0, 28.0)})
    return pts


def _pick_target_point(box: dict[str, float], rng: random.Random) -> tuple[float, float]:
    # Gaussian-like concentration near center (never dead-center 0.5000 every time)
    rx = min(0.82, max(0.18, rng.gauss(0.5, 0.12)))
    ry = min(0.82, max(0.18, rng.gauss(0.5, 0.12)))
    return float(box["x"]) + float(box["width"]) * rx, float(box["y"]) + float(box["height"]) * ry


class SyncHumanEngine:
    """Synchronous Isolated-World humanization engine for one Playwright Page."""

    def __init__(self, page: Any, cfg: HumanConfig, raw_mouse: Any, raw_keyboard: Any) -> None:
        self.page = page
        self.cfg = cfg
        self.raw_mouse = raw_mouse
        self.raw_keyboard = raw_keyboard
        self.cdp = page.context.new_cdp_session(page)
        self.world = SyncIsolatedWorld(page, self.cdp)
        self.rng = random.Random()
        self.x = self.rng.uniform(45.0, 210.0)
        self.y = self.rng.uniform(45.0, 160.0)
        try:
            persona = self.cdp.send("Kuromium.getPersona", {})
            self.is_macos = persona.get("os") == "macOS"
        except Exception:
            self.is_macos = False

    def _sleep_ms(self, ms: float) -> None:
        if ms > 0:
            time.sleep(ms / 1000.0)

    def move_to(self, x: float, y: float) -> None:
        try:
            res = self.cdp.send(
                "Kuromium.humanTrajectory",
                {
                    "fromX": self.x,
                    "fromY": self.y,
                    "toX": float(x),
                    "toY": float(y),
                    "seed": self.rng.randint(1, 2**31 - 1),
                },
            )
            pts = res.get("points") or _bezier_points(self.x, self.y, x, y, self.cfg, self.rng)
        except Exception:
            pts = _bezier_points(self.x, self.y, x, y, self.cfg, self.rng)
        for pt in pts:
            self.raw_mouse.move(float(pt["x"]), float(pt["y"]))
            self._sleep_ms(max(2.0, float(pt.get("dtMs", 12.0))))
        self.x = float(x)
        self.y = float(y)

    def scroll_by(self, dx: float, dy: float) -> None:
        rem_x, rem_y = float(dx), float(dy)
        while abs(rem_x) > 1.0 or abs(rem_y) > 1.0:
            step_y = 0.0
            if abs(rem_y) > 1.0:
                mag = min(abs(rem_y), self.cfg.scroll_notch_px * self.rng.uniform(0.8, 1.4))
                step_y = math.copysign(mag, rem_y)
                rem_y -= step_y
            step_x = 0.0
            if abs(rem_x) > 1.0:
                mag = min(abs(rem_x), self.cfg.scroll_notch_px * self.rng.uniform(0.8, 1.3))
                step_x = math.copysign(mag, rem_x)
                rem_x -= step_x
            self.raw_mouse.wheel(step_x, step_y)
            self._sleep_ms(self.rng.uniform(self.cfg.scroll_step_ms_min, self.cfg.scroll_step_ms_max))

    def _wait_and_scroll_into_view(
        self, selector: str, *, frame: Any | None = None, timeout_ms: float = 30000.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        last: dict[str, Any] = {"found": False}
        while time.monotonic() < deadline:
            info = self.world.inspect_selector(selector, frame=frame)
            last = info
            if info.get("found") and info.get("visible"):
                box = info["box"]
                vp = info["viewport"]
                cx = float(box["x"]) + float(box["width"]) * 0.5
                cy = float(box["y"]) + float(box["height"]) * 0.5
                vw, vh = float(vp["width"]), float(vp["height"])
                if not info.get("inViewport"):
                    dy = 0.0
                    dx = 0.0
                    if cy < 40.0 or cy > vh - 40.0:
                        dy = cy - vh * self.rng.uniform(0.35, 0.58)
                    if cx < 20.0 or cx > vw - 20.0:
                        dx = cx - vw * 0.5
                    # Position cursor inside viewport before wheel scroll
                    if self.x <= 0 or self.x >= vw or self.y <= 0 or self.y >= vh:
                        self.move_to(vw * 0.5, vh * 0.5)
                    self.scroll_by(dx, dy)
                    self._sleep_ms(self.rng.uniform(40.0, 90.0))
                    continue
                return info
            self._sleep_ms(40.0)
        raise TimeoutError(f"Kuromium humanize: selector {selector!r} not actionable (last={last})")

    def click(
        self,
        selector: str,
        *,
        frame: Any | None = None,
        button: str = "left",
        click_count: int = 1,
        timeout: float = 30000.0,
    ) -> None:
        info = self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        tx, ty = _pick_target_point(info["box"], self.rng)
        self.move_to(tx, ty)
        self._sleep_ms(self.rng.uniform(self.cfg.dwell_before_click_ms_min, self.cfg.dwell_before_click_ms_max))
        for i in range(max(1, int(click_count))):
            self.raw_mouse.down(button=button, click_count=i + 1)
            self._sleep_ms(self.rng.uniform(self.cfg.click_hold_ms_min, self.cfg.click_hold_ms_max))
            self.raw_mouse.up(button=button, click_count=i + 1)
            if i + 1 < click_count:
                self._sleep_ms(self.rng.uniform(self.cfg.dblclick_gap_ms_min, self.cfg.dblclick_gap_ms_max))

    def hover(self, selector: str, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        tx, ty = _pick_target_point(info["box"], self.rng)
        self.move_to(tx, ty)

    def type_text(self, text: str, *, allow_typos: bool = True) -> None:
        # Rollover-capable keystroke dispatch
        held: str | None = None
        for ch in text:
            if (
                allow_typos
                and self.cfg.typo_chance > 0
                and ch.lower() in _ADJACENT_KEYS
                and self.rng.random() < self.cfg.typo_chance
            ):
                wrong = self.rng.choice(_ADJACENT_KEYS[ch.lower()])
                if ch.isupper():
                    wrong = wrong.upper()
                if held:
                    self.raw_keyboard.up(held)
                    held = None
                self.raw_keyboard.down(wrong)
                self._sleep_ms(self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max))
                self.raw_keyboard.up(wrong)
                self._sleep_ms(self.rng.uniform(self.cfg.typo_pause_ms_min, self.cfg.typo_pause_ms_max))
                self.raw_keyboard.press("Backspace")
                self._sleep_ms(self.rng.uniform(self.cfg.key_delay_ms_min, self.cfg.key_delay_ms_max))

            delay = self.rng.uniform(self.cfg.key_delay_ms_min, self.cfg.key_delay_ms_max)
            hold = self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max)
            use_shift = ch.isalpha() and ch.isupper()
            if held and self.rng.random() < self.cfg.rollover_chance:
                # Overlap: press next key slightly before releasing previous key
                self._sleep_ms(delay * 0.55)
                if use_shift:
                    self.raw_keyboard.down("Shift")
                self.raw_keyboard.down(ch)
                self._sleep_ms(self.rng.uniform(12.0, 32.0))
                self.raw_keyboard.up(held)
                held = ch
                if use_shift:
                    self._sleep_ms(hold * 0.5)
                    self.raw_keyboard.up(ch)
                    self.raw_keyboard.up("Shift")
                    held = None
            else:
                if held:
                    self.raw_keyboard.up(held)
                    held = None
                self._sleep_ms(delay)
                if use_shift:
                    self.raw_keyboard.down("Shift")
                self.raw_keyboard.down(ch)
                self._sleep_ms(hold)
                self.raw_keyboard.up(ch)
                if use_shift:
                    self.raw_keyboard.up("Shift")
        if held:
            self._sleep_ms(self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max))
            self.raw_keyboard.up(held)

    def fill(self, selector: str, value: str, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        if not info.get("focused"):
            self.click(selector, frame=frame, timeout=timeout)
        select_all = "Meta+a" if self.is_macos else "Control+a"
        self.raw_keyboard.press(select_all)
        self._sleep_ms(self.rng.uniform(35.0, 85.0))
        self.raw_keyboard.press("Backspace")
        self._sleep_ms(self.rng.uniform(45.0, 110.0))
        allow_typos = info.get("inputType", "") not in _NO_TYPO_INPUT_TYPES
        if value:
            self.type_text(value, allow_typos=allow_typos)

    def check(self, selector: str, desired: bool, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        if bool(info.get("checked")) != desired:
            self.click(selector, frame=frame, timeout=timeout)


class AsyncHumanEngine:
    """Async Isolated-World humanization engine for one `async_playwright` Page."""

    def __init__(self, page: Any, cfg: HumanConfig, raw_mouse: Any, raw_keyboard: Any) -> None:
        self.page = page
        self.cfg = cfg
        self.raw_mouse = raw_mouse
        self.raw_keyboard = raw_keyboard
        self.cdp: Any = None
        self.world: AsyncIsolatedWorld | None = None
        self.rng = random.Random()
        self.x = self.rng.uniform(45.0, 210.0)
        self.y = self.rng.uniform(45.0, 160.0)
        self.is_macos = False

    async def _ensure_cdp(self) -> None:
        if self.cdp is None:
            self.cdp = await self.page.context.new_cdp_session(self.page)
            self.world = AsyncIsolatedWorld(self.page, self.cdp)
            try:
                persona = await self.cdp.send("Kuromium.getPersona", {})
                self.is_macos = persona.get("os") == "macOS"
            except Exception:
                self.is_macos = False

    async def _sleep_ms(self, ms: float) -> None:
        if ms > 0:
            await asyncio.sleep(ms / 1000.0)

    async def move_to(self, x: float, y: float) -> None:
        await self._ensure_cdp()
        try:
            res = await self.cdp.send(
                "Kuromium.humanTrajectory",
                {
                    "fromX": self.x,
                    "fromY": self.y,
                    "toX": float(x),
                    "toY": float(y),
                    "seed": self.rng.randint(1, 2**31 - 1),
                },
            )
            pts = res.get("points") or _bezier_points(self.x, self.y, x, y, self.cfg, self.rng)
        except Exception:
            pts = _bezier_points(self.x, self.y, x, y, self.cfg, self.rng)
        for pt in pts:
            await self.raw_mouse.move(float(pt["x"]), float(pt["y"]))
            await self._sleep_ms(max(2.0, float(pt.get("dtMs", 12.0))))
        self.x = float(x)
        self.y = float(y)

    async def scroll_by(self, dx: float, dy: float) -> None:
        rem_x, rem_y = float(dx), float(dy)
        while abs(rem_x) > 1.0 or abs(rem_y) > 1.0:
            step_y = 0.0
            if abs(rem_y) > 1.0:
                mag = min(abs(rem_y), self.cfg.scroll_notch_px * self.rng.uniform(0.8, 1.4))
                step_y = math.copysign(mag, rem_y)
                rem_y -= step_y
            step_x = 0.0
            if abs(rem_x) > 1.0:
                mag = min(abs(rem_x), self.cfg.scroll_notch_px * self.rng.uniform(0.8, 1.3))
                step_x = math.copysign(mag, rem_x)
                rem_x -= step_x
            await self.raw_mouse.wheel(step_x, step_y)
            await self._sleep_ms(self.rng.uniform(self.cfg.scroll_step_ms_min, self.cfg.scroll_step_ms_max))

    async def _wait_and_scroll_into_view(
        self, selector: str, *, frame: Any | None = None, timeout_ms: float = 30000.0
    ) -> dict[str, Any]:
        await self._ensure_cdp()
        assert self.world is not None
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        last: dict[str, Any] = {"found": False}
        while time.monotonic() < deadline:
            info = await self.world.inspect_selector(selector, frame=frame)
            last = info
            if info.get("found") and info.get("visible"):
                box = info["box"]
                vp = info["viewport"]
                cx = float(box["x"]) + float(box["width"]) * 0.5
                cy = float(box["y"]) + float(box["height"]) * 0.5
                vw, vh = float(vp["width"]), float(vp["height"])
                if not info.get("inViewport"):
                    dy = (cy - vh * self.rng.uniform(0.35, 0.58)) if (cy < 40.0 or cy > vh - 40.0) else 0.0
                    dx = (cx - vw * 0.5) if (cx < 20.0 or cx > vw - 20.0) else 0.0
                    if self.x <= 0 or self.x >= vw or self.y <= 0 or self.y >= vh:
                        await self.move_to(vw * 0.5, vh * 0.5)
                    await self.scroll_by(dx, dy)
                    await self._sleep_ms(self.rng.uniform(40.0, 90.0))
                    continue
                return info
            await self._sleep_ms(40.0)
        raise TimeoutError(f"Kuromium humanize: selector {selector!r} not actionable (last={last})")

    async def click(
        self,
        selector: str,
        *,
        frame: Any | None = None,
        button: str = "left",
        click_count: int = 1,
        timeout: float = 30000.0,
    ) -> None:
        info = await self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        tx, ty = _pick_target_point(info["box"], self.rng)
        await self.move_to(tx, ty)
        await self._sleep_ms(self.rng.uniform(self.cfg.dwell_before_click_ms_min, self.cfg.dwell_before_click_ms_max))
        for i in range(max(1, int(click_count))):
            await self.raw_mouse.down(button=button, click_count=i + 1)
            await self._sleep_ms(self.rng.uniform(self.cfg.click_hold_ms_min, self.cfg.click_hold_ms_max))
            await self.raw_mouse.up(button=button, click_count=i + 1)
            if i + 1 < click_count:
                await self._sleep_ms(self.rng.uniform(self.cfg.dblclick_gap_ms_min, self.cfg.dblclick_gap_ms_max))

    async def hover(self, selector: str, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = await self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        tx, ty = _pick_target_point(info["box"], self.rng)
        await self.move_to(tx, ty)

    async def type_text(self, text: str, *, allow_typos: bool = True) -> None:
        held: str | None = None
        for ch in text:
            if (
                allow_typos
                and self.cfg.typo_chance > 0
                and ch.lower() in _ADJACENT_KEYS
                and self.rng.random() < self.cfg.typo_chance
            ):
                wrong = self.rng.choice(_ADJACENT_KEYS[ch.lower()])
                if ch.isupper():
                    wrong = wrong.upper()
                if held:
                    await self.raw_keyboard.up(held)
                    held = None
                await self.raw_keyboard.down(wrong)
                await self._sleep_ms(self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max))
                await self.raw_keyboard.up(wrong)
                await self._sleep_ms(self.rng.uniform(self.cfg.typo_pause_ms_min, self.cfg.typo_pause_ms_max))
                await self.raw_keyboard.press("Backspace")
                await self._sleep_ms(self.rng.uniform(self.cfg.key_delay_ms_min, self.cfg.key_delay_ms_max))

            delay = self.rng.uniform(self.cfg.key_delay_ms_min, self.cfg.key_delay_ms_max)
            hold = self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max)
            use_shift = ch.isalpha() and ch.isupper()
            if held and self.rng.random() < self.cfg.rollover_chance:
                await self._sleep_ms(delay * 0.55)
                if use_shift:
                    await self.raw_keyboard.down("Shift")
                await self.raw_keyboard.down(ch)
                await self._sleep_ms(self.rng.uniform(12.0, 32.0))
                await self.raw_keyboard.up(held)
                held = ch
                if use_shift:
                    await self._sleep_ms(hold * 0.5)
                    await self.raw_keyboard.up(ch)
                    await self.raw_keyboard.up("Shift")
                    held = None
            else:
                if held:
                    await self.raw_keyboard.up(held)
                    held = None
                await self._sleep_ms(delay)
                if use_shift:
                    await self.raw_keyboard.down("Shift")
                await self.raw_keyboard.down(ch)
                await self._sleep_ms(hold)
                await self.raw_keyboard.up(ch)
                if use_shift:
                    await self.raw_keyboard.up("Shift")
        if held:
            await self._sleep_ms(self.rng.uniform(self.cfg.key_hold_ms_min, self.cfg.key_hold_ms_max))
            await self.raw_keyboard.up(held)

    async def fill(self, selector: str, value: str, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = await self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        if not info.get("focused"):
            await self.click(selector, frame=frame, timeout=timeout)
        select_all = "Meta+a" if self.is_macos else "Control+a"
        await self.raw_keyboard.press(select_all)
        await self._sleep_ms(self.rng.uniform(35.0, 85.0))
        await self.raw_keyboard.press("Backspace")
        await self._sleep_ms(self.rng.uniform(45.0, 110.0))
        allow_typos = info.get("inputType", "") not in _NO_TYPO_INPUT_TYPES
        if value:
            await self.type_text(value, allow_typos=allow_typos)

    async def check(self, selector: str, desired: bool, *, frame: Any | None = None, timeout: float = 30000.0) -> None:
        info = await self._wait_and_scroll_into_view(selector, frame=frame, timeout_ms=timeout)
        if bool(info.get("checked")) != desired:
            await self.click(selector, frame=frame, timeout=timeout)
