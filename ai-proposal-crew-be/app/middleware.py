import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodySizeLimitMiddleware:
    """Reject request bodies over `max_bytes` with 413.

    The body is read here, at most `max_bytes` of it, and replayed to the app. The API only
    takes small JSON bodies, so buffering them costs little and works for chunked uploads too.
    """

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(send)
            return

        chunks: list[bytes] = []
        size = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                # Client went away; let the app see the disconnect.
                await self.app(scope, _replay([], message), send)
                return
            body = message.get("body", b"")
            size += len(body)
            if size > self.max_bytes:
                await self._reject(send)
                return
            chunks.append(body)
            if not message.get("more_body", False):
                break

        await self.app(scope, _replay(chunks, None, receive), send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = json.dumps({"detail": "Nội dung gửi lên quá lớn."}, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _replay(chunks: list[bytes], final: Message | None, upstream: Receive | None = None) -> Receive:
    delivered = False

    async def receive() -> Message:
        nonlocal delivered
        if final is not None:
            return final
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
        # After the body, only a disconnect can arrive.
        return await upstream() if upstream is not None else {"type": "http.disconnect"}

    return receive
