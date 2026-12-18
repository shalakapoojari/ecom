"""Account views with 2-step Email OTP verification and persistent sessions."""

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from apps.accounts.forms import LoginForm, OTPVerifyForm, RegisterForm
from apps.accounts.models import LoginOTP, User
from apps.accounts.services import issue_login_otp, verify_login_otp
from apps.notifications.services import send_otp_email

PERSISTENT_SESSION_SECONDS = 60 * 60 * 24 * 30  # 30 days


def _complete_login(request, user: User, next_url: str = ""):
    """Log user in with a persistent 30-day session."""
    login(request, user)
    request.session.set_expiry(PERSISTENT_SESSION_SECONDS)
    messages.success(request, f"Welcome back, {user.first_name or user.username}.")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    if user.is_dashboard_authorized:
        return redirect("dashboard:overview")
    return redirect("storefront:home")


def login_view(request):
    if request.user.is_authenticated:
        if request.user.is_dashboard_authorized:
            return redirect("dashboard:overview")
        return redirect("storefront:home")

    form = LoginForm(request.POST or None)
    next_url = request.GET.get("next") or request.POST.get("next") or ""

    if request.method == "POST" and form.is_valid():
        user = form.cleaned_data["user"]
        otp_obj, raw_code = issue_login_otp(user)
        send_otp_email(user, raw_code)
        request.session["pending_otp_user_id"] = user.id
        request.session["pending_otp_id"] = otp_obj.id
        request.session["pending_otp_next"] = next_url
        messages.info(request, f"A 6-digit verification code has been sent to {user.email}.")
        return redirect("accounts:verify_otp")

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


def verify_otp_view(request):
    if request.user.is_authenticated:
        return redirect("storefront:home")

    user_id = request.session.get("pending_otp_user_id")
    otp_id = request.session.get("pending_otp_id")
    next_url = request.session.get("pending_otp_next", "")

    if not user_id or not otp_id:
        messages.warning(request, "Please sign in to receive a verification code.")
        return redirect("accounts:login")

    user = User.objects.filter(pk=user_id, is_active=True).first()
    otp_obj = LoginOTP.objects.filter(pk=otp_id, user=user).first() if user else None
    if not user or not otp_obj:
        messages.error(request, "Verification session expired. Please sign in again.")
        return redirect("accounts:login")

    form = OTPVerifyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ok, msg = verify_login_otp(otp_obj, form.cleaned_data["otp_code"])
        if ok:
            for key in ("pending_otp_user_id", "pending_otp_id", "pending_otp_next"):
                request.session.pop(key, None)
            return _complete_login(request, user, next_url)
        messages.error(request, msg)

    return render(
        request,
        "accounts/verify_otp.html",
        {"form": form, "masked_email": user.email},
    )


@require_POST
def resend_otp_view(request):
    user_id = request.session.get("pending_otp_user_id")
    user = User.objects.filter(pk=user_id, is_active=True).first() if user_id else None
    if not user:
        messages.error(request, "Please sign in first.")
        return redirect("accounts:login")

    otp_obj, raw_code = issue_login_otp(user)
    send_otp_email(user, raw_code)
    request.session["pending_otp_id"] = otp_obj.id
    messages.success(request, f"A fresh verification code has been sent to {user.email}.")
    return redirect("accounts:verify_otp")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("storefront:home")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        request.session.set_expiry(PERSISTENT_SESSION_SECONDS)
        messages.success(request, "Your Shivani Arts account has been created.")
        return redirect("storefront:home")

    return render(request, "accounts/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("storefront:home")


@login_required
def profile_view(request):
    if request.method == "POST" and "toggle_email_opt_in" in request.POST:
        request.user.email_opt_in = not request.user.email_opt_in
        request.user.save(update_fields=["email_opt_in"])
        state = "subscribed to" if request.user.email_opt_in else "unsubscribed from"
        messages.success(request, f"You are now {state} new arrival and cart reminder emails.")
        return redirect("accounts:profile")

    orders = request.user.orders.prefetch_related("items").order_by("-created_at")
    return render(request, "accounts/profile.html", {"orders": orders})
