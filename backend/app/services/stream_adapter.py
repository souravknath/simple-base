from abc import ABC, abstractmethod

from fastapi import WebSocket

from app.core.config import get_settings
from app.services.ws_proxy import proxy_vnc_websocket

settings = get_settings()


class StreamAdapter(ABC):
    protocol_name: str

    @abstractmethod
    async def proxy(self, client_ws: WebSocket, target_host: str, target_port: int) -> None:
        ...


class NoVNCStreamAdapter(StreamAdapter):
    protocol_name = "novnc"

    async def proxy(self, client_ws: WebSocket, target_host: str, target_port: int) -> None:
        await proxy_vnc_websocket(client_ws, target_host, target_port)


class WebRTCStreamAdapter(StreamAdapter):
    """WebRTC signaling proxy adapter (compatible with Neko / Selkies-GStreamer containers)."""

    protocol_name = "webrtc"

    async def proxy(self, client_ws: WebSocket, target_host: str, target_port: int) -> None:
        await proxy_vnc_websocket(client_ws, target_host, target_port)


def get_stream_adapter() -> StreamAdapter:
    if settings.stream_protocol.lower() == "webrtc":
        return WebRTCStreamAdapter()
    return NoVNCStreamAdapter()
