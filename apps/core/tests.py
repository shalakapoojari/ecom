from datetime import timedelta
from io import StringIO
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.models import LoginOTP, User
from apps.cart.models import Cart
from apps.notifications.models import NotificationLog
from apps.payments.models import WebhookEvent
from apps.core.logging import RequestIDMiddleware


@override_settings(WEBHOOK_EVENT_RETENTION_DAYS=1, NOTIFICATION_LOG_RETENTION_DAYS=1)
class PurgeStaleDataCommandTests(TestCase):
    def test_dry_run_reports_without_deleting_then_purge_removes_stale_records(self):
        user = User.objects.create_user(
            username="stale-user", email="stale@example.com", password="StrongPassword123!"
        )
        old = timezone.now() - timedelta(days=3)
        otp = LoginOTP.objects.create(user=user, code_hash="hashed", expires_at=old)
        cart = Cart.objects.create(user=None, is_active=False)
        Cart.objects.filter(pk=cart.pk).update(updated_at=timezone.now() - timedelta(days=35))
        webhook = WebhookEvent.objects.create(
            event_id="evt_stale", event_type="payment.failed", payload={}, signature_verified=True
        )
        WebhookEvent.objects.filter(pk=webhook.pk).update(created_at=old)
        notification = NotificationLog.objects.create(
            recipient_email="old@example.com",
            event_type=NotificationLog.EventType.OWNER_ALERT,
            subject="Old alert",
            body_text="Details",
            status=NotificationLog.Status.SENT,
        )
        NotificationLog.objects.filter(pk=notification.pk).update(created_at=old)

        output = StringIO()
        call_command("purge_stale_data", "--dry-run", stdout=output)
        self.assertIn("Would purge", output.getvalue())
        self.assertTrue(LoginOTP.objects.filter(pk=otp.pk).exists())
        self.assertTrue(Cart.objects.filter(pk=cart.pk).exists())
        self.assertTrue(WebhookEvent.objects.filter(pk=webhook.pk).exists())
        self.assertTrue(NotificationLog.objects.filter(pk=notification.pk).exists())

        call_command("purge_stale_data", stdout=StringIO())
        self.assertFalse(LoginOTP.objects.filter(pk=otp.pk).exists())
        self.assertFalse(Cart.objects.filter(pk=cart.pk).exists())
        self.assertFalse(WebhookEvent.objects.filter(pk=webhook.pk).exists())
        self.assertFalse(NotificationLog.objects.filter(pk=notification.pk).exists())


class RequestIDMiddlewareTests(TestCase):
    def test_validates_incoming_request_id_and_returns_it_in_response(self):
        request = RequestFactory().get("/", HTTP_X_REQUEST_ID="req-abc_123")
        middleware = RequestIDMiddleware(lambda request: HttpResponse("ok"))
        response = middleware(request)
        self.assertEqual(response["X-Request-ID"], "req-abc_123")
        self.assertEqual(request.request_id, "req-abc_123")

    def test_replaces_unsafe_request_id(self):
        request = RequestFactory().get("/", HTTP_X_REQUEST_ID="customer@example.com")
        middleware = RequestIDMiddleware(lambda request: HttpResponse("ok"))
        response = middleware(request)
        self.assertNotEqual(response["X-Request-ID"], "customer@example.com")
