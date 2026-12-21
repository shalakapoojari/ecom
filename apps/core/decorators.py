"""Permission checks for dashboard views."""

from functools import wraps
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def dashboard_permission_required(*permissions):
    """Require any listed Django permission for an authenticated dashboard user."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f"/accounts/login/?next={request.path}")
            if not request.user.email_verified:
                raise PermissionDenied
            if not any(request.user.has_perm(permission) for permission in permissions):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
