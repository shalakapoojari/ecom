"""Order payment, confirmation, and customer tracking views."""

import logging

from django.conf import settings
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from apps.orders.models import Order
from apps.payments.services import create_razorpay_order
from apps.core.ratelimit import rate_limit
from apps.inventory.services import InsufficientStockError, reserve_stock_for_order

logger = logging.getLogger(__name__)


def _authorize_order_access(request, order: Order) -> bool:
    """Allow access if user owns order, is dashboard staff, has valid token in query or session."""
    if request.user.is_authenticated:
        if order.user_id == request.user.id or request.user.is_dashboard_authorized:
            return True
    token = request.GET.get("token")
    if token and str(order.access_token) == token:
        return True
    if str(order.access_token) in set(request.session.get("order_tokens", [])):
        return True
    return False


def order_pay(request, order_number: str):
    order = get_object_or_404(Order.objects.prefetch_related("items"), order_number=order_number)
    if not _authorize_order_access(request, order):
        raise Http404("Order not found.")

    if order.payment_status == Order.PaymentStatus.PAID:
        return redirect("orders:confirmation", order_number=order.order_number)

    if not order.can_retry_payment:
        messages.error(request, "This order is no longer eligible for payment.")
        return redirect("orders:confirmation", order_number=order.order_number)

    payment_error = None
    payment = None
    try:
        reserve_stock_for_order(order)
        payment = create_razorpay_order(order)
    except InsufficientStockError:
        messages.error(request, "Some items are no longer available. Your order cannot be paid for.")
        return redirect("orders:confirmation", order_number=order.order_number)
    except Exception as exc:
        logger.exception("Unable to initialize payment for order %s", order.order_number)
        payment_error = "Unable to initialize payment at this time. Please try again shortly."

    return render(
        request,
        "orders/pay.html",
        {
            "order": order,
            "payment": payment,
            "payment_error": payment_error,
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "amount_paise": int(order.total_amount * 100),
        },
    )


def order_confirmation(request, order_number: str):
    order = get_object_or_404(
        Order.objects.prefetch_related("items", "shipments__events", "payments"),
        order_number=order_number,
    )
    if not _authorize_order_access(request, order):
        raise Http404("Order not found.")
    return render(request, "orders/confirmation.html", {"order": order})


@rate_limit("order-track", 10, 900)
def order_track(request):
    order = None
    if request.method == "POST":
        order_number = (request.POST.get("order_number") or "").strip()
        email = (request.POST.get("email") or "").strip()
        order = (
            Order.objects.prefetch_related("items", "shipments__events")
            .filter(order_number__iexact=order_number, customer_email__iexact=email)
            .first()
        )
        if not order:
            messages.error(request, "No matching order found. Please check your order number and email.")
        else:
            allowed = set(request.session.get("order_tokens", []))
            allowed.add(str(order.access_token))
            request.session["order_tokens"] = list(allowed)
    return render(request, "orders/track.html", {"order": order})
