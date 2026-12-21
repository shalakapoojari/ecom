"""Razorpay integration, signature verification, idempotent payment confirmation, and refunds."""

import hashlib
import hmac
import logging
from datetime import timedelta
from decimal import Decimal
import razorpay
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.cart.models import Cart
from apps.inventory.services import (
    InsufficientStockError,
    deduct_stock_for_order,
    restock_for_order,
    restock_selected_order_items,
)
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification, send_owner_alert
from apps.orders.models import Order
from apps.orders.services import log_order_event
from apps.payments.models import Payment, Refund, WebhookEvent

logger = logging.getLogger(__name__)


class PaymentAmountMismatchError(Exception):
    """Raised when captured Razorpay amount/currency does not match order total."""


def get_razorpay_client() -> razorpay.Client:
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def create_razorpay_order(order: Order) -> Payment:
    """Reuse recent CREATED Payment if amount matches, otherwise create a new Razorpay order."""
    recent_cutoff = timezone.now() - timedelta(minutes=30)
    if order.total_amount <= Decimal("0.00"):
        raise ValueError("Orders with no balance due do not need a payment gateway.")
    existing = (
        order.payments.filter(
            status=Payment.Status.CREATED,
            amount=order.total_amount,
            created_at__gte=recent_cutoff,
        )
        .order_by("-attempt_number")
        .first()
    )
    if existing:
        return existing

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


def _complete_refund(refund_id: int, raw_payload: dict | None = None) -> Refund:
    """Apply a gateway-confirmed refund once, update order totals, and restock requested lines."""
    with transaction.atomic():
        refund = Refund.objects.select_for_update().select_related("order", "payment").get(pk=refund_id)
        if refund.status == Refund.Status.PROCESSED:
            return refund
        order = Order.objects.select_for_update().get(pk=refund.order_id)
        refund.status = Refund.Status.PROCESSED
        if raw_payload is not None:
            refund.raw_response = raw_payload
        refund.save(update_fields=["status", "raw_response", "updated_at"])
        refunded_total = sum(
            order.refunds.filter(status=Refund.Status.PROCESSED).values_list("amount", flat=True),
            Decimal("0.00"),
        )
        if refunded_total >= order.total_amount:
            order.payment_status = Order.PaymentStatus.REFUNDED
            order.status = Order.Status.REFUNDED
            refund.payment.status = Payment.Status.REFUNDED
            refund.payment.save(update_fields=["status", "updated_at"])
        else:
            order.payment_status = Order.PaymentStatus.PARTIALLY_REFUNDED
        order.save(update_fields=["payment_status", "status", "updated_at"])

        if refund.restock_all and order.stock_deducted:
            restock_for_order(order, user=refund.created_by, reason=refund.reason or "Refund restock")
        elif refund.restock_items and order.stock_deducted:
            restock_selected_order_items(
                order,
                {int(item_id): int(quantity) for item_id, quantity in refund.restock_items.items()},
                user=refund.created_by,
                reason=refund.reason or "Refund restock",
            )
        log_order_event(order, "REFUND_PROCESSED", f"Refund of INR {refund.amount:.2f} processed.", actor=refund.created_by)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_REFUNDED,
                idempotency_key=f"ORDER_REFUNDED:{order.id}:{refund.id}",
            )
        )
        return refund


def _fail_refund(refund_id: int, error: str, raw_payload: dict | None = None) -> Refund:
    with transaction.atomic():
        refund = Refund.objects.select_for_update().select_related("order").get(pk=refund_id)
        if refund.status in {Refund.Status.PROCESSED, Refund.Status.FAILED}:
            return refund
        refund.status = Refund.Status.FAILED
        refund.raw_response = raw_payload or {"error": error[:500]}
        refund.save(update_fields=["status", "raw_response", "updated_at"])
        log_order_event(refund.order, "REFUND_FAILED", f"Refund request failed: {error[:180]}", actor=refund.created_by)
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Refund failed for {refund.order.order_number}",
                f"Refund request for INR {refund.amount:.2f} failed: {error[:500]}",
                order=refund.order,
                idempotency_key=f"REFUND_FAILED:{refund.id}",
            )
        )
        return refund


