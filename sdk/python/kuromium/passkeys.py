"""Windows Hello passkeys for Windows personas (Kuromium.passkey* CDP domain).

A Windows persona answers WebAuthn requests with a Windows Hello platform
authenticator: discoverable ES256/RS256 credentials, "none" attestation with the
persona's Windows Hello AAGUID, UV on every operation, device-bound (BE=BS=0), and a
signature counter starting at 0. The Windows Hello prompt is simulated with human
timing; the page only sees its outcome.

Credentials live in browser memory only. Give `attach_passkeys` a store and every
new passkey (with its private key) and every counter change is handed to the store
before the page sees the result; on the next launch the store's records are loaded
back. Records are bound to the persona's device (`deviceBinding`): a record from
another device is refused, as a Windows Hello key cannot leave its PC.

Default answers (no `intercept`): `get()` with a matching passkey is approved,
`create()` is declined unless `allow_create=True`, a conditional (autofill)
`get()` waits for `select_autofill()`. With `intercept=True` every request waits
for `approve()` / `cancel()`, e.g. to let a person decide.

As on Windows, the dialog opens 1-2.5 s after the call and, in real-lifecycle mode
(`strip_automation_lifecycle=True`), takes the foreground: the page gets `blur`, then
`focus` when the dialog closes, just before the promise settles. A page abort settles
the promise at once but leaves the dialog open until it is dismissed; meanwhile new
requests fail immediately.
"""

from __future__ import annotations

import asyncio
import inspect
from typing import Any, Callable, Protocol


class PasskeyStore(Protocol):
    """Where passkeys are kept between launches (e.g. an identity's secret file)."""

    def load(self) -> list[dict[str, Any]]: ...

    def save(self, record: dict[str, Any], op: str) -> None:
        """Persist `record` before returning. `op` is "create" (full record with
        `privateKey`) or "assert" (counter / last use update, no private key)."""

    def remove(self, credential_id: str) -> None: ...


class MemoryPasskeyStore:
    """In-memory store (tests, single run)."""

    def __init__(self, records: list[dict[str, Any]] | None = None) -> None:
        self.records: dict[str, dict[str, Any]] = {r["credentialId"]: dict(r) for r in records or []}

    def load(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.records.values()]

    def save(self, record: dict[str, Any], op: str) -> None:
        merged = dict(self.records.get(record["credentialId"], {}))
        merged.update(record)
        self.records[record["credentialId"]] = merged

    def remove(self, credential_id: str) -> None:
        self.records.pop(credential_id, None)



