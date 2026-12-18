"""Razorpay integration, signature verification, and idempotent payment confirmation."""

import hashlib
import hmac
import logging
from decimal import Decimal
import razorpay
from django.conf import settings
from django.db import transaction
from apps.cart.models import Cart
from apps.inventory.services import InsufficientStockError, deduct_stock_for_order
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification
from apps.orders.models import Order
from apps.payments.models import Payment, WebhookEvent

logger = logging.getLogger(__name__)


def get_razorpay_client() -> razorpay.Client:
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def create_razorpay_order(order: Order) -> Payment:
    """Create a Razorpay order for an existing Order and store a Payment attempt."""
    client = get_razorpay_client()
    amount_paise = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
    attempt_num = order.payments.count() + 1

    rzp_order = client.order.create(
        {
            "amount": amount_paise,
            "currency": "INR",
            "receipt": f"{order.order_number}-{attempt_num}",
            "notes": {
                "order_number": order.order_number,
                "customer_email": order.customer_email,
            },
        }
    )

    return Payment.objects.create(
        order=order,
        razorpay_order_id=rzp_order["id"],
        amount=order.total_amount,
        currency="INR",
        status=Payment.Status.CREATED,
        attempt_number=attempt_num,
        raw_response=rzp_order,
    )


def verify_razorpay_signature(razorpay_order_id: str, razorpay_payment_id: str, razorpay_signature: str) -> bool:
    """Verify Razorpay Checkout payment signature using HMAC-SHA256."""
    secret = (settings.RAZORPAY_KEY_SECRET or "").encode("utf-8")
    payload = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature or "")


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verify Razorpay Webhook X-Razorpay-Signature header."""
    secret = (settings.RAZORPAY_WEBHOOK_SECRET or "").encode("utf-8")
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@transaction.atomic
def confirm_payment_success(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str = "",
    raw_payload: dict | None = None,
) -> Order:
    """
    Idempotently confirm payment, deduct stock atomically, clear active cart,
    and trigger order confirmation email.
    """
    payment = (
        Payment.objects.select_for_update()
        .select_related("order")
        .get(razorpay_order_id=razorpay_order_id)
    )
    order = Order.objects.select_for_update().get(pk=payment.order_id)

    if payment.status == Payment.Status.CAPTURED and order.payment_status == Order.PaymentStatus.PAID:
        return order

    deduct_stock_for_order(order)

    payment.razorpay_payment_id = razorpay_payment_id
    if razorpay_signature:
        payment.razorpay_signature = razorpay_signature
    if raw_payload:
        payment.raw_response = raw_payload
    payment.status = Payment.Status.CAPTURED
    payment.save(update_fields=["razorpay_payment_id", "razorpay_signature", "raw_response", "status", "updated_at"])

    order.payment_status = Order.PaymentStatus.PAID
    if order.status == Order.Status.AWAITING_PAYMENT:
        order.status = Order.Status.CONFIRMED
    if order.fulfillment_status == Order.FulfillmentStatus.UNFULFILLED:
        order.fulfillment_status = Order.FulfillmentStatus.PROCESSING
    order.save(update_fields=["payment_status", "status", "fulfillment_status", "updated_at"])

    if order.user_id:
        Cart.objects.filter(user_id=order.user_id, is_active=True).update(is_active=False)

    transaction.on_commit(
        lambda: send_order_notification(order, NotificationLog.EventType.ORDER_CONFIRMATION)
    )
    return order


@transaction.atomic
def record_payment_failure(
    razorpay_order_id: str,
    failure_code: str = "",
    failure_description: str = "",
    raw_payload: dict | None = None,
) -> Order | None:
    """Record a failed payment attempt without cancelling the order so customer can retry."""
    payment = (
        Payment.objects.select_for_update()
        .select_related("order")
        .filter(razorpay_order_id=razorpay_order_id)
        .first()
    )
    if not payment:
        return None
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if order.payment_status == Order.PaymentStatus.PAID:
        return order

    payment.status = Payment.Status.FAILED
    payment.failure_code = failure_code[:100]
    payment.failure_description = failure_description
    if raw_payload:
        payment.raw_response = raw_payload
    payment.save(update_fields=["status", "failure_code", "failure_description", "raw_response", "updated_at"])

    order.payment_status = Order.PaymentStatus.FAILED
    order.save(update_fields=["payment_status", "updated_at"])

    transaction.on_commit(
        lambda: send_order_notification(order, NotificationLog.EventType.PAYMENT_FAILED)
    )
    return order


@transaction.atomic
def process_webhook_event(event_id: str, event_type: str, payload: dict, signature_verified: bool) -> WebhookEvent:
    """Idempotently process Razorpay webhook events."""
    webhook_event, created = WebhookEvent.objects.get_or_create(
        event_id=event_id,
        defaults={
            "event_type": event_type,
            "payload": payload,
            "signature_verified": signature_verified,
        },
    )
    if not created and webhook_event.processed:
        return webhook_event

    if not signature_verified:
        webhook_event.processing_error = "Invalid webhook signature."
        webhook_event.save(update_fields=["processing_error", "updated_at"])
        return webhook_event

    try:
        entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        rzp_order_id = entity.get("order_id", "")
        rzp_payment_id = entity.get("id", "")

        if event_type in {"payment.captured", "order.paid"} and rzp_order_id and rzp_payment_id:
            confirm_payment_success(
                razorpay_order_id=rzp_order_id,
                razorpay_payment_id=rzp_payment_id,
                raw_payload=payload,
            )
        elif event_type == "payment.failed" and rzp_order_id:
            record_payment_failure(
                razorpay_order_id=rzp_order_id,
                failure_code=entity.get("error_code", ""),
                failure_description=entity.get("error_description", "Payment failed"),
                raw_payload=payload,
            )

        webhook_event.processed = True
        webhook_event.processing_error = ""
    except InsufficientStockError as exc:
        logger.error("Stock error during webhook %s: %s", event_id, exc)
        webhook_event.processing_error = str(exc)
    except Exception as exc:
        logger.exception("Error processing webhook %s", event_id)
        webhook_event.processing_error = str(exc)

    webhook_event.save(update_fields=["processed", "processing_error", "updated_at"])
    return webhook_event
