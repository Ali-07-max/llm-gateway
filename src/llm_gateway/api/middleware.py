"""HTTP request correlation middleware."""

import logging
import time
import uuid

from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("llm_gateway.access")


class RequestContextMiddleware:
    """Generate and propagate a unique ID for every HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        trace_id = uuid.uuid4().hex
        request_id = f"req_{trace_id}"

        scope.setdefault("state", {})["trace_id"] = trace_id
        scope["state"]["request_id"] = request_id

        started_at = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message):
            nonlocal status_code

            if message["type"] == "http.response.start":
                status_code = message["status"]

                headers = list(message.get("headers", []))
                headers.append(
                    (
                        b"x-request-id",
                        request_id.encode("ascii"),
                    )
                )

                message = {
                    **message,
                    "headers": headers,
                }

            await send(message)

        try:
            await self.app(
                scope,
                receive,
                send_with_request_id,
            )

        except Exception:
            logger.exception(
                "HTTP request raised an unhandled exception",
                extra={
                    "event": "request_exception",
                    "request_id": request_id,
                    "method": scope["method"],
                    "path": scope["path"],
                    "status_code": 500,
                },
            )
            raise

        finally:
            duration_ms = max(
                0,
                int((time.perf_counter() - started_at) * 1000),
            )

            logger.info(
                "HTTP request completed",
                extra={
                    "event": "http_request_completed",
                    "request_id": request_id,
                    "method": scope["method"],
                    "path": scope["path"],
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
