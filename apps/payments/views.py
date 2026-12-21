"""Razorpay payment verification, authorized failure recording, and signed webhook endpoints."""

import json
import logging
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from apps.inventory.services import InsufficientStockError
from apps.orders.models import Order
from apps.orders.views import _authorize_order_access
from apps.payments.models import Payment
from apps.payments.services import (
    PaymentAmountMismatchError,
    confirm_payment_success,
    process_webhook_event,
    record_payment_failure,
    verify_razorpay_signature,
    verify_webhook_signature,
    get_razorpay_client,
)

logger = logging.getLogger(__name__)


@require_POST
def razorpay_callback(request):
    """Server-side verification of Razorpay Checkout payment callback."""
    rzp_order_id = request.POST.get("razorpay_order_id", "").strip()
    rzp_payment_id = request.POST.get("razorpay_payment_id", "").strip()
    rzp_signature = request.POST.get("razorpay_signature", "").strip()
    order_number = request.POST.get("order_number", "").strip()

    order = get_object_or_404(Order, order_number=order_number)
    if not _authorize_order_access(request, order):
        return HttpResponseForbidden("Not authorized for this order.")
    if not order.payments.filter(razorpay_order_id=rzp_order_id).exists():
        return HttpResponseBadRequest("Invalid Razorpay order reference.")

    if not verify_razorpay_signature(rzp_order_id, rzp_payment_id, rzp_signature):
        record_payment_failure(
            razorpay_order_id=rzp_order_id,
            failure_code="SIGNATURE_MISMATCH",
            failure_description="Server-side Razorpay signature verification failed.",
        )
        messages.error(request, "Payment verification failed. You may retry your payment below.")
        return redirect("orders:pay", order_number=order.order_number)

    try:
        captured_payment = get_razorpay_client().payment.fetch(rzp_payment_id)
        if captured_payment.get("status") != "captured" or captured_payment.get("order_id") != rzp_order_id:
            messages.error(request, "Payment is not captured for this order yet. Please retry shortly.")
            return redirect("orders:pay", order_number=order.order_number)
        confirm_payment_success(
            razorpay_order_id=rzp_order_id,
            razorpay_payment_id=rzp_payment_id,
            razorpay_signature=rzp_signature,
            captured_amount_paise=int(captured_payment.get("amount", 0)),
            captured_currency=captured_payment.get("currency", ""),
            raw_payload=captured_payment,
        )
        order.refresh_from_db()
        if order.payment_status != Order.PaymentStatus.PAID:
            messages.error(request, "Payment details did not match this order. Our team has been alerted.")
            return redirect("orders:confirmation", order_number=order.order_number)
        allowed = set(request.session.get("order_tokens", []))
        allowed.add(str(order.access_token))
        request.session["order_tokens"] = list(allowed)
        messages.success(request, "Payment received! Your order is confirmed.")
        return redirect("orders:confirmation", order_number=order.order_number)
    except (InsufficientStockError, PaymentAmountMismatchError) as exc:
        messages.error(request, f"Payment could not be completed: {exc}")
        return redirect("orders:pay", order_number=order.order_number)
    except Exception:
        logger.exception("Error confirming payment for order %s", order.order_number)
        messages.error(request, "An error occurred while confirming your payment. Please contact support.")
        return redirect("orders:pay", order_number=order.order_number)


@require_POST
def razorpay_failure(request):
    """Record client-reported Razorpay payment failure after verifying order authorization."""
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("Invalid JSON")

    rzp_order_id = (data.get("razorpay_order_id") or "").strip()
    if not rzp_order_id:
        return HttpResponseBadRequest("Missing razorpay_order_id")

    payment = Payment.objects.select_related("order").filter(razorpay_order_id=rzp_order_id).first()
    if not payment:
        return HttpResponseBadRequest("Unknown razorpay_order_id")

    if not _authorize_order_access(request, payment.order):
        return HttpResponseForbidden("Not authorized for this order.")

    error_code = data.get("code", "")
    error_desc = data.get("description", "Payment was not completed.")
    record_payment_failure(
        razorpay_order_id=rzp_order_id,
        failure_code=error_code,
        failure_description=error_desc,
        raw_payload=data,
    )
    return JsonResponse({"status": "recorded"})


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Signed Razorpay webhook endpoint with idempotent event processing."""
    if int(request.META.get("CONTENT_LENGTH") or 0) > 1024 * 1024:
        return HttpResponseBadRequest("Payload too large")
    raw_body = request.body
    if len(raw_body) > 1024 * 1024:
        return HttpResponseBadRequest("Payload too large")
    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id", "")

    verified = verify_webhook_signature(raw_body, signature)
    if not verified:
        return HttpResponse("Invalid signature", status=400)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("Invalid JSON payload")

    event_type = payload.get("event", "unknown")
    if not event_id:
        entity_id = payload.get("payload", {}).get("payment", {}).get("entity", {}).get("id", "")
        event_id = f"{event_type}:{entity_id}:{payload.get('created_at', '')}"

    webhook_event = process_webhook_event(
        event_id=event_id,
        event_type=event_type,
        payload=payload,
        signature_verified=verified,
    )

    if not verified:
        return HttpResponse("Invalid signature", status=400)
    if webhook_event.processing_error:
        return HttpResponse(webhook_event.processing_error, status=500)
    return JsonResponse({"status": "ok"})
