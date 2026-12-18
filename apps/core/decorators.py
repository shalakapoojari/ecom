"""Access control decorators and mixins for the owner dashboard."""

from functools import wraps
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.shortcuts import redirect


def is_dashboard_user(user) -> bool:
    """Return True if the user is authenticated and has owner/staff privileges."""
    return bool(
        user.is_authenticated
        and (user.is_superuser or getattr(user, "is_dashboard_authorized", False))
    )


def owner_required(view_func):
    """Restrict a function-based view to authenticated owner or staff users."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/accounts/login/?next={request.path}")
        if not is_dashboard_user(request.user):
            messages.error(request, "You do not have permission to access the owner dashboard.")
            return redirect("storefront:home")
        return view_func(request, *args, **kwargs)

    return _wrapped


class OwnerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restrict a class-based view to authenticated owner or staff users."""

    def test_func(self):
        return is_dashboard_user(self.request.user)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(self.request, "You do not have permission to access the owner dashboard.")
            return redirect("storefront:home")
        return super().handle_no_permission()
