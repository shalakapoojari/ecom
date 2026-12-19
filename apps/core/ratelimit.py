"""Pure-Django cache-backed rate limiting and login lockout utilities."""

from functools import wraps
from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import redirect


def get_client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def is_rate_limited(key: str, limit: int, window_seconds: int) -> bool:
    """Increment counter for key and return True if limit exceeded."""
    cache_key = f"rl:{key}"
    count = cache.get(cache_key)
    if count is None:
        cache.set(cache_key, 1, timeout=window_seconds)
        return False
    if count >= limit:
        return True
    try:
        cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, count + 1, timeout=window_seconds)
    return False


def rate_limit(scope: str, limit: int, window_seconds: int, methods: tuple[str, ...] = ("POST",)):
    """Decorator to rate-limit view requests by client IP."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if request.method in methods:
                ip = get_client_ip(request)
                if is_rate_limited(f"{scope}:{ip}", limit, window_seconds):
                    if request.headers.get("Accept") == "application/json":
                        return HttpResponse("Too many requests. Please try again later.", status=429)
                    messages.error(request, "Too many attempts. Please wait a moment and try again.")
                    return redirect(request.path)
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
