"""Structured JSON logging for the LLM Gateway."""

import json
import logging
from datetime import UTC, datetime

STRUCTURED_FIELDS = (
    "event",
    "request_id",
    "method",
    "path",
    "status_code",
    "duration_ms",
    "provider",
    "model",
    "attempt_number",
    "error_code",
)


class JsonLogFormatter(logging.Formatter):
    """Format application logs as structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                UTC,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for field in STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(
            payload,
            default=str,
            separators=(",", ":"),
        )


def configure_logging() -> None:
    """Configure the application logger once."""

    logger = logging.getLogger("llm_gateway")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    already_configured = any(
        getattr(handler, "_llm_gateway_handler", False) for handler in logger.handlers
    )

    if already_configured:
        return

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())

    handler._llm_gateway_handler = True

    logger.addHandler(handler)
