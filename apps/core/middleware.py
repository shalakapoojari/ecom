"""Security and operations middleware for Shivani Arts."""

from django.conf import settings
from django.http import HttpResponseForbidden


class SecurityHeadersMiddleware:
    """Adds Permissions-Policy header to all responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(self)",
        )
        return response


class AdminAccessMiddleware:
    """Restrict Django Admin URL to superusers and optional IP allowlist."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.admin_prefix = "/" + (getattr(settings, "ADMIN_URL", "django-admin/").lstrip("/"))

    def __call__(self, request):
        if request.path.startswith(self.admin_prefix):
            allowed_ips = getattr(settings, "ADMIN_ALLOWED_IPS", [])
            if allowed_ips:
                client_ip = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
                if client_ip not in allowed_ips:
                    return HttpResponseForbidden("Access restricted.")
            if request.user.is_authenticated and not request.user.is_superuser:
                return HttpResponseForbidden("Superuser access required.")
        return self.get_response(request)