class Passkeys:
    """Controller bound to one BrowserContext (sync Playwright)."""

    def __init__(self, context: Any, *, store: PasskeyStore | None = None, allow_create: bool = False,
                 intercept: bool = False, ack_timeout_ms: int = 5000, timing: str = "human") -> None:
        if timing not in ("human", "fast"):
            raise ValueError("timing must be 'human' or 'fast'")
        self._context = context
        self._store = store
        self._config = {"allowCreate": allow_create, "intercept": intercept, "persist": store is not None,
                        "ackTimeoutMs": ack_timeout_ms, "timing": timing}
        self._handlers: dict[str, list[Callable[[dict[str, Any]], None]]] = {
            "request": [], "ended": [], "persist": [], "dialogClosed": []}
        self._created: dict[str, str] = {}
        self._session: Any = None
        self._page: Any = None
        self.info: dict[str, Any] = {}
        self.rejected: list[dict[str, Any]] = []
        self._bind()
        if store is not None:
            records = store.load()
            if records:
                result = self.add(records)
                self.rejected = result.get("rejected", [])

    # -- session ---------------------------------------------------------------
    def _bind(self) -> None:
        pages = [p for p in self._context.pages if not p.is_closed()]
        self._page = pages[0] if pages else self._context.new_page()
        self._session = self._context.new_cdp_session(self._page)
        self._session.on("Kuromium.passkeyRequest", self._on_request)
        self._session.on("Kuromium.passkeyPersist", self._on_persist)
        self._session.on("Kuromium.passkeyRequestEnded", self._on_ended)
        self._session.on("Kuromium.passkeyDialogClosed", lambda p: self._emit("dialogClosed", p))
        self._page.once("close", lambda *_: self._rebind())
        self.info = self._session.send("Kuromium.passkeyConfigure", dict(self._config))

    def _rebind(self) -> None:
        if any(not p.is_closed() for p in self._context.pages):
            self._bind()

    def _send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._session.send(method, params or {})

    # -- events ----------------------------------------------------------------
    def on(self, event: str, handler: Callable[[dict[str, Any]], None]) -> None:
        """`request` (every simulated Windows Hello dialog, with the RP's `options`),
        `ended` (the promise settled; `dialogOpen` when the page aborted while the dialog
        was up), `dialogClosed` (such a dialog was dismissed), `persist`."""
        self._handlers[event].append(handler)

    def _emit(self, event: str, params: dict[str, Any]) -> None:
        for h in list(self._handlers[event]):
            h(params)

    def _on_request(self, params: dict[str, Any]) -> None:
        self._emit("request", params)

    def _on_persist(self, params: dict[str, Any]) -> None:
        ok = True
        try:
            if self._store is not None:
                self._store.save(params["record"], params["op"])
                if params["op"] == "create":
                    self._created[params["requestId"]] = params["record"]["credentialId"]
        except Exception:  # noqa: BLE001 - a failed save must decline the request
            ok = False
        self._emit("persist", params)
        self._send("Kuromium.passkeyAck", {"requestId": params["requestId"], "ok": ok})

    def _on_ended(self, params: dict[str, Any]) -> None:
        cred = self._created.pop(params["requestId"], None)
        if cred and params.get("outcome") != "success" and self._store is not None:
            # Saved but never delivered to the site: the site does not know it.
            remove = getattr(self._store, "remove", None)
            if remove:
                remove(cred)
        self._emit("ended", params)

    # -- commands --------------------------------------------------------------
    def configure(self, **changes: Any) -> dict[str, Any]:
        keys = {"allow_create": "allowCreate", "intercept": "intercept", "ack_timeout_ms": "ackTimeoutMs",
                "timing": "timing"}
        for k, v in changes.items():
            self._config[keys[k]] = v
        self.info = self._send("Kuromium.passkeyConfigure", dict(self._config))
        return self.info

    def approve(self, request_id: str, credential_id: str | None = None) -> None:
        params = {"requestId": request_id, "action": "approve"}
        if credential_id:
            params["credentialId"] = credential_id
        self._send("Kuromium.passkeyResolve", params)

    def cancel(self, request_id: str) -> None:
        """Cancel a pending request, or dismiss a dialog left open after its request ended."""
        self._send("Kuromium.passkeyResolve", {"requestId": request_id, "action": "cancel"})

    def select_autofill(self, credential_id: str | None = None) -> str:
        """The user picks a passkey from the autofill list of a pending conditional get
        (call after clicking the username field)."""
        params = {"credentialId": credential_id} if credential_id else {}
        return self._send("Kuromium.passkeySelectAutofill", params)["requestId"]

    def list(self, rp_id: str | None = None) -> list[dict[str, Any]]:
        return self._send("Kuromium.passkeyList", {"rpId": rp_id} if rp_id else {})["records"]

    def add(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        return self._send("Kuromium.passkeyAdd", {"records": records})

    def remove(self, credential_ids: list[str]) -> int:
        return self._send("Kuromium.passkeyRemove", {"credentialIds": credential_ids})["removed"]


def attach_passkeys(context: Any, **kwargs: Any) -> Passkeys:
    """Attach a passkey controller to a (sync Playwright) BrowserContext."""
    return Passkeys(context, **kwargs)


async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class AsyncPasskeys:
    """Async counterpart of `Passkeys` (async Playwright). Store methods may be sync or async."""

    def __init__(self, context: Any, *, store: Any = None, allow_create: bool = False,
                 intercept: bool = False, ack_timeout_ms: int = 5000, timing: str = "human") -> None:
        if timing not in ("human", "fast"):
            raise ValueError("timing must be 'human' or 'fast'")
        self._context = context
        self._store = store
        self._config = {"allowCreate": allow_create, "intercept": intercept, "persist": store is not None,
                        "ackTimeoutMs": ack_timeout_ms, "timing": timing}
        self._handlers: dict[str, list[Callable[[dict[str, Any]], Any]]] = {
            "request": [], "ended": [], "persist": [], "dialogClosed": []}
        self._created: dict[str, str] = {}
        self._tasks: set[asyncio.Task] = set()
        self._session: Any = None
        self.info: dict[str, Any] = {}
        self.rejected: list[dict[str, Any]] = []

    @classmethod
    async def attach(cls, context: Any, **kwargs: Any) -> AsyncPasskeys:
        pk = cls(context, **kwargs)
        await pk._bind()
        if pk._store is not None:
            records = await _maybe_await(pk._store.load())
            if records:
                pk.rejected = (await pk.add(records)).get("rejected", [])
        return pk

    def _spawn(self, coro: Any) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _bind(self) -> None:
        pages = [p for p in self._context.pages if not p.is_closed()]
        page = pages[0] if pages else await self._context.new_page()
        self._session = await self._context.new_cdp_session(page)
        self._session.on("Kuromium.passkeyRequest", lambda p: self._emit("request", p))
        self._session.on("Kuromium.passkeyPersist", lambda p: self._spawn(self._on_persist(p)))
        self._session.on("Kuromium.passkeyRequestEnded", lambda p: self._spawn(self._on_ended(p)))
        self._session.on("Kuromium.passkeyDialogClosed", lambda p: self._emit("dialogClosed", p))
        page.once("close", lambda *_: self._spawn(self._rebind()))
        self.info = await self._session.send("Kuromium.passkeyConfigure", dict(self._config))

    async def _rebind(self) -> None:
        if any(not p.is_closed() for p in self._context.pages):
            await self._bind()

    async def _send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self._session.send(method, params or {})

    def on(self, event: str, handler: Callable[[dict[str, Any]], Any]) -> None:
        """Same events as `Passkeys.on`; handlers may be sync or async."""
        self._handlers[event].append(handler)

    def _emit(self, event: str, params: dict[str, Any]) -> None:
        for h in list(self._handlers[event]):
            result = h(params)
            if inspect.isawaitable(result):
                self._spawn(result)

    async def _on_persist(self, params: dict[str, Any]) -> None:
        ok = True
        try:
            if self._store is not None:
                await _maybe_await(self._store.save(params["record"], params["op"]))
                if params["op"] == "create":
                    self._created[params["requestId"]] = params["record"]["credentialId"]
        except Exception:  # noqa: BLE001 - a failed save must decline the request
            ok = False
        self._emit("persist", params)
        await self._send("Kuromium.passkeyAck", {"requestId": params["requestId"], "ok": ok})

    async def _on_ended(self, params: dict[str, Any]) -> None:
        cred = self._created.pop(params["requestId"], None)
        if cred and params.get("outcome") != "success" and self._store is not None:
            remove = getattr(self._store, "remove", None)
            if remove:
                await _maybe_await(remove(cred))
        self._emit("ended", params)

    async def configure(self, **changes: Any) -> dict[str, Any]:
        keys = {"allow_create": "allowCreate", "intercept": "intercept", "ack_timeout_ms": "ackTimeoutMs",
                "timing": "timing"}
        for k, v in changes.items():
            self._config[keys[k]] = v
        self.info = await self._send("Kuromium.passkeyConfigure", dict(self._config))
        return self.info

    async def approve(self, request_id: str, credential_id: str | None = None) -> None:
        params = {"requestId": request_id, "action": "approve"}
        if credential_id:
            params["credentialId"] = credential_id
        await self._send("Kuromium.passkeyResolve", params)

    async def cancel(self, request_id: str) -> None:
        """Cancel a pending request, or dismiss a dialog left open after its request ended."""
        await self._send("Kuromium.passkeyResolve", {"requestId": request_id, "action": "cancel"})

    async def select_autofill(self, credential_id: str | None = None) -> str:
        params = {"credentialId": credential_id} if credential_id else {}
        return (await self._send("Kuromium.passkeySelectAutofill", params))["requestId"]

    async def list(self, rp_id: str | None = None) -> list[dict[str, Any]]:
        return (await self._send("Kuromium.passkeyList", {"rpId": rp_id} if rp_id else {}))["records"]

    async def add(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        return await self._send("Kuromium.passkeyAdd", {"records": records})

    async def remove(self, credential_ids: list[str]) -> int:
        return (await self._send("Kuromium.passkeyRemove", {"credentialIds": credential_ids}))["removed"]


async def attach_passkeys_async(context: Any, **kwargs: Any) -> AsyncPasskeys:
    """Attach a passkey controller to an async Playwright BrowserContext."""
    return await AsyncPasskeys.attach(context, **kwargs)
