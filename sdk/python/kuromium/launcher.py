"""Drop-in Sync & Async Playwright launcher, BrowserForge & CDP server for Kuromium."""

from __future__ import annotations

import logging
import os
import platform
import random
import socket
import subprocess
import time
import urllib.request
import uuid
import warnings
from pathlib import Path
from typing import Any

from .fingerprint import PersonaProfile, validate_root_overrides, write_persona_file
from .geoip import resolve_geoip
from .gpu import has_accessible_hardware_gpu
from .human import HumanPreset, patch_browser, patch_browser_async, patch_context, patch_context_async
from .widevine import seed_widevine_hint

logger = logging.getLogger("kuromium")

PROFILE_SEED_FILE = ".kuromium-seed"
SEED_MIN, SEED_MAX = 100000, 2**53 - 1


def _default_binary() -> str:
    env_bin = os.environ.get("KUROMIUM_BINARY")
    if env_bin:
        return env_bin
    home = Path.home()
    out_roots = (Path("/work/chromium/src/out"), home / "build" / "kuromium" / "chromium" / "src" / "out")
    per_milestone = [d / "kuromium" for root in out_roots if root.is_dir()
                     for d in sorted(root.glob("release-m*"), reverse=True) + sorted(root.glob("dev-m*"), reverse=True)]
    for candidate in (
        *per_milestone,
        home / ".kuromium" / "kuromium",
        Path("/opt/kuromium/kuromium"),
        Path("/usr/local/bin/kuromium"),
    ):
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("Set KUROMIUM_BINARY or pass executable_path explicitly.")


_COMPAT_FONT_WARNING = (
    "compat font mode: bundled open fonts approximate Windows Latin metrics and include no non-Latin script fonts (CJK, Thai, Indic, ...); pass font_dir= (KUROMIUM_FONT_DIR) with a Windows Fonts directory for real fonts."
)


def _check_font_wrapper(executable_path: str) -> None:
    """`font_dir` is applied by the `kuromium` launcher wrapper (fontconfig + font mode);
    a bare `chrome` binary would silently ignore it."""
    exe = Path(executable_path)
    if not (exe.name == "kuromium" and (exe.parent / "fonts" / "fonts-real.conf.template").is_file()):
        raise ValueError(
            f"font_dir needs the kuromium launcher wrapper (with fonts/fonts-real.conf.template next to it); "
            f"{executable_path!r} is not one. Point executable_path at <out dir or package>/kuromium."
        )


def _ensure_persistent_seed(user_data_dir: str | Path, explicit_seed: int | str | None) -> int | str | None:
    """Atomically read or create `<user_data_dir>/.kuromium-seed` (hardlink-safe)."""
    if explicit_seed is not None:
        return explicit_seed
    profile = Path(user_data_dir)
    seed_path = profile / PROFILE_SEED_FILE
    if seed_path.is_file():
        try:
            raw = seed_path.read_text(encoding="ascii").strip()
            if raw.isdigit():
                return int(raw)
        except OSError:
            pass
    profile.mkdir(parents=True, exist_ok=True)
    new_seed = random.randint(SEED_MIN, SEED_MAX)
    tmp = profile / f"{PROFILE_SEED_FILE}.{uuid.uuid4().hex}.tmp"
    try:
        with open(tmp, "w", encoding="ascii", newline="\n") as f:
            f.write(f"{new_seed}\n")
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, seed_path)
        except FileExistsError:
            pass
        except OSError:
            try:
                with open(seed_path, "x", encoding="ascii", newline="\n") as f:
                    f.write(f"{new_seed}\n")
                    f.flush()
                    os.fsync(f.fileno())
            except FileExistsError:
                pass
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        raw = seed_path.read_text(encoding="ascii").strip()
        if raw.isdigit():
            return int(raw)
    except OSError:
        pass
    return new_seed


_KUROMIUM_OPTION_KEYS = frozenset({
    "executable_path",
    "headless",
    "seed",
    "os_name",
    "timezone",
    "languages",
    "webrtc_ip",
    "geo",
    "noise_mode",
    "audio_noise",
    "rects_noise",
    "color_scheme",
    "keyboard_layout",
    "ipv4_only",
    "socks5_udp",
    "remote_dns",
    "browserforge",
    "persona",
    "proxy",
    "geoip",
    "gpu_mode",
    "gpu_pci",
    "humanize",
    "human_preset",
    "human_config",
    "args",
    "device_pixel_ratio",
    "device_class",
    "catalog_index",
    "ui_locale",
    "office_fonts",
    "windows_hello",
    "webcam",
    "bluetooth",
    "sandbox",
    "strip_automation_lifecycle",
    "font_dir",
})


