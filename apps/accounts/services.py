"""Secure 6-digit email OTP generation and verification services."""

import secrets
from datetime import timedelta
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import LoginOTP, User


OTP_VALIDITY_MINUTES = 10


def generate_otp_code() -> str:
    """Generate a cryptographically secure 6-digit numeric OTP."""
    return f"{secrets.randbelow(900000) + 100000}"


def issue_login_otp(user: User) -> tuple[LoginOTP, str]:
    """Invalidate previous unused OTPs for user and create a fresh hashed OTP."""
    LoginOTP.objects.filter(user=user, is_used=False).update(is_used=True)
    raw_code = generate_otp_code()
    otp_obj = LoginOTP.objects.create(
        user=user,
        code_hash=make_password(raw_code),
        expires_at=timezone.now() + timedelta(minutes=OTP_VALIDITY_MINUTES),
    )
    return otp_obj, raw_code


def verify_login_otp(otp_obj: LoginOTP, submitted_code: str) -> tuple[bool, str]:
    """Verify a submitted OTP against a LoginOTP record with attempt & expiry checks."""
    with transaction.atomic():
        otp_obj = LoginOTP.objects.select_for_update().get(pk=otp_obj.pk)
        if otp_obj.is_used:
            return False, "This OTP has already been used. Please request a new one."
        if otp_obj.is_expired:
            return False, "This OTP has expired. Please request a new one."
        if otp_obj.attempts >= otp_obj.max_attempts:
            return False, "Too many incorrect attempts. Please request a new OTP."
        otp_obj.attempts += 1
        if check_password(submitted_code.strip(), otp_obj.code_hash):
            otp_obj.is_used = True
            otp_obj.save(update_fields=["attempts", "is_used", "updated_at"])
            return True, "Verified."
        otp_obj.save(update_fields=["attempts", "updated_at"])
        remaining = otp_obj.max_attempts - otp_obj.attempts
        if remaining <= 0:
            return False, "Too many incorrect attempts. Please request a new OTP."
        return False, f"Invalid OTP code. {remaining} attempt(s) remaining."
