"""A small Chrome DevTools Protocol client and the live view built on it.

LiveView keeps its own connection to the agent's Chrome. It follows whichever tab the agent is
working in, streams that tab with Page.startScreencast, and replays the user's mouse and keyboard
input into it while the agent has handed control over.
"""

import asyncio
import contextlib
import itertools
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import websockets

log = logging.getLogger("tasklink.cdp")

EventHandler = Callable[[dict, str | None], Any]


class CDPError(RuntimeError):
    pass


class CDPConnection:
    def __init__(self) -> None:
        self._ws: Any = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future] = {}
        self._handlers: dict[str, list[EventHandler]] = {}
        self._reader: asyncio.Task | None = None

    async def connect(self, ws_url: str) -> None:
        self._ws = await websockets.connect(ws_url, max_size=64 * 1024 * 1024, ping_interval=None)
        self._reader = asyncio.create_task(self._read_loop())

    def on(self, method: str, handler: EventHandler) -> None:
        self._handlers.setdefault(method, []).append(handler)

    async def send(
        self, method: str, params: dict | None = None, session_id: str | None = None, timeout: float = 10
    ) -> dict:
        if self._ws is None:
            raise CDPError("not connected")
        msg_id = next(self._ids)
        msg: dict[str, Any] = {"id": msg_id, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        fut = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        await self._ws.send(json.dumps(msg))
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(msg_id, None)

    async def _read_loop(self) -> None:
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self._pending.get(msg["id"])
                    if fut and not fut.done():
                        if "error" in msg:
                            fut.set_exception(CDPError(msg["error"].get("message", str(msg["error"]))))
                        else:
                            fut.set_result(msg.get("result", {}))
                    continue
                for handler in self._handlers.get(msg.get("method", ""), []):
                    try:
                        result = handler(msg.get("params", {}), msg.get("sessionId"))
                        if asyncio.iscoroutine(result):
                            asyncio.create_task(result)
                    except Exception:
                        log.exception("CDP event handler failed")
        except websockets.ConnectionClosed:
            pass
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(CDPError("connection closed"))

    async def close(self) -> None:
        if self._reader:
            self._reader.cancel()
        if self._ws is not None:
            with contextlib.suppress(Exception):
                await self._ws.close()


# Finds visible fields a person should fill in themselves. Returns a list of kinds.
SENSITIVE_FIELDS_JS = r"""
(() => {
  const kinds = new Set();
  const visible = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  for (const el of document.querySelectorAll('input')) {
    if (!visible(el) || el.disabled) continue;
    const ac = (el.getAttribute('autocomplete') || '').toLowerCase();
    const hint = [el.name, el.id, el.placeholder, el.getAttribute('aria-label')].join(' ').toLowerCase();
    if (el.type === 'password' || ac.includes('password')) kinds.add('password');
    else if (ac === 'one-time-code' || /\b(otp|one.time|verification code|2fa|passcode)\b/.test(hint)) kinds.add('otp');
    else if (ac.startsWith('cc-') || /card.?number|\bcvv\b|\bcvc\b|security code/.test(hint)) kinds.add('payment');
  }
  return [...kinds];
})()
"""

FrameCallback = Callable[[str, dict], Awaitable[None] | None]


class LiveView:
    def __init__(self, browser_ws_url: str, on_frame: FrameCallback) -> None:
        self._url = browser_ws_url
        self._on_frame = on_frame
        self.cdp = CDPConnection()
        self.target_id: str | None = None
        self.session_id: str | None = None
        self.current_url: str = ""
        self.size = {"width": 1280, "height": 800}
        self._targets: dict[str, dict] = {}
        self._switch_lock = asyncio.Lock()

    async def start(self) -> None:
        await self.cdp.connect(self._url)
        self.cdp.on("Target.targetCreated", self._on_target_event)
        self.cdp.on("Target.targetInfoChanged", self._on_target_event)
        self.cdp.on("Target.targetDestroyed", self._on_target_destroyed)
        self.cdp.on("Page.screencastFrame", self._on_screencast_frame)
        await self.cdp.send("Target.setDiscoverTargets", {"discover": True})
        result = await self.cdp.send("Target.getTargets")
        pages = [t for t in result["targetInfos"] if t["type"] == "page"]
        for t in pages:
            self._targets[t["targetId"]] = t
        if pages:
            await self.follow(pages[-1]["targetId"])

    @staticmethod
    def _interesting(url: str) -> bool:
        return bool(url) and not url.startswith(("about:", "chrome://", "devtools://", "chrome-error://"))

    async def _on_target_event(self, params: dict, _session: str | None) -> None:
        info = params["targetInfo"]
        if info["type"] != "page":
            return
        previous = self._targets.get(info["targetId"], {})
        self._targets[info["targetId"]] = info
        if info["targetId"] == self.target_id:
            self.current_url = info["url"]
            return
        # Follow the tab the agent just navigated (it may open its own tab).
        if self._interesting(info["url"]) and info["url"] != previous.get("url"):
            await self.follow(info["targetId"])

    async def _on_target_destroyed(self, params: dict, _session: str | None) -> None:
        self._targets.pop(params["targetId"], None)
        if params["targetId"] == self.target_id:
            self.target_id = self.session_id = None
            if self._targets:
                await self.follow(next(reversed(self._targets)))

    async def follow(self, target_id: str) -> None:
        async with self._switch_lock:
            if target_id == self.target_id:
                return
            if self.session_id:
                with contextlib.suppress(Exception):
                    await self.cdp.send("Page.stopScreencast", session_id=self.session_id, timeout=2)
                    await self.cdp.send("Target.detachFromTarget", {"sessionId": self.session_id}, timeout=2)
            try:
                res = await self.cdp.send("Target.attachToTarget", {"targetId": target_id, "flatten": True})
            except CDPError:
                return
            self.target_id, self.session_id = target_id, res["sessionId"]
            self.current_url = self._targets.get(target_id, {}).get("url", "")
            sid = self.session_id
            with contextlib.suppress(CDPError):
                await self.cdp.send("Page.enable", session_id=sid)
                metrics = await self.cdp.send("Page.getLayoutMetrics", session_id=sid)
                vp = metrics.get("cssVisualViewport") or metrics.get("layoutViewport", {})
                if vp:
                    self.size = {"width": vp.get("clientWidth", 1280), "height": vp.get("clientHeight", 800)}
                await self.cdp.send(
                    "Page.startScreencast",
                    {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1},
                    session_id=sid,
                )
                # Headless Chrome only sends frames when something changes: push one now.
                shot = await self.cdp.send(
                    "Page.captureScreenshot", {"format": "jpeg", "quality": 60}, session_id=sid
                )
                await self._emit(shot["data"], {})

    async def _on_screencast_frame(self, params: dict, session_id: str | None) -> None:
        with contextlib.suppress(Exception):
            await self.cdp.send(
                "Page.screencastFrameAck",
                {"sessionId": params["sessionId"]},
                session_id=session_id,
                timeout=2,
            )
        if session_id != self.session_id:
            return
        await self._emit(params["data"], params.get("metadata", {}))

    async def _emit(self, data: str, metadata: dict) -> None:
        if metadata.get("deviceWidth"):
            self.size = {"width": metadata["deviceWidth"], "height": metadata["deviceHeight"]}
        result = self._on_frame(data, {**self.size, "url": self.current_url})
        if asyncio.iscoroutine(result):
            await result

    # ---- user input (only used while the agent has handed control to the person) ----

    async def mouse(self, kind: str, x: float, y: float, button: str = "left", click_count: int = 1) -> None:
        if not self.session_id:
            return
        types = {"down": "mousePressed", "up": "mouseReleased", "move": "mouseMoved"}
        params: dict[str, Any] = {"type": types[kind], "x": x, "y": y}
        if kind in ("down", "up"):
            params |= {"button": button, "clickCount": click_count}
        await self.cdp.send("Input.dispatchMouseEvent", params, session_id=self.session_id)

    async def wheel(self, x: float, y: float, dx: float, dy: float) -> None:
        if self.session_id:
            await self.cdp.send(
                "Input.dispatchMouseEvent",
                {"type": "mouseWheel", "x": x, "y": y, "deltaX": dx, "deltaY": dy},
                session_id=self.session_id,
            )

    async def key(
        self, kind: str, key: str, code: str, key_code: int, modifiers: int, text: str = ""
    ) -> None:
        if not self.session_id:
            return
        params: dict[str, Any] = {
            "key": key,
            "code": code,
            "windowsVirtualKeyCode": key_code,
            "modifiers": modifiers,
        }
        if kind == "down":
            params["type"] = "keyDown" if text else "rawKeyDown"
            if text:
                params["text"] = params["unmodifiedText"] = text
        else:
            params["type"] = "keyUp"
        await self.cdp.send("Input.dispatchKeyEvent", params, session_id=self.session_id)

    async def insert_text(self, text: str) -> None:
        if self.session_id:
            await self.cdp.send("Input.insertText", {"text": text}, session_id=self.session_id)

    async def sensitive_fields(self) -> list[str]:
        if not self.session_id:
            return []
        try:
            res = await self.cdp.send(
                "Runtime.evaluate",
                {"expression": SENSITIVE_FIELDS_JS, "returnByValue": True},
                session_id=self.session_id,
                timeout=3,
            )
            return list(res.get("result", {}).get("value") or [])
        except CDPError:
            return []

    async def close(self) -> None:
        await self.cdp.close()
