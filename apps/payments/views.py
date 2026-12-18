"""Razorpay payment verification, failure recording, and signed webhook endpoints."""

import json
import logging
from django.contrib import messages
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from apps.inventory.services import InsufficientStockError
from apps.orders.models import Order
from apps.payments.services import (
    confirm_payment_success,
    process_webhook_event,
    record_payment_failure,
    verify_razorpay_signature,
    verify_webhook_signature,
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

    if not verify_razorpay_signature(rzp_order_id, rzp_payment_id, rzp_signature):
        record_payment_failure(
            razorpay_order_id=rzp_order_id,
            failure_code="SIGNATURE_MISMATCH",
            failure_description="Server-side Razorpay signature verification failed.",
        )
        messages.error(request, "Payment verification failed. You may retry your payment below.")
        return redirect("orders:pay", order_number=order.order_number)

    try:
        confirm_payment_success(
            razorpay_order_id=rzp_order_id,
            razorpay_payment_id=rzp_payment_id,
            razorpay_signature=rzp_signature,
        )
        allowed = set(request.session.get("order_tokens", []))
        allowed.add(str(order.access_token))
        request.session["order_tokens"] = list(allowed)
        messages.success(request, "Payment received! Your order is confirmed.")
        return redirect("orders:confirmation", order_number=order.order_number)
    except InsufficientStockError as exc:
        messages.error(request, f"Payment could not be completed due to stock availability: {exc}")
        return redirect("orders:pay", order_number=order.order_number)
    except Exception as exc:
        logger.exception("Error confirming payment for order %s", order.order_number)
        messages.error(request, "An error occurred while confirming your payment. Please contact support.")
        return redirect("orders:pay", order_number=order.order_number)


@require_POST
def razorpay_failure(request):
    """Record client-reported Razorpay payment failure so the customer can retry."""
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("Invalid JSON")

    rzp_order_id = data.get("razorpay_order_id", "")
    error_code = data.get("code", "")
    error_desc = data.get("description", "Payment was not completed.")
    if rzp_order_id:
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
    raw_body = request.body
    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id", "")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return HttpResponseBadRequest("Invalid JSON payload")

    event_type = payload.get("event", "unknown")
    if not event_id:
        entity_id = payload.get("payload", {}).get("payment", {}).get("entity", {}).get("id", "")
        event_id = f"{event_type}:{entity_id}:{payload.get('created_at', '')}"

    verified = verify_webhook_signature(raw_body, signature)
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
