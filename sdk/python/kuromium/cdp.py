"""Kuromium engine-level CDP persona & snapshot-restore helpers."""

from __future__ import annotations

from typing import Any


def _on_restore_params(
    seed: int | str | None = None,
    scope: str | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = dict(overrides or {})
    if seed is not None:
        params["seed"] = str(seed) if isinstance(seed, int) else seed
    if scope:
        params["scope"] = scope
    return params


def get_persona(cdp_session: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Query the active C++ KuromiumPersona for the session's BrowserContext."""
    params: dict[str, Any] = {"scope": scope} if scope else {}
    return cdp_session.send("Kuromium.getPersona", params)


def set_persona(cdp_session: Any, **overrides: Any) -> dict[str, Any]:
    """Atomically update the active BrowserContext Persona via shared memory (no restart)."""
    return cdp_session.send("Kuromium.setPersona", overrides)


def on_restore(
    cdp_session: Any,
    *,
    seed: int | str | None = None,
    scope: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """Live re-seed after VM/container snapshot restore (Fortress on_restore parity)."""
    return cdp_session.send("Kuromium.onRestore", _on_restore_params(seed, scope, overrides))


async def get_persona_async(cdp_session: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Async counterpart of `get_persona`."""
    params: dict[str, Any] = {"scope": scope} if scope else {}
    return await cdp_session.send("Kuromium.getPersona", params)


async def set_persona_async(cdp_session: Any, **overrides: Any) -> dict[str, Any]:
    """Async counterpart of `set_persona`."""
    return await cdp_session.send("Kuromium.setPersona", overrides)


async def on_restore_async(
    cdp_session: Any,
    *,
    seed: int | str | None = None,
    scope: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    """Async counterpart of `on_restore`."""
    return await cdp_session.send("Kuromium.onRestore", _on_restore_params(seed, scope, overrides))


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

    def on_restore(
        self,
        *,
        seed: int | str | None = None,
        scope: str | None = None,
        **overrides: Any,
    ) -> dict[str, Any]:
        return on_restore(self.cdp, seed=seed, scope=scope, **overrides)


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

    async def on_restore(
        self,
        *,
        seed: int | str | None = None,
        scope: str | None = None,
        **overrides: Any,
    ) -> dict[str, Any]:
        return await on_restore_async(await self._ensure_cdp(), seed=seed, scope=scope, **overrides)
