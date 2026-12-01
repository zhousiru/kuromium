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


WINDOW_STATES = ("active", "inactive", "occluded", "minimized")


def _lifecycle_params(target_id: str | None, **params: Any) -> dict[str, Any]:
    if target_id:
        params["targetId"] = target_id
    return params


def _window_state_params(state: str, target_id: str | None) -> dict[str, Any]:
    if state not in WINDOW_STATES:
        raise ValueError(f"state must be one of {WINDOW_STATES}")
    return _lifecycle_params(target_id, state=state)


def set_window_state(cdp_session: Any, state: str, *, target_id: str | None = None) -> dict[str, Any]:
    """Put the browser window holding a tab into a desktop state.

    "active" (foreground), "inactive" (another app in front, Chrome uncovered:
    blur only), "occluded" (covered: blur, then hidden) or "minimized". Only the
    window's front tab is affected; nothing is frozen. `target_id` is any tab of
    the window (default: the page session's tab); Browser.getWindowForTarget
    gives the window id.
    """
    return cdp_session.send("Kuromium.setWindowState", _window_state_params(state, target_id))


def set_freezing_vote(cdp_session: Any, vote: bool, *, target_id: str | None = None) -> dict[str, Any]:
    """Cast or release the freezing vote Chrome casts for tabs of a collapsed tab group.

    Chrome freezes the tab once its own policy allows it (hidden for 5 minutes,
    not audible, no WebRTC/Web Locks/...) and unfreezes it whenever it becomes visible.
    """
    return cdp_session.send("Kuromium.setFreezingVote", _lifecycle_params(target_id, vote=bool(vote)))


def get_tab_lifecycle(cdp_session: Any, *, target_id: str | None = None) -> dict[str, Any]:
    """Browser-side lifecycle state of a tab: visibility, window state, freezing
    vote, frozen, cannot-freeze reasons."""
    return cdp_session.send("Kuromium.getTabLifecycle", _lifecycle_params(target_id))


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

    def set_window_state(self, state: str, *, target_id: str | None = None) -> dict[str, Any]:
        return set_window_state(self.cdp, state, target_id=target_id)

    def set_freezing_vote(self, vote: bool, *, target_id: str | None = None) -> dict[str, Any]:
        return set_freezing_vote(self.cdp, vote, target_id=target_id)

    def get_tab_lifecycle(self, *, target_id: str | None = None) -> dict[str, Any]:
        return get_tab_lifecycle(self.cdp, target_id=target_id)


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

    async def set_window_state(self, state: str, *, target_id: str | None = None) -> dict[str, Any]:
        return await (await self._ensure_cdp()).send(
            "Kuromium.setWindowState", _window_state_params(state, target_id))

    async def set_freezing_vote(self, vote: bool, *, target_id: str | None = None) -> dict[str, Any]:
        return await (await self._ensure_cdp()).send(
            "Kuromium.setFreezingVote", _lifecycle_params(target_id, vote=bool(vote)))

    async def get_tab_lifecycle(self, *, target_id: str | None = None) -> dict[str, Any]:
        return await (await self._ensure_cdp()).send("Kuromium.getTabLifecycle", _lifecycle_params(target_id))
