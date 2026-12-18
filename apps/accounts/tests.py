from datetime import timedelta
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import LoginOTP, User
from apps.accounts.services import issue_login_otp, verify_login_otp


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class LoginOTPTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="ananya",
            email="ananya@example.com",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
        )

    def test_two_step_otp_login_and_persistent_session(self):
        # Step 1: Submit credentials -> sends OTP, does NOT authenticate yet
        resp = self.client.post(
            reverse("accounts:login"),
            {"username_or_email": "ananya@example.com", "password": "StrongPassword123!"},
        )
        self.assertRedirects(resp, reverse("accounts:verify_otp"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(len(mail.outbox), 1)

        # Extract 6-digit OTP from email body
        import re

        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        otp_code = match.group(1)

        # Wrong OTP fails
        bad_resp = self.client.post(reverse("accounts:verify_otp"), {"otp_code": "000000"})
        self.assertEqual(bad_resp.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

        # Correct OTP logs in with 30-day persistent session
        good_resp = self.client.post(reverse("accounts:verify_otp"), {"otp_code": otp_code})
        self.assertEqual(good_resp.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.session.get_expiry_age(), 60 * 60 * 24 * 30)

    def test_expired_otp_rejected(self):
        otp_obj, raw = issue_login_otp(self.user)
        otp_obj.expires_at = timezone.now() - timedelta(minutes=1)
        otp_obj.save(update_fields=["expires_at"])
        ok, msg = verify_login_otp(otp_obj, raw)
        self.assertFalse(ok)
        self.assertIn("expired", msg.lower())
