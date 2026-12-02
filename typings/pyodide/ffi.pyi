from collections.abc import Callable
from typing import Any, Protocol

class JsProxy(Protocol):
    def destroy(self) -> None: ...

def create_proxy(callback: Callable[..., Any]) -> JsProxy: ...
