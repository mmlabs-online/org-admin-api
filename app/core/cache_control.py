"""Every response carries `Cache-Control: no-transform` (ADM-063).

Behind a proxy that compresses (Cloudflare), a strong `ETag` is weakened to `W/"…"` and
`If-Match` can never match. `no-transform` forbids that. Pure ASGI: only the response start
message is rewritten, bodies are never buffered.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_DEFAULT = "no-store, no-transform"


def ensure_no_transform(values: list[str]) -> str | None:
    """The `Cache-Control` value to send, or `None` when it already has `no-transform`."""
    joined = ", ".join(values)
    directives = [d.strip().lower() for d in joined.split(",") if d.strip()]
    if not directives:
        return _DEFAULT
    if "no-transform" in directives:
        return None
    return f"{joined}, no-transform"


class CacheControlMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                value = ensure_no_transform(out.getlist("cache-control"))
                if value is not None:
                    if "cache-control" in out:
                        del out["cache-control"]
                    out["Cache-Control"] = value
            await send(message)

        await self.app(scope, receive, send_wrapper)