def refund_payment(
    order: Order,
    amount: Decimal | None = None,
    reason: str = "Refunded by owner",
    user=None,
    restock: bool = False,
    restock_items: dict[int, int] | None = None,
    idempotency_key: str | None = None,
) -> Refund:
    """Create a full/partial Razorpay refund request and finalize only on confirmed processing."""
    order_id = order.pk
    reason = (reason or "Refunded by owner")[:255]
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_id)
        if idempotency_key is None:
            amount_key = str(amount if amount is not None else "remaining")
            idempotency_key = hashlib.sha256(f"{order.pk}|{amount_key}|{reason}".encode()).hexdigest()
        existing = Refund.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing

        captured_payment = order.payments.filter(status=Payment.Status.CAPTURED).order_by("-created_at").first()
        if not captured_payment or not captured_payment.razorpay_payment_id:
            raise ValueError("No captured Razorpay payment found to refund.")
        already_reserved = sum(
            order.refunds.filter(status__in=[Refund.Status.PENDING, Refund.Status.PROCESSED]).values_list("amount", flat=True),
            Decimal("0.00"),
        )
        refund_amount = amount if amount is not None else (order.total_amount - already_reserved)
        if refund_amount <= Decimal("0.00"):
            raise ValueError("Refund amount must be positive.")
        if already_reserved + refund_amount > order.total_amount:
            raise ValueError("Refund amount exceeds remaining captured total.")
        item_quantities = {str(int(item_id)): int(quantity) for item_id, quantity in (restock_items or {}).items()}
        if item_quantities:
            allowed_ids = set(order.items.values_list("id", flat=True))
            if not set(map(int, item_quantities)).issubset(allowed_ids):
                raise ValueError("One or more selected items do not belong to this order.")
            for item_id, quantity in item_quantities.items():
                item = order.items.get(pk=int(item_id))
                if quantity <= 0 or quantity > item.quantity - item.restocked_quantity:
                    raise ValueError(f"Invalid restock quantity for {item.product_name}.")
        refund = Refund.objects.create(
            order=order,
            payment=captured_payment,
            amount=refund_amount,
            reason=reason,
            status=Refund.Status.PENDING,
            created_by=user if (user and getattr(user, "is_authenticated", False)) else None,
            idempotency_key=idempotency_key,
            restock_all=restock and not item_quantities,
            restock_items=item_quantities,
        )
        log_order_event(order, "REFUND_REQUESTED", f"Refund of INR {refund_amount:.2f} requested.", actor=user)

    try:
        amount_paise = int((refund.amount * Decimal("100")).quantize(Decimal("1")))
        raw_resp = get_razorpay_client().payment.refund(
            captured_payment.razorpay_payment_id,
            {"amount": amount_paise, "notes": {"order_number": order.order_number, "reason": reason[:100]}},
        )
    except Exception as exc:
        logger.exception("Razorpay refund API error for %s", order.order_number)
        return _fail_refund(refund.pk, str(exc))

    refund.razorpay_refund_id = raw_resp.get("id")
    refund.raw_response = raw_resp
    refund.save(update_fields=["razorpay_refund_id", "raw_response", "updated_at"])
    gateway_status = (raw_resp.get("status") or "pending").lower()
    if gateway_status == "processed":
        return _complete_refund(refund.pk, raw_resp)
    if gateway_status == "failed":
        return _fail_refund(refund.pk, raw_resp.get("error", "Razorpay marked refund failed"), raw_resp)
    return refund


