"""HTTP request correlation and Prometheus instrumentation middleware."""

import logging
import time
import uuid

from starlette.types import ASGIApp, Receive, Scope, Send

from llm_gateway.observability.metrics import (
    GatewayMetrics,
)
from llm_gateway.observability.metrics import (
    metrics as default_metrics,
)

logger = logging.getLogger("llm_gateway.access")


class RequestContextMiddleware:
    """Correlate HTTP requests and record HTTP metrics."""

    def __init__(
        self,
        app: ASGIApp,
        gateway_metrics: GatewayMetrics | None = None,
    ) -> None:
        self.app = app
        self.metrics = gateway_metrics or default_metrics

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

        path = scope["path"]
        method = scope["method"]
        is_metrics_request = path == "/metrics"

        started_at = time.perf_counter()
        status_code = 500

        if not is_metrics_request:
            self.metrics.http_requests_in_progress.labels(
                method=method,
            ).inc()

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
                    "method": method,
                    "path": path,
                    "status_code": 500,
                },
            )
            raise

        finally:
            duration_seconds = max(
                0.0,
                time.perf_counter() - started_at,
            )
            duration_ms = int(duration_seconds * 1000)

            if not is_metrics_request:
                route_object = scope.get("route")
                route = getattr(
                    route_object,
                    "path",
                    "unmatched",
                )

                self.metrics.http_requests_total.labels(
                    method=method,
                    route=route,
                    status_code=str(status_code),
                ).inc()

                self.metrics.http_request_duration_seconds.labels(
                    method=method,
                    route=route,
                ).observe(duration_seconds)

                self.metrics.http_requests_in_progress.labels(
                    method=method,
                ).dec()

            logger.info(
                "HTTP request completed",
                extra={
                    "event": "http_request_completed",
                    "request_id": request_id,
                    "method": method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
