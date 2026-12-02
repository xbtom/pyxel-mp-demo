"""Cross-platform WebSocket networking for Pyxel Web (Pyodide) and desktop."""

from __future__ import annotations

import json
import logging
import queue
import sys
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from js import WebSocket as BrowserWebSocket  # type: ignore


logger = logging.getLogger(__name__)


class _Proxy(Protocol):
    def destroy(self) -> None: ...


@dataclass
class RemotePlayer:
    id: str
    color: int
    x: float
    y: float
    target_x: float
    target_y: float
    vx: float = 0.0
    vy: float = 0.0
    facing: int = 1
    on_ground: bool = True


def resolve_ws_url(default_room: str = "lobby") -> str:
    """Resolve the WebSocket endpoint URL for the current runtime environment."""
    if sys.platform == "emscripten":
        from js import URLSearchParams, window  # type: ignore

        params = URLSearchParams.new(window.location.search)
        explicit_ws = params.get("ws")
        if explicit_ws:
            return str(explicit_ws)

        room = params.get("room") or default_room
        proto = "wss:" if str(window.location.protocol) == "https:" else "ws:"
        host = str(window.location.host)
        return f"{proto}//{host}/ws?room={room}"

    return f"ws://127.0.0.1:8787/ws?room={default_room}"


class MultiplayerClient:
    """Manages WebSocket connection, incoming state events, and reconnects."""

    def __init__(self, ws_url: str | None = None) -> None:
        self.ws_url = ws_url or resolve_ws_url()
        self.status = "CONNECTING"
        self.player_id: str | None = None
        self.player_color: int = 8
        self.room: str = "lobby"
        self.latency_ms: int | None = None
        self.remote_players: dict[str, RemotePlayer] = {}
        self.spawn_pos: tuple[float, float] | None = None

        self._incoming: queue.SimpleQueue[dict] = queue.SimpleQueue()
        self._last_sent_at = 0.0
        self._last_ping_at = 0.0
        self._reconnect_at = 0.0
        self._reconnect_delay = 1.0
        self._last_payload: tuple[float, float, float, float, int, bool] | None = None

        # Browser WebSocket fields
        self._ws: BrowserWebSocket | None = None
        self._proxies: list[_Proxy] = []
        self._rtc_manager: Any = None
        self._rtc_proxies: list[_Proxy] = []
        self._rtc_enabled = False
        self._rtc_peers: set[str] = set()
        self._rtc_connected: set[str] = set()

        # Desktop WebSocket fields
        self._desktop_outgoing: queue.SimpleQueue[str] | None = None
        self._desktop_stop = False

        self.connect()

    def connect(self) -> None:
        self.status = "CONNECTING"
        if sys.platform == "emscripten":
            self._connect_emscripten()
        else:
            self._connect_desktop()

    def _connect_emscripten(self) -> None:
        from js import WebSocket, window  # type: ignore
        from pyodide.ffi import create_proxy  # type: ignore

        self._setup_rtc_bridge(window, create_proxy)

        for proxy in self._proxies:
            proxy.destroy()
        self._proxies.clear()

        ws = WebSocket.new(self.ws_url)

        def on_open(_event) -> None:
            self.status = "ONLINE"
            self._reconnect_delay = 1.0
            self._last_ping_at = time.monotonic()
            self._send_raw(json.dumps({"type": "ping", "t": time.time()}))
            if self._rtc_enabled:
                self._send_raw(json.dumps({"type": "peer-ready"}))

        def on_message(event) -> None:
            try:
                msg = json.loads(str(event.data))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return
            if isinstance(msg, dict):
                self._incoming.put(msg)

        def on_close(_event) -> None:
            self.status = "OFFLINE"
            self._ws = None
            self._schedule_reconnect()

        def on_error(_event) -> None:
            self.status = "OFFLINE"
            self._schedule_reconnect()

        p_open = create_proxy(on_open)
        p_msg = create_proxy(on_message)
        p_close = create_proxy(on_close)
        p_err = create_proxy(on_error)
        self._proxies.extend([p_open, p_msg, p_close, p_err])

        ws.onopen = p_open
        ws.onmessage = p_msg
        ws.onclose = p_close
        ws.onerror = p_err
        self._ws = ws

    def _setup_rtc_bridge(self, window: Any, create_proxy: Any) -> None:
        if self._rtc_manager is not None:
            return

        try:
            manager = window.pyxelRtc
            if not bool(manager.supported):
                return

            def on_signal(peer_id: str, raw_signal: str) -> None:
                try:
                    signal = json.loads(raw_signal)
                except json.JSONDecodeError:
                    return
                self._send_raw(
                    json.dumps({"type": "signal", "to": peer_id, "signal": signal})
                )

            def on_data(_peer_id: str, raw_message: str) -> None:
                try:
                    msg = json.loads(raw_message)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return
                if isinstance(msg, dict):
                    self._incoming.put(msg)

            def on_state(peer_id: str, state: str) -> None:
                if state == "connected":
                    self._rtc_connected.add(peer_id)
                else:
                    self._rtc_connected.discard(peer_id)

            callbacks = [
                create_proxy(on_signal),
                create_proxy(on_data),
                create_proxy(on_state),
            ]
            manager.setCallbacks(*callbacks)
            self._rtc_manager = manager
            self._rtc_proxies = callbacks
            self._rtc_enabled = True
        except Exception as exc:
            logger.warning("WebRTC unavailable; using WebSocket relay: %s", exc)

    def _start_rtc_peer(self, peer_id: str) -> None:
        if (
            not self._rtc_enabled
            or not self.player_id
            or not peer_id
            or peer_id == self.player_id
        ):
            return
        self._rtc_peers.add(peer_id)
        self._rtc_manager.startPeer(peer_id, self.player_id < peer_id)

    def _clear_rtc_peers(self) -> None:
        self._rtc_peers.clear()
        self._rtc_connected.clear()
        if self._rtc_manager is not None:
            self._rtc_manager.close()

    def _use_rtc(self) -> bool:
        remote_ids = set(self.remote_players)
        return (
            self._rtc_enabled
            and bool(remote_ids)
            and remote_ids == self._rtc_peers
            and remote_ids <= self._rtc_connected
        )

    @property
    def using_p2p(self) -> bool:
        return self._use_rtc()

    def _connect_desktop(self) -> None:
        import asyncio
        import threading

        try:
            import websockets
        except ImportError:
            self.status = "LOCAL ONLY"
            return

        outgoing: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._desktop_outgoing = outgoing
        self._desktop_stop = False

        async def runner() -> None:
            try:
                async with websockets.connect(self.ws_url) as ws:
                    self.status = "ONLINE"
                    self._reconnect_delay = 1.0

                    async def reader() -> None:
                        async for raw in ws:
                            try:
                                msg = json.loads(raw)
                            except (json.JSONDecodeError, UnicodeDecodeError):
                                continue
                            if isinstance(msg, dict):
                                self._incoming.put(msg)

                    async def writer() -> None:
                        while not self._desktop_stop:
                            try:
                                text = outgoing.get_nowait()
                            except queue.Empty:
                                await asyncio.sleep(0.015)
                                continue
                            await ws.send(text)

                    tasks = {
                        asyncio.create_task(reader()),
                        asyncio.create_task(writer()),
                    }
                    done, pending = await asyncio.wait(
                        tasks, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for task in done:
                        task.result()
            except (
                OSError,
                TimeoutError,
                websockets.exceptions.WebSocketException,
            ) as exc:
                logger.warning("Multiplayer WebSocket disconnected: %s", exc)
            finally:
                self.status = "OFFLINE"
                self._schedule_reconnect()

        thread = threading.Thread(target=lambda: asyncio.run(runner()), daemon=True)
        thread.start()

    def _schedule_reconnect(self) -> None:
        now = time.monotonic()
        if self._reconnect_at <= now:
            self._reconnect_at = now + self._reconnect_delay
            self._reconnect_delay = min(5.0, self._reconnect_delay * 1.5)

    def _is_open(self) -> bool:
        if sys.platform == "emscripten":
            return self._ws is not None and int(self._ws.readyState) == 1
        return self.status == "ONLINE" and self._desktop_outgoing is not None

    def _send_raw(self, payload: str) -> None:
        if sys.platform == "emscripten":
            if self._ws is not None and int(self._ws.readyState) == 1:
                self._ws.send(payload)
        elif self._desktop_outgoing is not None and self.status == "ONLINE":
            self._desktop_outgoing.put(payload)

    def poll(self) -> None:
        """Process incoming messages, reconnects, and remote player interpolation."""
        now = time.monotonic()
        if (
            self.status == "OFFLINE"
            and self._reconnect_at > 0
            and now >= self._reconnect_at
        ):
            self._reconnect_at = 0.0
            self.connect()

        while True:
            try:
                msg = self._incoming.get_nowait()
            except queue.Empty:
                break
            self._handle_message(msg)

        if self._is_open() and now - self._last_ping_at >= 3.0:
            self._last_ping_at = now
            self._send_raw(json.dumps({"type": "ping", "t": time.time()}))

        for player in self.remote_players.values():
            dx = player.target_x - player.x
            dy = player.target_y - player.y
            if abs(dx) > 40 or abs(dy) > 40:
                player.x = player.target_x
                player.y = player.target_y
            else:
                player.x += dx * 0.35
                player.y += dy * 0.35

    def _handle_message(self, msg: dict) -> None:
        msg_type = msg.get("type")
        if msg_type == "welcome":
            if self.player_id is not None:
                self._clear_rtc_peers()
            self.player_id = str(msg.get("id", "P?"))
            self.player_color = int(msg.get("color", 8))
            self.room = str(msg.get("room", "lobby"))
            self.spawn_pos = (float(msg.get("x", 124.0)), float(msg.get("y", 118.0)))
            self.remote_players.clear()
            players = msg.get("players", {})
            if isinstance(players, dict):
                for pid, pdata in players.items():
                    if pid != self.player_id and isinstance(pdata, dict):
                        self._upsert_remote(pid, pdata, snap=True)
        elif msg_type == "peer-list":
            peers = msg.get("peers", [])
            if isinstance(peers, list):
                for peer_id in peers:
                    if isinstance(peer_id, str):
                        self._start_rtc_peer(peer_id)
        elif msg_type == "peer-ready":
            peer_id = msg.get("id")
            if isinstance(peer_id, str):
                self._start_rtc_peer(peer_id)
        elif msg_type == "signal":
            peer_id = msg.get("from")
            signal = msg.get("signal")
            if (
                self._rtc_enabled
                and isinstance(peer_id, str)
                and isinstance(signal, dict)
            ):
                self._start_rtc_peer(peer_id)
                try:
                    self._rtc_manager.handleSignal(peer_id, json.dumps(signal))
                except Exception as exc:
                    logger.warning("WebRTC signal dispatch failed: %s", exc)
        elif msg_type in ("join", "state"):
            pdata = msg.get("player")
            if isinstance(pdata, dict):
                pid = str(pdata.get("id", ""))
                if pid and pid != self.player_id:
                    self._upsert_remote(pid, pdata, snap=(msg_type == "join"))
        elif msg_type == "leave":
            pid = str(msg.get("id", ""))
            self.remote_players.pop(pid, None)
            self._rtc_peers.discard(pid)
            self._rtc_connected.discard(pid)
            if self._rtc_manager is not None:
                self._rtc_manager.removePeer(pid)
        elif msg_type == "pong":
            sent_t = msg.get("t")
            if isinstance(sent_t, (int, float)):
                rtt = max(0, int((time.time() - float(sent_t)) * 1000))
                self.latency_ms = rtt

    def _upsert_remote(self, pid: str, pdata: dict, snap: bool) -> None:
        tx = float(pdata.get("x", 124.0))
        ty = float(pdata.get("y", 118.0))
        vx = float(pdata.get("vx", 0.0))
        vy = float(pdata.get("vy", 0.0))
        facing = 1 if int(pdata.get("facing", 1)) >= 0 else -1
        on_ground = bool(pdata.get("onGround", True))
        color = int(pdata.get("color", 11))

        existing = self.remote_players.get(pid)
        if existing is None or snap:
            self.remote_players[pid] = RemotePlayer(
                id=pid,
                color=color,
                x=tx,
                y=ty,
                target_x=tx,
                target_y=ty,
                vx=vx,
                vy=vy,
                facing=facing,
                on_ground=on_ground,
            )
        else:
            existing.color = color
            existing.target_x = tx
            existing.target_y = ty
            existing.vx = vx
            existing.vy = vy
            existing.facing = facing
            existing.on_ground = on_ground

    def send_state(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        facing: int,
        on_ground: bool,
        force: bool = False,
    ) -> None:
        use_rtc = self._use_rtc()
        if not use_rtc and not self._is_open():
            return

        rounded = (
            round(x, 2),
            round(y, 2),
            round(vx, 2),
            round(vy, 2),
            facing,
            on_ground,
        )
        now = time.monotonic()
        changed = rounded != self._last_payload
        if not force:
            if not changed and now - self._last_sent_at < 0.5:
                return
            if changed and now - self._last_sent_at < 0.033:
                return

        self._last_payload = rounded
        self._last_sent_at = now
        if use_rtc:
            payload = json.dumps(
                {
                    "type": "state",
                    "player": {
                        "id": self.player_id,
                        "color": self.player_color,
                        "x": rounded[0],
                        "y": rounded[1],
                        "vx": rounded[2],
                        "vy": rounded[3],
                        "facing": facing,
                        "onGround": on_ground,
                    },
                }
            )
            relay_payload = json.dumps(
                {
                    "type": "state",
                    "x": rounded[0],
                    "y": rounded[1],
                    "vx": rounded[2],
                    "vy": rounded[3],
                    "facing": facing,
                    "onGround": on_ground,
                }
            )
            for peer_id in self._rtc_peers:
                if not bool(self._rtc_manager.send(peer_id, payload)):
                    self._send_raw(relay_payload)
                    break
        else:
            self._send_raw(
                json.dumps(
                    {
                        "type": "state",
                        "x": rounded[0],
                        "y": rounded[1],
                        "vx": rounded[2],
                        "vy": rounded[3],
                        "facing": facing,
                        "onGround": on_ground,
                    }
                )
            )
