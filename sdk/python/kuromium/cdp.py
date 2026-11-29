"""Kuromium engine-level CDP persona helpers.

A persona is fixed for the lifetime of a BrowserContext once it has navigated.
`set_persona` only succeeds on a fresh context (before its first navigation) and
only accepts root variables; to switch identity, create a new context. Derived
values (UA, GPU, screen, cores, ...) are always re-derived by the browser's
single sampler.
"""

from __future__ import annotations

from typing import Any

from .fingerprint import validate_root_overrides


def get_persona(cdp_session: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Query the active C++ KuromiumPersona for the session's BrowserContext."""
    params: dict[str, Any] = {"scope": scope} if scope else {}
    return cdp_session.send("Kuromium.getPersona", params)


def set_persona(cdp_session: Any, **overrides: Any) -> dict[str, Any]:
    """Set root variables of a fresh (not yet navigated) BrowserContext's persona."""
    return cdp_session.send("Kuromium.setPersona", validate_root_overrides(overrides))


async def get_persona_async(cdp_session: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Async counterpart of `get_persona`."""
    params: dict[str, Any] = {"scope": scope} if scope else {}
    return await cdp_session.send("Kuromium.getPersona", params)


async def set_persona_async(cdp_session: Any, **overrides: Any) -> dict[str, Any]:
    """Async counterpart of `set_persona`."""
    return await cdp_session.send("Kuromium.setPersona", validate_root_overrides(overrides))


class KuromiumCDP:
    """Ergonomic sync wrapper around a Playwright Page or CDPSession for Kuromium.* commands."""

    def __init__(self, page_or_cdp: Any) -> None:
        if hasattr(page_or_cdp, "send"):
            self.cdp = page_or_cdp
        else:
            self.cdp = page_or_cdp.context.new_cdp_session(page_or_cdp)

    def get_persona(self, *, scope: str | None = None) -> dict[str, Any]:
        return get_persona(self.cdp, scope=scope)

    def set_persona(self, **overrides: Any) -> dict[str, Any]:
        return set_persona(self.cdp, **overrides)


class AsyncKuromiumCDP:
    """Ergonomic async wrapper around an async Playwright Page or CDPSession."""

    def __init__(self, page_or_cdp: Any) -> None:
        if hasattr(page_or_cdp, "send"):
            self._page = None
            self.cdp = page_or_cdp
        else:
            self._page = page_or_cdp
            self.cdp = None

    async def _ensure_cdp(self) -> Any:
        if self.cdp is None:
            self.cdp = await self._page.context.new_cdp_session(self._page)
        return self.cdp

    async def get_persona(self, *, scope: str | None = None) -> dict[str, Any]:
        return await get_persona_async(await self._ensure_cdp(), scope=scope)

    async def set_persona(self, **overrides: Any) -> dict[str, Any]:
        return await set_persona_async(await self._ensure_cdp(), **overrides)
