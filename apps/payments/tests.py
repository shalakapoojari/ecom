import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product, ProductVariant
from apps.notifications.models import NotificationLog
from apps.orders.models import Coupon, Order
from apps.orders.services import create_order_from_cart
from apps.orders.services import InvalidOrderTransitionError, transition_order_status
from apps.payments.models import Payment, Refund, WebhookEvent
from apps.payments.services import (
    create_razorpay_order,
    confirm_payment_success,
    reconcile_payment_attempts,
    process_webhook_event,
    refund_payment,
    verify_razorpay_signature,
)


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

    def _make_order(self):
        return create_order_from_cart(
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

    def test_order_snapshots_inclusive_gst_by_shipping_state(self):
        self.product.gst_rate = Decimal("18.00")
        self.product.hsn_code = "611710"
        self.product.save(update_fields=["gst_rate", "hsn_code"])
        self.cart.items.update(quantity=1)
        item = self._make_order().items.get()
        self.assertEqual(item.hsn_code_snapshot, "611710")
        self.assertEqual(item.taxable_value, Decimal("2118.64"))
        self.assertEqual(item.cgst_amount + item.sgst_amount, Decimal("381.36"))
        self.assertEqual(item.igst_amount, Decimal("0.00"))

        cart = Cart.objects.create(session_key="gst-interstate")
        CartItem.objects.create(cart=cart, variant=self.variant, quantity=1)
        order = create_order_from_cart(
            cart,
            {
                "customer_name": "Riya Kapoor", "customer_email": "riya2@example.com",
                "customer_phone": "9988776655", "shipping_address_line_1": "42 Pali Hill",
                "shipping_city": "Delhi", "shipping_state": "Delhi", "shipping_postal_code": "110001",
            },
        )
        interstate_item = order.items.get()
        self.assertEqual(interstate_item.igst_amount, Decimal("381.36"))
        self.assertEqual(interstate_item.cgst_amount + interstate_item.sgst_amount, Decimal("0.00"))

    def test_coupon_discount_and_limit_are_applied_atomically(self):
        now = timezone.now()
        coupon = Coupon.objects.create(
            code="WELCOME10", percent=Decimal("10.00"), starts_at=now - timedelta(minutes=1),
            ends_at=now + timedelta(days=1), usage_limit=1, minimum_order=Decimal("100.00"),
        )
        data = {
            "customer_name": "Riya Kapoor", "customer_email": "coupon@example.com",
            "customer_phone": "9988776655", "shipping_address_line_1": "42 Pali Hill",
            "shipping_city": "Mumbai", "shipping_state": "Maharashtra", "shipping_postal_code": "400050",
            "coupon_code": coupon.code,
        }
        order = create_order_from_cart(self.cart, data)
        self.assertEqual(create_order_from_cart(self.cart, data).pk, order.pk)
        self.assertEqual(order.discount_amount, Decimal("500.00"))
        self.assertEqual(order.total_amount, Decimal("4500.00"))
        self.assertEqual(order.coupon_redemption.amount, Decimal("500.00"))
        another_cart = Cart.objects.create(session_key="coupon-second")
        CartItem.objects.create(cart=another_cart, variant=self.variant, quantity=1)
        with self.assertRaises(ValueError):
            create_order_from_cart(another_cart, data)

    def test_checkout_idempotency_distinguishes_changed_address_and_phone(self):
        first_data = {
            "customer_name": "Riya Kapoor", "customer_email": "address@example.com",
            "customer_phone": "9988776655", "shipping_address_line_1": "42 Pali Hill",
            "shipping_city": "Mumbai", "shipping_state": "Maharashtra", "shipping_postal_code": "400050",
        }
        first = create_order_from_cart(self.cart, first_data)
        updated = {**first_data, "customer_phone": "9876543210", "shipping_address_line_1": "10 Marine Drive"}
        second = create_order_from_cart(self.cart, updated)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(second.customer_phone, "9876543210")
        self.assertEqual(second.shipping_address_line_1, "10 Marine Drive")

    def test_coupon_discount_is_apportioned_before_inclusive_gst(self):
        self.product.gst_rate = Decimal("18.00")
        self.product.save(update_fields=["gst_rate"])
        coupon = Coupon.objects.create(
            code="GST10", percent=Decimal("10.00"), starts_at=timezone.now() - timedelta(minutes=1),
            ends_at=timezone.now() + timedelta(days=1), minimum_order=Decimal("100.00"),
        )
        data = {
            "customer_name": "Riya Kapoor", "customer_email": "gstcoupon@example.com",
            "customer_phone": "9988776655", "shipping_address_line_1": "42 Pali Hill",
            "shipping_city": "Mumbai", "shipping_state": "Maharashtra", "shipping_postal_code": "400050",
            "coupon_code": coupon.code,
        }
        order = create_order_from_cart(self.cart, data)
        item = order.items.get()
        self.assertEqual(order.discount_amount, Decimal("500.00"))
        self.assertEqual(item.taxable_value, Decimal("3813.56"))
        self.assertEqual(item.cgst_amount + item.sgst_amount, Decimal("686.44"))

    @patch("apps.payments.services.get_razorpay_client")
    def test_zero_balance_does_not_create_gateway_order(self, get_client):
        order = self._make_order()
        order.total_amount = Decimal("0.00")
        with self.assertRaises(ValueError):
            create_razorpay_order(order)
        get_client.assert_not_called()

    def test_full_discount_order_is_blocked_before_payment(self):
        coupon = Coupon.objects.create(
            code="FREE100", percent=Decimal("100.00"), starts_at=timezone.now() - timedelta(minutes=1),
            ends_at=timezone.now() + timedelta(days=1), minimum_order=Decimal("100.00"),
        )
        data = {
            "customer_name": "Riya Kapoor", "customer_email": "free@example.com",
            "customer_phone": "9988776655", "shipping_address_line_1": "42 Pali Hill",
            "shipping_city": "Mumbai", "shipping_state": "Maharashtra", "shipping_postal_code": "400050",
            "coupon_code": coupon.code,
        }
        with self.assertRaisesMessage(ValueError, "covers the full order total"):
            create_order_from_cart(self.cart, data)
        self.assertFalse(Order.objects.filter(customer_email="free@example.com").exists())

    @patch("apps.payments.services.get_razorpay_client")
    def test_razorpay_order_reuses_recent_created_attempt(self, get_client):
        order = self._make_order()
        client = get_client.return_value
        client.order.create.return_value = {"id": "order_rzp_reuse"}

        first = create_razorpay_order(order)
        second = create_razorpay_order(order)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(second.attempt_number, 1)
        client.order.create.assert_called_once()

    def test_paid_pay_page_redirects_to_confirmation(self):
        order = self._make_order()
        order.payment_status = Order.PaymentStatus.PAID
        order.save(update_fields=["payment_status"])
        session = self.client.session
        session["order_tokens"] = [str(order.access_token)]
        session.save()

        response = self.client.get(reverse("orders:pay", args=[order.order_number]))

        self.assertRedirects(response, reverse("orders:confirmation", args=[order.order_number]))

    def test_illegal_order_transition_is_rejected(self):
        order = self._make_order()
        with self.assertRaises(InvalidOrderTransitionError):
            transition_order_status(order, action="deliver")

    @patch("apps.payments.services.get_razorpay_client")
    def test_capture_without_stock_is_auto_refunded_and_logged(self, get_client):
        order = self._make_order()
        Payment.objects.create(order=order, razorpay_order_id="order_rzp_no_stock", amount=order.total_amount)
        self.variant.stock_quantity = 0
        self.variant.save(update_fields=["stock_quantity"])
        get_client.return_value.payment.refund.return_value = {"id": "rfnd_safety_net", "status": "processed"}

        with self.captureOnCommitCallbacks(execute=True):
            confirm_payment_success(
                "order_rzp_no_stock",
                "pay_rzp_no_stock",
                captured_amount_paise=500000,
                captured_currency="INR",
            )

        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.REFUNDED)
        self.assertTrue(Order.objects.get(pk=order.pk).events.filter(event_type="PAID_NO_STOCK").exists())
        self.assertEqual(Refund.objects.get(order=order).status, Refund.Status.PROCESSED)

    @patch("apps.payments.services.get_razorpay_client")
    def test_partial_refund_waits_for_webhook_and_restock_is_idempotent(self, get_client):
        order = self._make_order()
        order.payment_status = Order.PaymentStatus.PAID
        order.status = Order.Status.CONFIRMED
        order.stock_deducted = True
        order.save(update_fields=["payment_status", "status", "stock_deducted"])
        self.variant.stock_quantity = 2
        self.variant.save(update_fields=["stock_quantity"])
        payment = Payment.objects.create(
            order=order,
            razorpay_order_id="order_refund_test",
            razorpay_payment_id="pay_refund_test",
            amount=order.total_amount,
            status=Payment.Status.CAPTURED,
        )
        item = order.items.get()
        get_client.return_value.payment.refund.return_value = {"id": "rfnd_partial_1", "status": "pending"}

        refund = refund_payment(
            order,
            amount=Decimal("500.00"),
            restock_items={item.pk: 1},
            idempotency_key="owner-request-1",
        )
        duplicate = refund_payment(
            order,
            amount=Decimal("500.00"),
            restock_items={item.pk: 1},
            idempotency_key="owner-request-1",
        )
        self.assertEqual(refund.pk, duplicate.pk)
        self.assertEqual(refund.status, Refund.Status.PENDING)
        self.assertEqual(get_client.return_value.payment.refund.call_count, 1)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock_quantity, 2)

        payload = {"payload": {"refund": {"entity": {"id": "rfnd_partial_1", "payment_id": payment.razorpay_payment_id}}}}
        process_webhook_event("evt_refund_partial_1", "refund.processed", payload, signature_verified=True)
        process_webhook_event("evt_refund_partial_1", "refund.processed", payload, signature_verified=True)

        refund.refresh_from_db()
        order.refresh_from_db()
        item.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(refund.status, Refund.Status.PROCESSED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PARTIALLY_REFUNDED)
        self.assertEqual(item.restocked_quantity, 1)
        self.assertEqual(self.variant.stock_quantity, 3)

    def test_captured_amount_mismatch_does_not_confirm_and_is_logged(self):
        order = self._make_order()
        Payment.objects.create(order=order, razorpay_order_id="order_rzp_mismatch", amount=order.total_amount)

        with self.captureOnCommitCallbacks(execute=True):
            confirm_payment_success(
                "order_rzp_mismatch",
                "pay_rzp_mismatch",
                captured_amount_paise=499999,
                captured_currency="INR",
            )

        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertTrue(order.events.filter(event_type="PAYMENT_AMOUNT_MISMATCH").exists())

    @patch("apps.payments.services.get_razorpay_client")
    def test_reconciler_confirms_stale_captured_payment_idempotently(self, get_client):
        order = self._make_order()
        attempt = Payment.objects.create(order=order, razorpay_order_id="order_rzp_reconcile", amount=order.total_amount)
        Payment.objects.filter(pk=attempt.pk).update(created_at=timezone.now() - timedelta(minutes=30))
        get_client.return_value.order.payments.return_value = {
            "items": [{"id": "pay_reconciled", "status": "captured", "amount": 500000, "currency": "INR"}]
        }

        result = reconcile_payment_attempts(minutes=10)
        second_result = reconcile_payment_attempts(minutes=10)

        order.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(result["captured"], 1)
        self.assertEqual(second_result["checked"], 0)

    @patch("apps.payments.services.get_razorpay_client")
    def test_reconciler_marks_stale_failed_payment(self, get_client):
        order = self._make_order()
        attempt = Payment.objects.create(order=order, razorpay_order_id="order_rzp_failed_reconcile", amount=order.total_amount)
        Payment.objects.filter(pk=attempt.pk).update(created_at=timezone.now() - timedelta(minutes=30))
        get_client.return_value.order.payments.return_value = {
            "items": [{"id": "pay_failed", "status": "failed", "error_code": "BAD", "error_description": "Declined"}]
        }

        result = reconcile_payment_attempts(minutes=10)

        order.refresh_from_db()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(order.payment_status, Order.PaymentStatus.FAILED)

    def test_cart_add_rejects_external_redirect_target(self):
        response = self.client.post(
            reverse("cart:add"),
            {"variant_id": self.variant.pk, "quantity": 1, "next": "https://evil.example/"},
        )
        self.assertRedirects(response, reverse("cart:detail"))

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
            confirm_payment_success(
                "order_rzp_001",
                "pay_rzp_001",
                sig,
                captured_amount_paise=500000,
                captured_currency="INR",
            )

        order.refresh_from_db()
        self.variant.refresh_from_db()
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)
        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertEqual(self.variant.stock_quantity, 2)
        self.assertEqual(len(mail.outbox), 3)  # Confirmation, paid-order alert, and threshold-crossing stock alert
        self.assertEqual(NotificationLog.objects.filter(status=NotificationLog.Status.SENT).count(), 3)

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
            "payload": {"payment": {"entity": {
                "id": "pay_rzp_wh1", "order_id": "order_rzp_wh1", "amount": 500000, "currency": "INR"
            }}},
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
