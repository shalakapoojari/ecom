"""Account views with 2-step Email OTP verification and persistent sessions."""

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.http import url_has_allowed_host_and_scheme
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from apps.accounts.forms import LoginForm, OTPVerifyForm, RegisterForm
from apps.accounts.models import LoginOTP, User
from apps.accounts.services import issue_login_otp, verify_login_otp
from apps.notifications.services import send_otp_email
from apps.notifications.services import send_password_reset_email, verify_unsubscribe_token
from apps.cart.services import merge_guest_cart_into_user
from apps.core.ratelimit import rate_limit, rate_limit_identifier

PERSISTENT_SESSION_SECONDS = 60 * 60 * 24 * 30  # 30 days


def _complete_login(request, user: User, next_url: str = "", pre_login_session_key: str | None = None):
    """Log user in with a persistent 30-day session."""
    login(request, user)
    merge_guest_cart_into_user(user, pre_login_session_key)
    request.session.set_expiry(60 * 60 * 8 if user.is_dashboard_authorized else PERSISTENT_SESSION_SECONDS)
    messages.success(request, f"Welcome back, {user.first_name or user.username}.")
    if next_url and url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    if user.is_dashboard_authorized:
        return redirect("dashboard:overview")
    return redirect("storefront:home")


@rate_limit("login", 8, 900)
def login_view(request):
    if request.user.is_authenticated:
        if request.user.is_dashboard_authorized:
            return redirect("dashboard:overview")
        return redirect("storefront:home")

    form = LoginForm(request.POST or None)
    identifier = request.POST.get("username_or_email", "") if request.method == "POST" else ""
    if request.method == "POST" and rate_limit_identifier("login", identifier, 5, 900):
        messages.error(request, "Too many attempts. Please wait before trying again.")
        return render(request, "accounts/login.html", {"form": form})
    candidate_next = request.GET.get("next") or request.POST.get("next") or ""
    next_url = candidate_next if url_has_allowed_host_and_scheme(
        candidate_next, {request.get_host()}, require_https=request.is_secure()
    ) else ""

    if request.method == "POST" and form.is_valid():
        user = form.cleaned_data["user"]
        otp_obj, raw_code = issue_login_otp(user)
        send_otp_email(user, raw_code)
        request.session["pending_otp_user_id"] = user.id
        request.session["pending_otp_id"] = otp_obj.id
        request.session["pending_otp_next"] = next_url
        request.session["pending_otp_session_key"] = request.session.session_key
        messages.info(request, f"A 6-digit verification code has been sent to {user.email}.")
        return redirect("accounts:verify_otp")

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@rate_limit("otp-verify", 8, 900)
def verify_otp_view(request):
    if request.user.is_authenticated:
        return redirect("storefront:home")

    user_id = request.session.get("pending_otp_user_id")
    otp_id = request.session.get("pending_otp_id")
    next_url = request.session.get("pending_otp_next", "")
    pre_login_session_key = request.session.get("pending_otp_session_key")
    is_registration = request.session.get("pending_otp_purpose") == "registration"

    if not user_id or not otp_id:
        messages.warning(request, "Please sign in to receive a verification code.")
        return redirect("accounts:login")
    if request.method == "POST" and rate_limit_identifier("otp-verify", str(user_id), 5, 900):
        messages.error(request, "Too many verification attempts. Please request a new code later.")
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
            if not user.email_verified:
                user.email_verified = True
                user.save(update_fields=["email_verified"])
            for key in ("pending_otp_user_id", "pending_otp_id", "pending_otp_next", "pending_otp_session_key", "pending_otp_purpose"):
                request.session.pop(key, None)
            if is_registration:
                return _complete_login(request, user, "", pre_login_session_key)
            return _complete_login(request, user, next_url, pre_login_session_key)
        messages.error(request, msg)

    return render(
        request,
        "accounts/verify_otp.html",
        {"form": form, "masked_email": user.email},
    )


@require_POST
@rate_limit("otp-resend-hour", 5, 3600)
@rate_limit("otp-resend-cooldown", 1, 60)
def resend_otp_view(request):
    user_id = request.session.get("pending_otp_user_id")
    user = User.objects.filter(pk=user_id, is_active=True).first() if user_id else None
    if not user:
        messages.error(request, "Please sign in first.")
        return redirect("accounts:login")
    if rate_limit_identifier("otp-resend", str(user.pk), 3, 900):
        messages.error(request, "Too many code requests. Please wait before trying again.")
        return redirect("accounts:verify_otp")

    otp_obj, raw_code = issue_login_otp(user)
    send_otp_email(user, raw_code)
    request.session["pending_otp_id"] = otp_obj.id
    messages.success(request, f"A fresh verification code has been sent to {user.email}.")
    return redirect("accounts:verify_otp")


@rate_limit("register", 5, 3600)
def register_view(request):
    if request.user.is_authenticated:
        return redirect("storefront:home")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        otp_obj, raw_code = issue_login_otp(user)
        send_otp_email(user, raw_code, purpose="Email Verification")
        request.session["pending_otp_user_id"] = user.id
        request.session["pending_otp_id"] = otp_obj.id
        request.session["pending_otp_purpose"] = "registration"
        request.session["pending_otp_session_key"] = request.session.session_key
        messages.success(request, "Check your email for a code to verify your account.")
        return redirect("accounts:verify_otp")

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


def unsubscribe_view(request, token):
    """Confirm and apply an email unsubscribe request."""
    user_id = verify_unsubscribe_token(token)
    user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
    if request.method == "POST" and user:
        user.email_opt_in = False
        user.save(update_fields=["email_opt_in"])
        messages.success(request, "You have been unsubscribed from marketing emails.")
        return redirect("storefront:home")
    return render(request, "accounts/unsubscribe_confirm.html", {"valid_token": bool(user), "token": token})


@rate_limit("password-reset", 5, 900)
def password_reset_request(request):
    """Request reset mail without revealing whether an account exists."""
    email = (request.POST.get("email") or "").strip().casefold()
    if request.method == "POST":
        if rate_limit_identifier("password-reset", email, 5, 900):
            messages.error(request, "Too many requests. Please try again later.")
            return render(request, "accounts/password_reset_form.html")
        users = get_user_model().objects.filter(email__iexact=email, is_active=True)
        for user in users:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = request.build_absolute_uri(reverse("accounts:password_reset_confirm", args=[uid, token]))
            send_password_reset_email(user, reset_url)
        messages.success(request, "If an account matches that address, a reset link has been sent.")
        return redirect("accounts:password_reset_done")
    return render(request, "accounts/password_reset_form.html")
