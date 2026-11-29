#!/usr/bin/env python3
"""Offline unit tests for Kuromium Python SDK (no browser binary required)."""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python"))

import kuromium  # noqa: E402
from kuromium.human.config import PRESETS, resolve_config  # noqa: E402


class _FakeSyncCDP:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def send(self, method: str, params: dict | None = None) -> dict:
        p = params or {}
        self.calls.append((method, p))
        return {"method": method, "params": p}


class _FakeAsyncCDP:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def send(self, method: str, params: dict | None = None) -> dict:
        p = params or {}
        self.calls.append((method, p))
        return {"method": method, "params": p}


class _FakeSyncPage:
    def __init__(self) -> None:
        self.screenshot_calls: list[dict] = []

    def screenshot(self, **kwargs) -> bytes:
        self.screenshot_calls.append(kwargs)
        return b"png"


class _FakeAsyncPage:
    def __init__(self) -> None:
        self.screenshot_calls: list[dict] = []

    async def screenshot(self, **kwargs) -> bytes:
        self.screenshot_calls.append(kwargs)
        return b"png"


class PythonSdkUnitTest(unittest.TestCase):
    def test_exports_and_cleaned_config(self) -> None:
        self.assertFalse(hasattr(kuromium, "Humanizer"))
        self.assertFalse(hasattr(kuromium, "humanize_page"))
        self.assertEqual(set(PRESETS), {"default", "careful", "fast"})

        cfg = resolve_config("fast", {"typo_chance": 0.04})
        self.assertEqual(cfg.min_move_steps, 8)
        self.assertEqual(cfg.typo_chance, 0.04)
        self.assertFalse(hasattr(cfg, "idle_drift_px"))
        self.assertFalse(hasattr(cfg, "scroll_burst_pause_ms_min"))
        self.assertFalse(hasattr(cfg, "scroll_overshoot_chance"))

    def test_cdp_sync_and_async_wrappers(self) -> None:
        sync_cdp = _FakeSyncCDP()
        wrapper = kuromium.KuromiumCDP(sync_cdp)
        wrapper.get_persona(scope="context")
        wrapper.set_persona(timezone="Asia/Tokyo")
        wrapper.on_restore(seed=12345)
        self.assertEqual(
            sync_cdp.calls,
            [
                ("Kuromium.getPersona", {"scope": "context"}),
                ("Kuromium.setPersona", {"timezone": "Asia/Tokyo"}),
                ("Kuromium.onRestore", {"seed": "12345"}),
            ],
        )

        async def run_async() -> None:
            async_cdp = _FakeAsyncCDP()
            aw = kuromium.AsyncKuromiumCDP(async_cdp)
            await aw.get_persona()
            await aw.set_persona(languages="ja-JP,ja")
            await aw.on_restore(seed=99, scope="browser")
            self.assertEqual(
                async_cdp.calls,
                [
                    ("Kuromium.getPersona", {}),
                    ("Kuromium.setPersona", {"languages": "ja-JP,ja"}),
                    ("Kuromium.onRestore", {"seed": "99", "scope": "browser"}),
                ],
            )

        asyncio.run(run_async())

    def test_stealth_screenshot_sync_and_async(self) -> None:
        sp = _FakeSyncPage()
        self.assertEqual(kuromium.stealth_screenshot(sp, full_page=True), b"png")
        self.assertEqual(sp.screenshot_calls, [{"full_page": True, "caret": "initial"}])

        ap = _FakeAsyncPage()
        res = asyncio.run(kuromium.stealth_screenshot_async(ap))
        self.assertEqual(res, b"png")
        self.assertEqual(ap.screenshot_calls, [{"caret": "initial"}])

    def test_build_launch_options(self) -> None:
        opts = kuromium.build_launch_options(
            executable_path="/bin/true",
            seed=42,
            ipv4_only=True,
            proxy="socks5://127.0.0.1:1080",
        )
        self.assertIn("--kuromium-ipv4-only", opts["args"])
        self.assertTrue(any(a.startswith("--host-resolver-rules=") for a in opts["args"]))
        self.assertIn("--hide-scrollbars", opts["ignore_default_args"])


if __name__ == "__main__":
    unittest.main()
