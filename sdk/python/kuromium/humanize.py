"""Behavioral humanization backed by Kuromium's C++ CDP kinematics engine."""

from __future__ import annotations

import random
import time
from typing import Any


class Humanizer:
    """Drives human-like mouse trajectories, typing cadence, and inertial scrolling."""

    def __init__(self, page: Any, cdp_session: Any | None = None) -> None:
        self.page = page
        self.cdp = cdp_session or page.context.new_cdp_session(page)
        self._x = random.uniform(40.0, 180.0)
        self._y = random.uniform(40.0, 140.0)
        self._seed = random.randint(1, 2**31 - 1)
        try:
            persona = self.cdp.send("Kuromium.getPersona", {})
            self._is_macos = persona.get("os") == "macOS"
        except Exception:
            self._is_macos = False

    def _next_seed(self) -> int:
        self._seed = (self._seed * 1103515245 + 12345) & 0x7FFFFFFF
        return self._seed

    def move_to(self, x: float, y: float) -> list[dict[str, Any]]:
        res = self.cdp.send(
            "Kuromium.humanTrajectory",
            {
                "fromX": self._x,
                "fromY": self._y,
                "toX": float(x),
                "toY": float(y),
                "seed": self._next_seed(),
            },
        )
        points = res.get("points") or [{"x": x, "y": y, "dtMs": 12}]
        for pt in points:
            self.page.mouse.move(pt["x"], pt["y"])
            time.sleep(max(0.002, pt["dtMs"] / 1000.0))
        self._x = float(x)
        self._y = float(y)
        return points

    def click(self, selector: str) -> None:
        loc = self.page.locator(selector).first
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        if not box:
            raise RuntimeError(f"Element {selector!r} has no bounding box")
        tx = box["x"] + box["width"] * random.uniform(0.32, 0.68)
        ty = box["y"] + box["height"] * random.uniform(0.32, 0.68)
        self.move_to(tx, ty)
        time.sleep(random.uniform(0.03, 0.09))
        self.page.mouse.down()
        time.sleep(random.uniform(0.04, 0.11))
        self.page.mouse.up()

    def type_text(self, selector: str, text: str, *, clear: bool = True) -> None:
        self.click(selector)
        if clear:
            select_all = "Meta+a" if self._is_macos else "Control+a"
            self.page.keyboard.press(select_all)
            time.sleep(random.uniform(0.04, 0.09))
            self.page.keyboard.press("Backspace")
            time.sleep(random.uniform(0.05, 0.12))
        plan = self.cdp.send(
            "Kuromium.humanTypePlan",
            {"text": text, "seed": self._next_seed()},
        ).get("steps") or []
        for idx, ch in enumerate(text):
            st = plan[idx] if idx < len(plan) else {"delayMs": 70, "holdMs": 40}
            time.sleep(max(0.005, st["delayMs"] / 1000.0))
            self.page.keyboard.down(ch)
            time.sleep(max(0.005, st["holdMs"] / 1000.0))
            self.page.keyboard.up(ch)

    def fill(self, selector: str, text: str, *, clear: bool = True) -> None:
        """Focus a field via real pointer click (if not already focused) before typing."""
        loc = self.page.locator(selector).first
        already_focused = loc.evaluate("el => document.activeElement === el")
        if not already_focused:
            self.click(selector)
        if clear:
            select_all = "Meta+a" if self._is_macos else "Control+a"
            self.page.keyboard.press(select_all)
            time.sleep(random.uniform(0.04, 0.09))
            self.page.keyboard.press("Backspace")
            time.sleep(random.uniform(0.05, 0.12))
        plan = self.cdp.send(
            "Kuromium.humanTypePlan",
            {"text": text, "seed": self._next_seed()},
        ).get("steps") or []
        for idx, ch in enumerate(text):
            st = plan[idx] if idx < len(plan) else {"delayMs": 70, "holdMs": 40}
            time.sleep(max(0.005, st["delayMs"] / 1000.0))
            self.page.keyboard.down(ch)
            time.sleep(max(0.005, st["holdMs"] / 1000.0))
            self.page.keyboard.up(ch)

    def scroll(self, delta_y: float) -> list[dict[str, Any]]:
        steps = self.cdp.send(
            "Kuromium.humanScrollPlan",
            {"deltaY": float(delta_y), "seed": self._next_seed()},
        ).get("steps") or [{"deltaY": delta_y, "dtMs": 30}]
        for st in steps:
            self.page.mouse.wheel(0, st["deltaY"])
            time.sleep(max(0.005, st["dtMs"] / 1000.0))
        return steps


def stealth_screenshot(page: Any, **kwargs: Any) -> bytes:
    """Capture a screenshot without injecting caret-color style mutations into the DOM."""
    kwargs.setdefault("caret", "initial")
    return page.screenshot(**kwargs)


def humanize_page(page: Any) -> Humanizer:
    """Attach a Humanizer instance to a Playwright Page."""
    h = Humanizer(page)
    page.kuromium_humanizer = h
    return h
