"""Kuromium engine-level CDP persona & snapshot-restore helpers."""

from __future__ import annotations

from typing import Any


def get_persona(cdp_session: Any, *, scope: str | None = None) -> dict[str, Any]:
    """Query the active C++ KuromiumPersona for the session's BrowserContext."""
    params: dict[str, Any] = {}
    if scope:
        params["scope"] = scope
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
    params: dict[str, Any] = dict(overrides)
    if seed is not None:
        params["seed"] = str(seed) if isinstance(seed, int) else seed
    if scope:
        params["scope"] = scope
    return cdp_session.send("Kuromium.onRestore", params)


class KuromiumCDP:
    """Ergonomic wrapper around a Playwright Page or CDPSession for Kuromium.* commands."""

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
