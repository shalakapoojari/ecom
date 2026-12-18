import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import patch
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductVariant
from apps.notifications.models import NotificationLog
from apps.orders.models import Order
from apps.orders.services import create_order_from_cart
from apps.payments.models import Payment, WebhookEvent
from apps.payments.services import confirm_payment_success, verify_razorpay_signature


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_123",
    RAZORPAY_KEY_SECRET="test_secret_key",
    RAZORPAY_WEBHOOK_SECRET="test_webhook_secret",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class CheckoutAndPaymentTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Shawls")
        self.product = Product.objects.create(name="Pashmina Wrap", category=self.cat, base_price=Decimal("2500.00"))
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku="SA-PAS-01",
            name="Ivory",
            price=Decimal("2500.00"),
            stock_quantity=4,
        )
        self.cart = Cart.objects.create(session_key="guest-sess-1")
        CartItem.objects.create(cart=self.cart, variant=self.variant, quantity=2)

    def test_guest_checkout_preserves_order_snapshot_after_product_edit(self):
        order = create_order_from_cart(
            self.cart,
            {
                "customer_name": "Riya Kapoor",
                "customer_email": "riya@example.com",
                "customer_phone": "9988776655",
                "shipping_address_line_1": "42 Pali Hill",
                "shipping_city": "Mumbai",
                "shipping_state": "Maharashtra",
                "shipping_postal_code": "400050",
            },
        )
        self.assertEqual(order.subtotal, Decimal("5000.00"))
        self.assertEqual(order.total_amount, Decimal("5000.00"))  # Above free shipping threshold

        # Mutate product & archive it; OrderItem snapshot must remain unchanged
        self.product.name = "Renamed Wrap"
        self.product.is_archived = True
        self.product.save()
        self.variant.price = Decimal("9999.00")
        self.variant.save()

        item = order.items.first()
        self.assertEqual(item.product_name, "Pashmina Wrap")
        self.assertEqual(item.unit_price, Decimal("2500.00"))

    def test_razorpay_signature_and_idempotent_confirmation(self):
        order = create_order_from_cart(
            self.cart,
            {
                "customer_name": "Riya Kapoor",
                "customer_email": "riya@example.com",
                "customer_phone": "9988776655",
                "shipping_address_line_1": "42 Pali Hill",
                "shipping_city": "Mumbai",
                "shipping_state": "Maharashtra",
                "shipping_postal_code": "400050",
            },
        )
        Payment.objects.create(
            order=order,
            razorpay_order_id="order_rzp_001",
            amount=order.total_amount,
        )
        sig = hmac.new(b"test_secret_key", b"order_rzp_001|pay_rzp_001", hashlib.sha256).hexdigest()
        self.assertTrue(verify_razorpay_signature("order_rzp_001", "pay_rzp_001", sig))
        self.assertFalse(verify_razorpay_signature("order_rzp_001", "pay_rzp_001", "tampered"))

        with self.captureOnCommitCallbacks(execute=True):
            confirm_payment_success("order_rzp_001", "pay_rzp_001", sig)

        order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(NotificationLog.objects.filter(status=NotificationLog.Status.SENT).count(), 1)

    def test_signed_webhook_verification_and_idempotency(self):
        order = create_order_from_cart(
            self.cart,
            {
                "customer_name": "Riya Kapoor",
                "customer_email": "riya@example.com",
                "customer_phone": "9988776655",
                "shipping_address_line_1": "42 Pali Hill",
                "shipping_city": "Mumbai",
                "shipping_state": "Maharashtra",
                "shipping_postal_code": "400050",
            },
        )
        Payment.objects.create(order=order, razorpay_order_id="order_rzp_wh1", amount=order.total_amount)
        payload = {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_rzp_wh1", "order_id": "order_rzp_wh1"}}},
        }
        raw = json.dumps(payload).encode("utf-8")
        sig = hmac.new(b"test_webhook_secret", raw, hashlib.sha256).hexdigest()

        # Invalid signature rejected
        bad_resp = self.client.post(
            reverse("payments:razorpay_webhook"),
            data=raw,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE="invalid",
            HTTP_X_RAZORPAY_EVENT_ID="evt_bad_1",
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Valid webhook processed once, second delivery is idempotent
        resp1 = self.client.post(
            reverse("payments:razorpay_webhook"),
            data=raw,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_good_1",
        )
        self.assertEqual(resp1.status_code, 200)
        resp2 = self.client.post(
            reverse("payments:razorpay_webhook"),
            data=raw,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig,
            HTTP_X_RAZORPAY_EVENT_ID="evt_good_1",
        )
        self.assertEqual(resp2.status_code, 200)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertTrue(WebhookEvent.objects.get(event_id="evt_good_1").processed)
