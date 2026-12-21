"""Pure-Django cache-backed rate limiting and login lockout utilities."""

from functools import wraps
from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import redirect
from django.conf import settings


def get_client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        values = [value.strip() for value in xff.split(",") if value.strip()]
        trusted_count = max(0, int(getattr(settings, "TRUSTED_PROXY_COUNT", 1)))
        if trusted_count and len(values) >= trusted_count:
            return values[-trusted_count]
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


def rate_limit_identifier(scope: str, identifier: str, limit: int, window_seconds: int) -> bool:
    """Rate limit a normalized account identifier without storing it in cache keys."""
    import hashlib
    digest = hashlib.sha256((identifier or "").strip().casefold().encode()).hexdigest()
    return is_rate_limited(f"{scope}:identifier:{digest}", limit, window_seconds)
