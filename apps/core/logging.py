"""Request-scoped structured logging helpers."""

import contextvars
import json
from datetime import datetime, timezone
from logging import Filter, Formatter

_request_id = contextvars.ContextVar("request_id", default="-")


class RequestIDMiddleware:
    """Attach a validated request ID to request context and response headers."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = request.headers.get("X-Request-ID", "")
        request_id = supplied if supplied and len(supplied) <= 64 and all(c.isalnum() or c in "-_" for c in supplied) else None
        if not request_id:
            from uuid import uuid4

            request_id = uuid4().hex
        request.request_id = request_id
        token = _request_id.set(request_id)
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            return response
        finally:
            _request_id.reset(token)


class RequestIDFilter(Filter):
    def filter(self, record):
        record.request_id = _request_id.get()
        return True


class JSONLogFormatter(Formatter):
    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)
