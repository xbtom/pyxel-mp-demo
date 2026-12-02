from typing import Any

class URLSearchParams:
    @classmethod
    def new(cls, query: str = ...) -> URLSearchParams: ...
    def get(self, name: str) -> str | None: ...

class _Location:
    search: str
    protocol: str
    host: str

class _Window:
    location: _Location

class WebSocket:
    readyState: int
    onopen: Any
    onmessage: Any
    onclose: Any
    onerror: Any

    @classmethod
    def new(cls, url: str) -> WebSocket: ...
    def send(self, payload: str) -> None: ...

window: _Window