def build_launch_options(
    *,
    executable_path: str | None = None,
    headless: bool = True,
    seed: int | str | None = None,
    os_name: str | None = None,
    timezone: str | None = None,
    languages: str | None = None,
    webrtc_ip: str | None = None,
    geo: tuple[float, float] | tuple[float, float, float] | None = None,
    noise_mode: str | None = None,
    audio_noise: bool | None = None,
    rects_noise: bool | None = None,
    color_scheme: str | None = None,
    keyboard_layout: str | None = None,
    ipv4_only: bool = False,
    socks5_udp: bool = False,
    remote_dns: bool = True,
    browserforge: bool = False,
    persona: PersonaProfile | dict[str, Any] | None = None,
    proxy: str | dict[str, Any] | None = None,
    geoip: bool = False,
    gpu_mode: str = "swiftshader",
    gpu_pci: str | None = None,
    args: list[str] | None = None,
    device_pixel_ratio: float | None = None,
    device_class: str | None = None,
    catalog_index: int | None = None,
    ui_locale: str | None = None,
    office_fonts: bool | None = None,
    windows_hello: bool | None = None,
    webcam: bool | None = None,
    bluetooth: bool | None = None,
    sandbox: bool | None = None,
    strip_automation_lifecycle: bool = False,
    font_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Build Playwright launch kwargs configured for stealth Kuromium.

    Key options:
      - Hardware is sampled by the browser from its BrowserForge-derived catalog; `browserforge=` is accepted for compatibility and ignored.
        Only root variables can be overridden (`persona=` dict, CLI-style kwargs).
      - `socks5_udp=True` is rejected: SOCKS5 UDP ASSOCIATE is not implemented and
        WebRTC UDP must never bypass the proxy.
      - `sandbox`: None = auto (enabled when user namespaces work), True/False forces.
      - `font_dir`: real Windows fonts directory (font mode `real`).
      - `gpu_mode`: `"swiftshader"` | `"hardware"` | `"auto"`.
      - `ipv4_only=True`: unified IPv4-only DNS + IPv6 literal + WebRTC policy.
      - `remote_dns=True`: prevent local DNS leaks when `proxy` is configured.
    """
    proxy_url: str | None = None
    proxy_dict: dict[str, Any] | None = None
    if isinstance(proxy, str):
        proxy_url = proxy
        proxy_dict = {"server": proxy}
    elif isinstance(proxy, dict):
        proxy_dict = dict(proxy)
        proxy_url = proxy.get("server")

    if geoip:
        geo_res = resolve_geoip(proxy=proxy_url)
        timezone = timezone or geo_res.timezone
        languages = languages or geo_res.languages
        webrtc_ip = webrtc_ip or geo_res.ip
        if geo is None and geo_res.latitude is not None and geo_res.longitude is not None:
            geo = (geo_res.latitude, geo_res.longitude, 50.0)

    use_swiftshader = (
        gpu_mode == "swiftshader"
        or (gpu_mode == "auto" and not has_accessible_hardware_gpu(gpu_pci))
    )

    if socks5_udp:
        raise ValueError(
            "socks5_udp=True is not supported: Kuromium does not implement SOCKS5 UDP "
            "ASSOCIATE, so WebRTC UDP would leave the proxy."
        )
    if browserforge:
        warnings.warn("browserforge= is ignored: the browser samples hardware from its catalog.",
                      DeprecationWarning, stacklevel=2)
    use_sandbox = _userns_sandbox_available() if sandbox is None else bool(sandbox)

    launch_args = [
        "--disable-dev-shm-usage",
    ]
    if not use_sandbox:
        launch_args.insert(0, "--no-sandbox")
    if use_swiftshader:
        launch_args.extend([
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--enable-unsafe-webgpu",
            "--enable-features=Vulkan",
            "--use-webgpu-adapter=swiftshader",
            "--kuromium-gpu-mode=swiftshader",
        ])
    else:
        launch_args.append("--kuromium-gpu-mode=hardware")

    if headless:
        launch_args.append("--headless=new")

    # Enforce remote DNS resolution when proxy is active (RFC GAP-D04)
    if proxy_url and remote_dns and not any(a.startswith("--host-resolver-rules") for a in (args or [])):
        if proxy_url.lower().startswith("socks"):
            launch_args.append("--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1")

    # Root-only persona overrides handed to the C++ sampler.
    if isinstance(persona, PersonaProfile):
        launch_args.append(f"--kuromium-persona-file={persona.write_temp_file()}")
    elif isinstance(persona, dict):
        launch_args.append(f"--kuromium-persona-file={write_persona_file(validate_root_overrides(dict(persona)))}")

    if seed is not None:
        launch_args.append(f"--kuromium-seed={seed}")
    if os_name:
        if os_name.lower() in ("macos", "mac", "darwin") and platform.machine().lower() not in ("arm64", "aarch64"):
            raise ValueError(
                "os_name='macos' needs an arm64 host: every macOS persona is Apple Silicon, whose "
                "UA-CH architecture is 'arm', and the CPU architecture stays locked to the host."
            )
        launch_args.append(f"--kuromium-os={os_name}")
    if timezone:
        launch_args.append(f"--kuromium-timezone={timezone}")
    if languages:
        launch_args.append(f"--kuromium-languages={languages}")
    if webrtc_ip:
        launch_args.append(f"--kuromium-webrtc-ip={webrtc_ip}")
    if geo is not None:
        if len(geo) == 3:
            launch_args.append(f"--kuromium-geo={geo[0]},{geo[1]},{geo[2]}")
        else:
            launch_args.append(f"--kuromium-geo={geo[0]},{geo[1]}")
    if noise_mode:
        launch_args.append(f"--kuromium-noise-mode={noise_mode}")
    if audio_noise is not None:
        launch_args.append(f"--kuromium-audio-noise={'on' if audio_noise else 'off'}")
    if rects_noise is not None:
        launch_args.append(f"--kuromium-rects-noise={'on' if rects_noise else 'off'}")
    if color_scheme:
        launch_args.append(f"--kuromium-color-scheme={color_scheme}")
    if keyboard_layout:
        launch_args.append(f"--kuromium-keyboard-layout={keyboard_layout}")
    if ipv4_only:
        launch_args.append("--kuromium-ipv4-only")
    if proxy_url:
        launch_args.append("--kuromium-proxied")
    if device_pixel_ratio is not None:
        launch_args.append(f"--kuromium-dpr={device_pixel_ratio}")
    if device_class:
        launch_args.append(f"--kuromium-device-class={device_class}")
    if catalog_index is not None:
        launch_args.append(f"--kuromium-catalog-index={catalog_index}")
    if ui_locale:
        launch_args.append(f"--kuromium-ui-locale={ui_locale}")
    for flag, val in (("office-fonts", office_fonts), ("windows-hello", windows_hello),
                      ("webcam", webcam), ("bluetooth", bluetooth)):
        if val is not None:
            launch_args.append(f"--kuromium-{flag}={'on' if val else 'off'}")
    if strip_automation_lifecycle:
        launch_args.append("--kuromium-strip-automation-lifecycle")
    if args:
        launch_args.extend(args)

    ignore_default_args = [
        "--enable-automation",
        "--disable-popup-blocking",
        "--disable-ipc-flooding-protection",
        "--hide-scrollbars",
    ]
    if not use_swiftshader:
        ignore_default_args.append("--enable-unsafe-swiftshader")

    opts: dict[str, Any] = {
        "executable_path": executable_path or _default_binary(),
        "headless": headless,
        "ignore_default_args": ignore_default_args,
        "args": launch_args,
        "chromium_sandbox": use_sandbox,
    }
    if font_dir:
        _check_font_wrapper(opts["executable_path"])
        opts["env"] = {**os.environ, "KUROMIUM_FONT_DIR": os.fspath(font_dir)}
    elif not os.environ.get("KUROMIUM_FONT_DIR"):
        warnings.warn(_COMPAT_FONT_WARNING, UserWarning, stacklevel=2)
    if proxy_dict:
        opts["proxy"] = proxy_dict
    return opts


def _userns_sandbox_available() -> bool:
    """True when Chromium's user-namespace sandbox can start on this host."""
    try:
        res = subprocess.run(["unshare", "--user", "--map-root-user", "true"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


_NO_VIEWPORT_KEYS = ("viewport", "no_viewport", "screen", "device_scale_factor", "is_mobile")


def _default_real_window(browser: Any) -> Any:
    """contexts/pages default to the real (persona-sized) window
    instead of Playwright's fixed 1280x720 viewport emulation."""
    for name in ("new_context", "new_page"):
        orig = getattr(browser, name, None)
        if orig is None:
            continue

        def make(orig_fn: Any) -> Any:
            def wrapper(*args: Any, **kw: Any) -> Any:
                if not any(k in kw for k in _NO_VIEWPORT_KEYS):
                    kw["no_viewport"] = True
                return orig_fn(*args, **kw)
            return wrapper

        try:
            setattr(browser, name, make(orig))
        except (AttributeError, TypeError):
            pass
    return browser


def _pw_kw_with_real_window(pw_kw: dict[str, Any]) -> dict[str, Any]:
    if not any(k in pw_kw for k in _NO_VIEWPORT_KEYS):
        pw_kw = {**pw_kw, "no_viewport": True}
    return pw_kw


def _split_launch_kwargs(kwargs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Split kwargs into (kuromium_launch_kw, humanize_kw, playwright_kw).

    Also intercepts Playwright's `locale` and `timezone_id` kwargs and routes
    them to Kuromium's native C++ persona flags instead of detectable CDP emulation.
    """
    kuromium_kw: dict[str, Any] = {}
    human_kw: dict[str, Any] = {}
    pw_kw: dict[str, Any] = {}
    for k, v in kwargs.items():
        if k in ("humanize", "human_preset", "human_config"):
            human_kw[k] = v
        elif k in _KUROMIUM_OPTION_KEYS:
            kuromium_kw[k] = v
        elif k == "timezone_id":
            kuromium_kw.setdefault("timezone", v)
        elif k == "locale":
            # Route locale to C++ --kuromium-languages instead of CDP emulation
            if isinstance(v, str) and v:
                base_lang = v.split("-")[0]
                kuromium_kw.setdefault("languages", f"{v},{base_lang}" if base_lang != v else v)
        else:
            pw_kw[k] = v
    return kuromium_kw, human_kw, pw_kw


def launch(playwright: Any, **kwargs: Any) -> Any:
    """Launch stealth Kuromium synchronously via Playwright."""
    kuromium_kw, human_kw, pw_kw = _split_launch_kwargs(kwargs)
    opts = build_launch_options(**kuromium_kw)
    opts.update(pw_kw)
    browser = _default_real_window(playwright.chromium.launch(**opts))
    if human_kw.get("humanize"):
        patch_browser(
            browser,
            preset=human_kw.get("human_preset", "default"),
            config=human_kw.get("human_config"),
        )
    return browser


async def launch_async(playwright: Any, **kwargs: Any) -> Any:
    """Launch stealth Kuromium asynchronously via `async_playwright`."""
    kuromium_kw, human_kw, pw_kw = _split_launch_kwargs(kwargs)
    opts = build_launch_options(**kuromium_kw)
    opts.update(pw_kw)
    browser = _default_real_window(await playwright.chromium.launch(**opts))
    if human_kw.get("humanize"):
        patch_browser_async(
            browser,
            preset=human_kw.get("human_preset", "default"),
            config=human_kw.get("human_config"),
        )
    return browser


def launch_context(playwright: Any, *, viewport: Any = None, **kwargs: Any) -> Any:
    """Convenience helper: launch browser and return a single BrowserContext."""
    browser = launch(playwright, **kwargs)
    ctx_kw: dict[str, Any] = {}
    if viewport is not None:
        ctx_kw["viewport"] = viewport
    ctx = browser.new_context(**ctx_kw)
    orig_close = ctx.close

    def _close_both() -> None:
        try:
            orig_close()
        finally:
            browser.close()

    ctx.close = _close_both
    return ctx


async def launch_context_async(playwright: Any, *, viewport: Any = None, **kwargs: Any) -> Any:
    """Async convenience helper: launch browser and return a single BrowserContext."""
    browser = await launch_async(playwright, **kwargs)
    ctx_kw: dict[str, Any] = {}
    if viewport is not None:
        ctx_kw["viewport"] = viewport
    ctx = await browser.new_context(**ctx_kw)
    orig_close = ctx.close

    async def _close_both() -> None:
        try:
            await orig_close()
        finally:
            await browser.close()

    ctx.close = _close_both
    return ctx


def launch_persistent_context(
    playwright: Any,
    user_data_dir: str | Path,
    **kwargs: Any,
) -> Any:
    """Launch a persistent Kuromium profile (persists `.kuromium-seed` + seeds Widevine hint)."""
    kuromium_kw, human_kw, pw_kw = _split_launch_kwargs(kwargs)
    kuromium_kw["seed"] = _ensure_persistent_seed(user_data_dir, kuromium_kw.get("seed"))
    opts = build_launch_options(**kuromium_kw)
    seed_widevine_hint(user_data_dir, opts["executable_path"])
    opts.update(_pw_kw_with_real_window(pw_kw))
    ctx = playwright.chromium.launch_persistent_context(str(user_data_dir), **opts)
    if human_kw.get("humanize"):
        patch_context(
            ctx,
            preset=human_kw.get("human_preset", "default"),
            config=human_kw.get("human_config"),
        )
    return ctx


async def launch_persistent_context_async(
    playwright: Any,
    user_data_dir: str | Path,
    **kwargs: Any,
) -> Any:
    """Async counterpart of `launch_persistent_context`."""
    kuromium_kw, human_kw, pw_kw = _split_launch_kwargs(kwargs)
    kuromium_kw["seed"] = _ensure_persistent_seed(user_data_dir, kuromium_kw.get("seed"))
    opts = build_launch_options(**kuromium_kw)
    seed_widevine_hint(user_data_dir, opts["executable_path"])
    opts.update(_pw_kw_with_real_window(pw_kw))
    ctx = await playwright.chromium.launch_persistent_context(str(user_data_dir), **opts)
    if human_kw.get("humanize"):
        patch_context_async(
            ctx,
            preset=human_kw.get("human_preset", "default"),
            config=human_kw.get("human_config"),
        )
    return ctx


class KuromiumServer:
    """Fortress-style raw CDP launcher: `with KuromiumServer() as k: connect_over_cdp(k.cdp_url)`."""

    def __init__(
        self,
        *,
        executable_path: str | None = None,
        port: int = 0,
        user_data_dir: str | Path | None = None,
        headless: bool = True,
        **persona_kwargs: Any,
    ) -> None:
        self.executable_path = executable_path or _default_binary()
        self.port = port or self._free_port()
        self.user_data_dir = str(user_data_dir) if user_data_dir else None
        self.headless = headless
        self.persona_kwargs = persona_kwargs
        self._proc: subprocess.Popen[bytes] | None = None

    @staticmethod
    def _free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    @property
    def cdp_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    def start(self, timeout: float = 15.0) -> "KuromiumServer":
        kw = dict(self.persona_kwargs)
        if self.user_data_dir:
            kw["seed"] = _ensure_persistent_seed(self.user_data_dir, kw.get("seed"))
        opts = build_launch_options(
            executable_path=self.executable_path,
            headless=self.headless,
            **kw,
        )
        if self.user_data_dir:
            seed_widevine_hint(self.user_data_dir, opts["executable_path"])
        cmd = [
            opts["executable_path"],
            f"--remote-debugging-port={self.port}",
            "--remote-debugging-address=127.0.0.1",
            *opts["args"],
        ]
        if self.user_data_dir:
            cmd.append(f"--user-data-dir={self.user_data_dir}")
        proxy_cfg = opts.get("proxy")
        if isinstance(proxy_cfg, dict) and proxy_cfg.get("server"):
            cmd.append(f"--proxy-server={proxy_cfg['server']}")
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"{self.cdp_url}/json/version", timeout=1.0) as r:
                    if r.status == 200:
                        return self
            except Exception:
                time.sleep(0.15)
        self.stop()
        raise TimeoutError(f"Kuromium CDP did not become ready on {self.cdp_url}")

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def __enter__(self) -> "KuromiumServer":
        return self.start()

    def __exit__(self, *args: object) -> None:
        self.stop()


def stealth_screenshot(page: Any, **kwargs: Any) -> bytes:
    """Capture a screenshot without injecting caret-color style mutations into the DOM."""
    kwargs.setdefault("caret", "initial")
    return page.screenshot(**kwargs)


async def stealth_screenshot_async(page: Any, **kwargs: Any) -> bytes:
    """Async counterpart of `stealth_screenshot`."""
    kwargs.setdefault("caret", "initial")
    return await page.screenshot(**kwargs)
