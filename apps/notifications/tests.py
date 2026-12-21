from datetime import timedelta
from decimal import Decimal
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from unittest.mock import patch
from apps.accounts.models import User
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductVariant
from apps.notifications.models import NotificationLog
from apps.notifications.services import (
    notify_subscribers_new_product,
    send_abandoned_cart_reminders,
    send_pending_notifications,
)
from apps.notifications.signals import disable_marketing_for_bad_email
from apps.orders.services import create_order_from_cart


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailAutomationTests(TestCase):
    def setUp(self):
        self.user_opt_in = User.objects.create_user(
            username="optedin",
            email="optedin@example.com",
            password="StrongPassword123!",
            email_opt_in=True,
            email_verified=True,
        )
        self.user_opt_out = User.objects.create_user(
            username="optedout",
            email="optedout@example.com",
            password="StrongPassword123!",
            email_opt_in=False,
        )
        self.cat = Category.objects.create(name="Clutches")
        self.product = Product.objects.create(
            name="Royal Velvet Clutch",
            category=self.cat,
            base_price=Decimal("2400.00"),
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="SA-RVC-01",
            name="Burgundy",
            price=Decimal("2400.00"),
            stock_quantity=5,
        )

    def test_order_placement_is_queued_then_sent_by_worker(self):
        cart = Cart.objects.create(user=self.user_opt_in)
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=1)
        with self.captureOnCommitCallbacks(execute=True):
            order = create_order_from_cart(
                cart,
                {
                    "customer_name": "Opted In",
                    "customer_email": "optedin@example.com",
                    "customer_phone": "9876543210",
                    "shipping_address_line_1": "10 Palace Road",
                    "shipping_city": "Jaipur",
                    "shipping_state": "Rajasthan",
                    "shipping_postal_code": "302001",
                },
                user=self.user_opt_in,
            )
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(
            NotificationLog.objects.filter(
                order=order,
                event_type=NotificationLog.EventType.ORDER_PLACED,
                status=NotificationLog.Status.PENDING,
            ).exists()
        )
        self.assertEqual(send_pending_notifications(), (1, 0))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.order_number, mail.outbox[0].subject)

    def test_new_product_email_only_sent_to_opted_in_users(self):
        sent = notify_subscribers_new_product(self.product)
        self.assertEqual(sent, 1)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(send_pending_notifications(), (1, 0))
        self.assertEqual(mail.outbox[0].to, ["optedin@example.com"])

    def test_abandoned_cart_reminder_sent_once(self):
        cart = Cart.objects.create(user=self.user_opt_in)
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=1)
        Cart.objects.filter(pk=cart.pk).update(updated_at=timezone.now() - timedelta(hours=3))

        sent1 = send_abandoned_cart_reminders(hours_threshold=2)
        self.assertEqual(sent1, 1)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(send_pending_notifications(), (1, 0))

        # Running again should not send a duplicate reminder
        sent2 = send_abandoned_cart_reminders(hours_threshold=2)
        self.assertEqual(sent2, 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_failed_delivery_is_requeued_with_backoff_then_dead_lettered(self):
        log = NotificationLog.objects.create(
            recipient_email="optedin@example.com",
            event_type=NotificationLog.EventType.OWNER_ALERT,
            subject="Alert",
            body_text="Details",
            max_retries=1,
        )
        with patch("apps.notifications.services.EmailMultiAlternatives.send", side_effect=OSError("SMTP down")):
            self.assertEqual(send_pending_notifications(), (0, 1))
        log.refresh_from_db()
        self.assertEqual(log.status, NotificationLog.Status.DEAD)
        self.assertEqual(log.retry_count, 1)

    def test_notification_worker_respects_batch_size(self):
        for index in range(3):
            NotificationLog.objects.create(
                recipient_email=f"queued{index}@example.com",
                event_type=NotificationLog.EventType.OWNER_ALERT,
                subject="Alert",
                body_text="Details",
            )
        self.assertEqual(send_pending_notifications(batch_size=2), (2, 0))
        self.assertEqual(NotificationLog.objects.filter(status=NotificationLog.Status.PENDING).count(), 1)

    def test_hard_bounce_disables_marketing_and_flags_address(self):
        self.assertEqual(disable_marketing_for_bad_email("OPTEDIN@example.com"), 1)
        self.user_opt_in.refresh_from_db()
        self.assertFalse(self.user_opt_in.email_opt_in)
        self.assertTrue(self.user_opt_in.email_delivery_blocked)
