"""Order creation, idempotency, state machine transitions, and expiry services."""

import hashlib
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.cart.models import Cart
from apps.core.models import SiteSettings
from apps.inventory.services import (
    InsufficientStockError,
    release_reservations_for_order,
    reserve_stock_for_order,
    restock_for_order,
    validate_items_in_stock,
)
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification
from apps.orders.models import Order, OrderEvent, OrderItem


class InvalidOrderTransitionError(Exception):
    """Raised when an illegal order state transition is attempted."""


ALLOWED_ORDER_TRANSITIONS = {
    "confirm": {Order.Status.AWAITING_PAYMENT},
    "mark_processing": {Order.Status.CONFIRMED},
    "ship": {Order.Status.CONFIRMED, Order.Status.PROCESSING},
    "deliver": {Order.Status.SHIPPED},
    "cancel": {
        Order.Status.AWAITING_PAYMENT,
        Order.Status.CONFIRMED,
        Order.Status.PROCESSING,
    },
    "refund": {
        Order.Status.CONFIRMED,
        Order.Status.PROCESSING,
        Order.Status.SHIPPED,
        Order.Status.DELIVERED,
        Order.Status.CANCELLED,
    },
}


def log_order_event(order: Order, event_type: str, message: str, actor=None, metadata: dict | None = None) -> OrderEvent:
    """Record an immutable OrderEvent timeline entry."""
    return OrderEvent.objects.create(
        order=order,
        event_type=event_type,
        actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        message=message[:255],
        metadata=metadata or {},
    )


