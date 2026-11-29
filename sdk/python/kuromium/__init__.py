"""Kuromium Python SDK — privacy-isolated Chromium runtime for personal AI agents."""

from .cdp import KuromiumCDP, get_persona, on_restore, set_persona
from .fingerprint import PersonaProfile, generate_browserforge_persona
from .geoip import GeoIPResult, resolve_geoip
from .gpu import (
    GpuSoftwareFallbackError,
    HostGpuDevice,
    IsolatedGpuDisplay,
    has_accessible_hardware_gpu,
    inspect_kernel_gpu_usage,
    list_host_gpus,
    verify_hardware_gpu_rendering,
)
from .human import (
    AsyncHumanEngine,
    HumanConfig,
    HumanPreset,
    SyncHumanEngine,
    patch_browser,
    patch_browser_async,
    patch_context,
    patch_context_async,
    patch_page,
    patch_page_async,
)
from .humanize import Humanizer, humanize_page, stealth_screenshot
from .launcher import (
    KuromiumServer,
    build_launch_options,
    launch,
    launch_async,
    launch_context,
    launch_context_async,
    launch_persistent_context,
    launch_persistent_context_async,
)
from .widevine import resolve_widevine_cdm_dir, seed_widevine_hint

__all__ = [
    "KuromiumCDP",
    "get_persona",
    "set_persona",
    "on_restore",
    "KuromiumServer",
    "PersonaProfile",
    "generate_browserforge_persona",
    "GeoIPResult",
    "resolve_geoip",
    "GpuSoftwareFallbackError",
    "HostGpuDevice",
    "IsolatedGpuDisplay",
    "has_accessible_hardware_gpu",
    "inspect_kernel_gpu_usage",
    "list_host_gpus",
    "verify_hardware_gpu_rendering",
    "HumanConfig",
    "HumanPreset",
    "SyncHumanEngine",
    "AsyncHumanEngine",
    "patch_browser",
    "patch_browser_async",
    "patch_context",
    "patch_context_async",
    "patch_page",
    "patch_page_async",
    "Humanizer",
    "humanize_page",
    "stealth_screenshot",
    "build_launch_options",
    "launch",
    "launch_async",
    "launch_context",
    "launch_context_async",
    "launch_persistent_context",
    "launch_persistent_context_async",
    "resolve_widevine_cdm_dir",
    "seed_widevine_hint",
]
