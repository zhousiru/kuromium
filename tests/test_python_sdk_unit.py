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

    def test_wheel_notches_are_whole_windows_notches(self) -> None:
        from kuromium.human.engine import _wheel_notches

        self.assertEqual(_wheel_notches(0.0, 240.0, 100.0), [(0.0, 100.0)] * 2)
        self.assertEqual(_wheel_notches(0.0, 250.0, 100.0), [(0.0, 100.0)] * 3)
        self.assertEqual(_wheel_notches(0.0, -30.0, 100.0), [(0.0, -100.0)])
        self.assertEqual(_wheel_notches(0.5, 1.0, 100.0), [])
        self.assertEqual(_wheel_notches(-160.0, 90.0, 100.0), [(0.0, 100.0), (-100.0, 0.0), (-100.0, 0.0)])

    def test_cdp_sync_and_async_wrappers(self) -> None:
        sync_cdp = _FakeSyncCDP()
        wrapper = kuromium.KuromiumCDP(sync_cdp)
        wrapper.get_persona(scope="context")
        wrapper.set_persona(timezone="Asia/Tokyo")
        self.assertFalse(hasattr(wrapper, "on_restore"))
        self.assertFalse(hasattr(kuromium, "on_restore"))
        self.assertEqual(
            sync_cdp.calls,
            [
                ("Kuromium.getPersona", {"scope": "context"}),
                ("Kuromium.setPersona", {"timezone": "Asia/Tokyo"}),
            ],
        )

        async def run_async() -> None:
            async_cdp = _FakeAsyncCDP()
            aw = kuromium.AsyncKuromiumCDP(async_cdp)
            await aw.get_persona()
            await aw.set_persona(languages="ja-JP,ja")
            self.assertEqual(
                async_cdp.calls,
                [
                    ("Kuromium.getPersona", {}),
                    ("Kuromium.setPersona", {"languages": "ja-JP,ja"}),
                ],
            )

        asyncio.run(run_async())

    def test_tab_lifecycle_wrappers(self) -> None:
        cdp = _FakeSyncCDP()
        k = kuromium.KuromiumCDP(cdp)
        k.set_window_state("occluded")
        k.set_freezing_vote(True, target_id="T2")
        kuromium.get_tab_lifecycle(cdp, target_id="T3")
        self.assertEqual(cdp.calls, [
            ("Kuromium.setWindowState", {"state": "occluded"}),
            ("Kuromium.setFreezingVote", {"vote": True, "targetId": "T2"}),
            ("Kuromium.getTabLifecycle", {"targetId": "T3"}),
        ])
        with self.assertRaises(ValueError):
            k.set_window_state("hidden")
        acdp = _FakeAsyncCDP()
        ak = kuromium.AsyncKuromiumCDP(acdp)
        asyncio.run(ak.set_window_state("minimized", target_id="T1"))
        asyncio.run(ak.get_tab_lifecycle())
        self.assertEqual(acdp.calls, [
            ("Kuromium.setWindowState", {"state": "minimized", "targetId": "T1"}),
            ("Kuromium.getTabLifecycle", {}),
        ])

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
        self.assertIn("--kuromium-proxied", opts["args"])

    def test_undeliverable_roots_and_font_wrapper(self) -> None:
        import platform
        import tempfile
        if platform.machine().lower() not in ("arm64", "aarch64"):
            with self.assertRaises(ValueError):
                kuromium.build_launch_options(executable_path="/x/kuromium", os_name="macos")
        with self.assertRaises(ValueError):
            kuromium.build_launch_options(executable_path="/x/chrome", font_dir="/fonts")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "fonts").mkdir()
            (Path(d) / "fonts" / "fonts-real.conf.template").write_text("")
            opts = kuromium.build_launch_options(executable_path=str(Path(d) / "kuromium"), font_dir="/fonts")
            self.assertEqual(opts["env"]["KUROMIUM_FONT_DIR"], "/fonts")
        self.assertNotIn("--kuromium-strip-automation-lifecycle",
                         kuromium.build_launch_options(executable_path="/x/kuromium")["args"])
        self.assertIn("--kuromium-strip-automation-lifecycle",
                      kuromium.build_launch_options(executable_path="/x/kuromium",
                                                    strip_automation_lifecycle=True)["args"])

    def test_root_only_contract(self) -> None:
        from kuromium.fingerprint import validate_root_overrides
        with self.assertRaises(ValueError):
            validate_root_overrides({"webglRenderer": "x"})
        with self.assertRaises(ValueError):
            validate_root_overrides({"hardwareConcurrency": 8})
        self.assertEqual(validate_root_overrides({"languages": "ja-JP,ja", "scope": "context"}),
                         {"languages": "ja-JP,ja", "scope": "context"})
        with self.assertRaises(ValueError):
            kuromium.build_launch_options(executable_path="/bin/true", socks5_udp=True)
        with self.assertRaises(ValueError):
            kuromium.set_persona(_FakeSyncCDP(), uaString="Mozilla/5.0")

    def test_real_window_default(self) -> None:
        from kuromium.launcher import _default_real_window

        class _B:
            def __init__(self):
                self.calls = []

            def new_context(self, **kw):
                self.calls.append(kw)
                return kw

            def new_page(self, **kw):
                self.calls.append(kw)
                return kw

        b = _default_real_window(_B())
        self.assertEqual(b.new_context(), {"no_viewport": True})
        self.assertEqual(b.new_page(viewport={"width": 800, "height": 600}), {"viewport": {"width": 800, "height": 600}})


if __name__ == "__main__":
    unittest.main()
