from datetime import timedelta
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import LoginOTP, User
from apps.accounts.services import issue_login_otp, verify_login_otp
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductVariant
from decimal import Decimal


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
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)

    def test_login_merges_guest_cart_before_session_rotation(self):
        self.client.get(reverse("cart:detail"))
        old_session_key = self.client.session.session_key
        category = Category.objects.create(name="Scarves")
        product = Product.objects.create(name="Silk Scarf", category=category, base_price=Decimal("1000.00"))
        variant = ProductVariant.objects.create(
            product=product, sku="SCARF-01", name="Rose", price=Decimal("1000.00"), stock_quantity=5
        )
        guest_cart = Cart.objects.create(session_key=old_session_key)
        CartItem.objects.create(cart=guest_cart, variant=variant, quantity=2)

        self.client.post(
            reverse("accounts:login"),
            {"username_or_email": self.user.email, "password": "StrongPassword123!"},
        )
        import re

        otp = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        self.client.post(reverse("accounts:verify_otp"), {"otp_code": otp})

        self.assertFalse(Cart.objects.filter(pk=guest_cart.pk).exists())
        self.assertEqual(Cart.objects.get(user=self.user, is_active=True).items.get().quantity, 2)

    def test_expired_otp_rejected(self):
        otp_obj, raw = issue_login_otp(self.user)
        otp_obj.expires_at = timezone.now() - timedelta(minutes=1)
        otp_obj.save(update_fields=["expires_at"])
        ok, msg = verify_login_otp(otp_obj, raw)
        self.assertFalse(ok)
        self.assertIn("expired", msg.lower())

    def test_external_login_next_is_discarded(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=//evil.example/path",
            {"username_or_email": self.user.email, "password": "StrongPassword123!"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session.get("pending_otp_next"), "")

    def test_registration_requires_email_otp_before_authentication(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newcustomer",
                "email": "newcustomer@example.com",
                "first_name": "New",
                "last_name": "Customer",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )
        self.assertRedirects(response, reverse("accounts:verify_otp"))
        user = User.objects.get(username="newcustomer")
        self.assertFalse(user.email_verified)
        self.assertFalse(user.email_opt_in)
        self.assertNotIn("_auth_user_id", self.client.session)

        import re

        otp = re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)
        self.client.post(reverse("accounts:verify_otp"), {"otp_code": otp})
        user.refresh_from_db()
        self.assertTrue(user.email_verified)
        self.assertIn("_auth_user_id", self.client.session)

    def test_password_reset_is_generic_and_token_is_not_stored(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": self.user.email})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        from apps.notifications.models import NotificationLog
        log = NotificationLog.objects.get(event_type=NotificationLog.EventType.PASSWORD_RESET)
        self.assertEqual(log.body_text, "[OTP redacted]")
        self.assertNotIn("/password-reset/confirm/", log.body_html)
        unknown = self.client.post(reverse("accounts:password_reset"), {"email": "unknown@example.com"})
        self.assertRedirects(unknown, reverse("accounts:password_reset_done"))