@transaction.atomic
def confirm_payment_success(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str = "",
    raw_payload: dict | None = None,
    captured_amount_paise: int | None = None,
    captured_currency: str | None = None,
) -> Order:
    """
    Idempotently confirm payment, verify amount/currency, deduct stock atomically,
    and trigger safety-net auto-refund + owner alert if stock is unavailable or order cancelled.
    """
    payment = (
        Payment.objects.select_for_update()
        .select_related("order")
        .get(razorpay_order_id=razorpay_order_id)
    )
    order = Order.objects.select_for_update().get(pk=payment.order_id)

    if payment.status == Payment.Status.CAPTURED and order.payment_status == Order.PaymentStatus.PAID:
        return order

    expected_paise = int((order.total_amount * Decimal("100")).quantize(Decimal("1")))
    if captured_amount_paise is None or captured_currency is None:
        raise PaymentAmountMismatchError("Captured payment amount and currency are required for verification.")
    if captured_amount_paise != expected_paise:
        log_order_event(
            order,
            "PAYMENT_AMOUNT_MISMATCH",
            f"Captured {captured_amount_paise} paise != expected {expected_paise} paise.",
        )
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Amount mismatch on {order.order_number}",
                f"Razorpay captured {captured_amount_paise} paise, expected {expected_paise} paise.",
                order=order,
                idempotency_key=f"ALERT_MISMATCH:{order.id}:{razorpay_payment_id}",
            )
        )
        return order

    if captured_currency.upper() != "INR":
        log_order_event(order, "PAYMENT_CURRENCY_MISMATCH", f"Captured currency {captured_currency} != INR.")
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Currency mismatch on {order.order_number}",
                f"Razorpay reported currency {captured_currency}; expected INR.",
                order=order,
                idempotency_key=f"ALERT_CURRENCY:{order.id}:{razorpay_payment_id}",
            )
        )
        return order

    # Record payment capture first so safety-net refund has a captured payment if needed
    payment.razorpay_payment_id = razorpay_payment_id
    if razorpay_signature:
        payment.razorpay_signature = razorpay_signature
    if raw_payload:
        payment.raw_response = raw_payload
    payment.status = Payment.Status.CAPTURED
    payment.save(update_fields=["razorpay_payment_id", "razorpay_signature", "raw_response", "status", "updated_at"])

    # Safety net: if order was cancelled before payment landed or stock is insufficient, auto-refund!
    if order.status == Order.Status.CANCELLED:
        log_order_event(order, "LATE_PAYMENT_CANCELLED_ORDER", "Payment captured after order cancellation; initiating refund.")
        transaction.on_commit(
            lambda: refund_payment(
                order,
                reason="Payment captured after order was cancelled",
                idempotency_key=f"AUTO_REFUND:{order.id}:{razorpay_payment_id}",
            )
        )
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Auto-refunded late payment on cancelled order {order.order_number}",
                f"Payment {razorpay_payment_id} landed after cancellation and was auto-refunded.",
                order=order,
                idempotency_key=f"ALERT_LATE_PAY:{order.id}:{razorpay_payment_id}",
            )
        )
        return order

    try:
        deduct_stock_for_order(order)
    except InsufficientStockError as exc:
        stock_error = str(exc)
        log_order_event(order, "PAID_NO_STOCK", f"Payment captured but stock unavailable: {stock_error}")
        transaction.on_commit(
            lambda: refund_payment(
                order,
                reason=f"Auto-refund: {stock_error}",
                idempotency_key=f"AUTO_REFUND:{order.id}:{razorpay_payment_id}",
            )
        )
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Paid-but-no-stock auto-refund on {order.order_number}",
                f"Payment {razorpay_payment_id} captured, but stock deduction failed: {stock_error}",
                order=order,
                idempotency_key=f"ALERT_NO_STOCK:{order.id}:{razorpay_payment_id}",
            )
        )
        return order

    order.payment_status = Order.PaymentStatus.PAID
    order.paid_at = timezone.now()
    if order.status == Order.Status.AWAITING_PAYMENT:
        order.status = Order.Status.CONFIRMED
    if order.fulfillment_status == Order.FulfillmentStatus.UNFULFILLED:
        order.fulfillment_status = Order.FulfillmentStatus.PROCESSING
    order.save(update_fields=["payment_status", "paid_at", "status", "fulfillment_status", "updated_at"])

    log_order_event(order, "PAYMENT_CAPTURED", f"Razorpay payment {razorpay_payment_id} captured.")

    if order.user_id:
        Cart.objects.filter(user_id=order.user_id, is_active=True).update(is_active=False)

    transaction.on_commit(
        lambda: send_order_notification(
            order,
            NotificationLog.EventType.ORDER_CONFIRMATION,
            idempotency_key=f"ORDER_CONFIRMATION:{order.id}",
        )
    )
    transaction.on_commit(
        lambda: send_owner_alert(
            f"New Paid Order {order.order_number}",
            f"Order {order.order_number} from {order.customer_name} for INR {order.total_amount} has been paid.",
            order=order,
            idempotency_key=f"ALERT_NEW_PAID:{order.id}",
        )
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
    log_order_event(order, "PAYMENT_FAILED", failure_description or "Payment failed.")

    transaction.on_commit(
        lambda: send_order_notification(
            order,
            NotificationLog.EventType.PAYMENT_FAILED,
            idempotency_key=f"PAYMENT_FAILED:{order.id}:{payment.id}",
        )
    )
    return order


def reconcile_payment_attempts(minutes: int = 15, batch_size: int = 100) -> dict[str, int]:
    """Poll Razorpay for stale open attempts and pass captured/failed states through idempotent services."""
    cutoff = timezone.now() - timedelta(minutes=max(1, minutes))
    attempts = list(
        Payment.objects.filter(
            status__in=[Payment.Status.CREATED, Payment.Status.AUTHORIZED],
            created_at__lte=cutoff,
            order__status=Order.Status.AWAITING_PAYMENT,
            order__payment_status__in=[Order.PaymentStatus.PENDING, Order.PaymentStatus.FAILED],
        )
        .select_related("order")
        .order_by("created_at", "id")[: max(1, min(batch_size, 500))]
    )
    result = {"checked": 0, "captured": 0, "failed": 0, "errors": 0}
    if not attempts:
        return result

    client = get_razorpay_client()
    for attempt in attempts:
        result["checked"] += 1
        try:
            response = client.order.payments(attempt.razorpay_order_id)
            entities = response.get("items", [])
            for entity in entities:
                status = entity.get("status")
                payment_id = entity.get("id")
                if status == "captured" and payment_id:
                    confirm_payment_success(
                        razorpay_order_id=attempt.razorpay_order_id,
                        razorpay_payment_id=payment_id,
                        raw_payload={"source": "reconcile", "payment": entity},
                        captured_amount_paise=int(entity.get("amount", -1)),
                        captured_currency=entity.get("currency", ""),
                    )
                    result["captured"] += 1
                    break
                if status == "failed":
                    record_payment_failure(
                        razorpay_order_id=attempt.razorpay_order_id,
                        failure_code=entity.get("error_code", ""),
                        failure_description=entity.get("error_description", "Payment failed (reconciled)"),
                        raw_payload={"source": "reconcile", "payment": entity},
                    )
                    result["failed"] += 1
            attempt.refresh_from_db(fields=["status"])
        except Exception:
            result["errors"] += 1
            logger.exception("Payment reconciliation failed for attempt %s", attempt.pk)
            send_owner_alert(
                f"Payment reconciliation error for {attempt.order.order_number}",
                f"Could not reconcile Razorpay order {attempt.razorpay_order_id}; the attempt remains open.",
                order=attempt.order,
                idempotency_key=f"RECONCILE_ERROR:{attempt.pk}:{cutoff.date().isoformat()}",
            )
    return result


@transaction.atomic
def process_webhook_event(event_id: str, event_type: str, payload: dict, signature_verified: bool) -> WebhookEvent:
    if not signature_verified:
        raise ValueError("Webhook signature must be verified before storage.")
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
        amount_paise = entity.get("amount")
        currency = entity.get("currency")

        if event_type in {"payment.captured", "order.paid"} and rzp_order_id and rzp_payment_id:
            confirm_payment_success(
                razorpay_order_id=rzp_order_id,
                razorpay_payment_id=rzp_payment_id,
                raw_payload=payload,
                captured_amount_paise=int(amount_paise) if amount_paise is not None else None,
                captured_currency=currency,
            )
        elif event_type == "payment.failed" and rzp_order_id:
            record_payment_failure(
                razorpay_order_id=rzp_order_id,
                failure_code=entity.get("error_code", ""),
                failure_description=entity.get("error_description", "Payment failed"),
                raw_payload=payload,
            )
        elif event_type in {"refund.processed", "refund.failed"}:
            refund_entity = payload.get("payload", {}).get("refund", {}).get("entity", {})
            rzp_refund_id = refund_entity.get("id")
            refund = Refund.objects.filter(razorpay_refund_id=rzp_refund_id).first() if rzp_refund_id else None
            if refund and event_type == "refund.processed":
                _complete_refund(refund.pk, payload)
            elif refund and event_type == "refund.failed":
                _fail_refund(refund.pk, refund_entity.get("failure_reason", "Razorpay refund failed"), payload)
            else:
                transaction.on_commit(
                    lambda: send_owner_alert(
                        "Unmatched Razorpay refund webhook",
                        f"Received {event_type} for refund {rzp_refund_id or '[missing id]'} without a matching local refund record.",
                        idempotency_key=f"UNMATCHED_REFUND_WEBHOOK:{event_id}",
                    )
                )

        webhook_event.processed = True
        webhook_event.processing_error = ""
    except (InsufficientStockError, PaymentAmountMismatchError) as exc:
        logger.error("Payment confirmation issue during webhook %s: %s", event_id, exc)
        webhook_event.processing_error = str(exc)
    except Exception as exc:
        logger.exception("Error processing webhook %s", event_id)
        processing_error = str(exc)
        webhook_event.processing_error = processing_error
        transaction.on_commit(
            lambda: send_owner_alert(
                f"Webhook processing failed: {event_type}",
                f"Event {event_id} failed: {processing_error}",
                idempotency_key=f"ALERT_WH_FAIL:{event_id}",
            )
        )

    webhook_event.save(update_fields=["processed", "processing_error", "updated_at"])
    return webhook_event