def _compute_cart_idempotency_key(cart: Cart, cart_items: list, total_amount: Decimal, email: str) -> str:
    parts = [f"cart:{cart.id}", f"email:{email.lower()}", f"total:{total_amount}"]
    for item in sorted(cart_items, key=lambda x: x.variant_id):
        parts.append(f"{item.variant_id}:{item.quantity}:{item.variant.price}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


@transaction.atomic
def create_order_from_cart(cart: Cart, checkout_data: dict, user=None) -> Order:
    """Idempotently create an Order + OrderItem snapshots + StockReservation from a cart."""
    cart_items = list(cart.items.select_related("variant__product").all())
    if not cart_items:
        raise ValueError("Your shopping bag is empty.")

    subtotal = Decimal("0.00")
    for item in cart_items:
        subtotal += item.variant.price * item.quantity

    site_settings = SiteSettings.get_solo()
    shipping_cost = (
        Decimal("0.00")
        if subtotal >= site_settings.free_shipping_threshold
        else site_settings.flat_shipping_fee
    )
    total_amount = subtotal + shipping_cost

    idem_key = _compute_cart_idempotency_key(cart, cart_items, total_amount, checkout_data["customer_email"])
    existing_order = Order.objects.filter(
        idempotency_key=idem_key,
        status=Order.Status.AWAITING_PAYMENT,
        created_at__gte=timezone.now() - timedelta(hours=2),
    ).first()
    if existing_order:
        reserve_stock_for_order(existing_order)
        return existing_order

    validate_items_in_stock([(item.variant_id, item.quantity) for item in cart_items])

    order = Order.objects.create(
        user=user if (user and user.is_authenticated) else None,
        customer_name=checkout_data["customer_name"],
        customer_email=checkout_data["customer_email"],
        customer_phone=checkout_data["customer_phone"],
        shipping_address_line_1=checkout_data["shipping_address_line_1"],
        shipping_address_line_2=checkout_data.get("shipping_address_line_2", ""),
        shipping_city=checkout_data["shipping_city"],
        shipping_state=checkout_data["shipping_state"],
        shipping_postal_code=checkout_data["shipping_postal_code"],
        shipping_country=checkout_data.get("shipping_country", "India"),
        customer_notes=checkout_data.get("customer_notes", ""),
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total_amount=total_amount,
        payment_status=Order.PaymentStatus.PENDING,
        fulfillment_status=Order.FulfillmentStatus.UNFULFILLED,
        status=Order.Status.AWAITING_PAYMENT,
        idempotency_key=idem_key,
    )

    for item in cart_items:
        variant = item.variant
        primary_img = variant.images.first() or variant.product.primary_image
        image_url = primary_img.image.url if primary_img and primary_img.image else ""
        OrderItem.objects.create(
            order=order,
            variant=variant,
            product_name=variant.product.name,
            variant_name=variant.name,
            sku=variant.sku,
            unit_price=variant.price,
            quantity=item.quantity,
            line_total=variant.price * item.quantity,
            image_url_snapshot=image_url,
        )

    reserve_stock_for_order(order)
    log_order_event(order, "ORDER_CREATED", "Order placed and stock reserved.", actor=user)

    transaction.on_commit(
        lambda: send_order_notification(
            order,
            NotificationLog.EventType.ORDER_PLACED,
            idempotency_key=f"ORDER_PLACED:{order.id}",
        )
    )
    return order


@transaction.atomic
def transition_order_status(order: Order, action: str, actor=None, reason: str = "") -> Order:
    """Execute a validated order state transition."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    allowed = ALLOWED_ORDER_TRANSITIONS.get(action)
    if allowed is None:
        raise InvalidOrderTransitionError(f"Unknown order action '{action}'.")
    if order.status not in allowed:
        raise InvalidOrderTransitionError(
            f"Cannot '{action}' an order in '{order.get_status_display()}' status."
        )

    now = timezone.now()
    if action == "confirm":
        order.status = Order.Status.CONFIRMED
        order.fulfillment_status = Order.FulfillmentStatus.PROCESSING
        order.save(update_fields=["status", "fulfillment_status", "updated_at"])
        log_order_event(order, "CONFIRMED", "Order confirmed.", actor=actor)
    elif action == "mark_processing":
        order.status = Order.Status.PROCESSING
        order.fulfillment_status = Order.FulfillmentStatus.PROCESSING
        order.save(update_fields=["status", "fulfillment_status", "updated_at"])
        log_order_event(order, "PROCESSING", "Order marked as processing.", actor=actor)
    elif action == "ship":
        order.status = Order.Status.SHIPPED
        order.fulfillment_status = Order.FulfillmentStatus.SHIPPED
        if not order.shipped_at:
            order.shipped_at = now
        order.save(update_fields=["status", "fulfillment_status", "shipped_at", "updated_at"])
        log_order_event(order, "SHIPPED", "Order marked as shipped.", actor=actor)
    elif action == "deliver":
        order.status = Order.Status.DELIVERED
        order.fulfillment_status = Order.FulfillmentStatus.DELIVERED
        if not order.delivered_at:
            order.delivered_at = now
        order.save(update_fields=["status", "fulfillment_status", "delivered_at", "updated_at"])
        log_order_event(order, "DELIVERED", "Order marked as delivered.", actor=actor)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_DELIVERED,
                idempotency_key=f"ORDER_DELIVERED:{order.id}",
            )
        )
    elif action == "cancel":
        return cancel_order(order, user=actor, reason=reason or "Cancelled by owner")
    elif action == "refund":
        from apps.payments.services import refund_payment

        refund_payment(order, reason=reason or "Refunded by owner", user=actor)
        order.refresh_from_db()

    return order


@transaction.atomic
def cancel_order(order: Order, user=None, reason: str = "Cancelled by owner") -> Order:
    """Cancel an order, release reservations or restock if deducted, and log event."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status == Order.Status.CANCELLED:
        return order
    if order.status in {Order.Status.SHIPPED, Order.Status.DELIVERED, Order.Status.REFUNDED}:
        raise InvalidOrderTransitionError(f"Cannot cancel an order in '{order.get_status_display()}' status.")

    if order.stock_deducted:
        restock_for_order(order, user=user, reason=reason)
    else:
        release_reservations_for_order(order)

    order.status = Order.Status.CANCELLED
    order.fulfillment_status = Order.FulfillmentStatus.CANCELLED
    order.cancelled_at = timezone.now()
    order.cancel_reason = reason[:255]
    order.save(update_fields=["status", "fulfillment_status", "cancelled_at", "cancel_reason", "updated_at"])
    log_order_event(order, "CANCELLED", reason or "Order cancelled.", actor=user)
    return order


def expire_unpaid_orders(hours: int | None = None) -> int:
    """Cancel AWAITING_PAYMENT orders older than configured hours and release reservations."""
    expiry_hours = hours if hours is not None else getattr(settings, "UNPAID_ORDER_EXPIRY_HOURS", 24)
    cutoff = timezone.now() - timedelta(hours=expiry_hours)
    stale_orders = Order.objects.filter(
        status=Order.Status.AWAITING_PAYMENT,
        payment_status__in=[Order.PaymentStatus.PENDING, Order.PaymentStatus.FAILED],
        created_at__lte=cutoff,
    )
    count = 0
    for order in stale_orders:
        try:
            cancel_order(order, reason=f"Expired after {expiry_hours}h unpaid")
            count += 1
        except InvalidOrderTransitionError:
            continue
    return count
