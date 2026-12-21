"""Shipping and tracking services."""

from django.db import transaction
from django.utils import timezone
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification
from apps.orders.models import Order
from apps.orders.services import InvalidOrderTransitionError, log_order_event
from apps.shipping.models import Shipment, ShipmentEvent


def _ensure_shippable(order: Order) -> None:
    if order.payment_status != Order.PaymentStatus.PAID or order.status in {
        Order.Status.CANCELLED, Order.Status.REFUNDED, Order.Status.AWAITING_PAYMENT,
    }:
        raise InvalidOrderTransitionError("Only paid, active orders can be shipped.")


@transaction.atomic
def create_or_update_shipment(
    order: Order,
    courier_name: str,
    tracking_number: str,
    tracking_url: str = "",
    status: str = Shipment.Status.SHIPPED,
    location: str = "",
    description: str = "",
    user=None,
) -> Shipment:
    """Create a shipment, log ShipmentEvent & OrderEvent, sync Order status, and notify on commit."""
    _ensure_shippable(order)
    now = timezone.now()
    shipment = Shipment.objects.create(
        order=order,
        courier_name=courier_name,
        tracking_number=tracking_number,
        tracking_url=tracking_url,
        status=status,
        shipped_at=now if status in {Shipment.Status.SHIPPED, Shipment.Status.IN_TRANSIT} else None,
        delivered_at=now if status == Shipment.Status.DELIVERED else None,
    )
    ShipmentEvent.objects.create(
        shipment=shipment,
        status=status,
        location=location,
        description=description or f"Shipment {shipment.get_status_display()} via {courier_name}",
        created_by=user,
    )

    if status in {Shipment.Status.SHIPPED, Shipment.Status.IN_TRANSIT, Shipment.Status.OUT_FOR_DELIVERY}:
        order.fulfillment_status = Order.FulfillmentStatus.SHIPPED
        order.status = Order.Status.SHIPPED
        if not order.shipped_at:
            order.shipped_at = now
        order.save(update_fields=["fulfillment_status", "status", "shipped_at", "updated_at"])
        log_order_event(order, "SHIPPED", f"Shipped via {courier_name} ({tracking_number})", actor=user)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_SHIPPED,
                extra_context={"shipment": shipment},
                idempotency_key=f"ORDER_SHIPPED:{order.id}:{shipment.id}",
            )
        )
    elif status == Shipment.Status.DELIVERED:
        order.fulfillment_status = Order.FulfillmentStatus.DELIVERED
        order.status = Order.Status.DELIVERED
        if not order.delivered_at:
            order.delivered_at = now
        order.save(update_fields=["fulfillment_status", "status", "delivered_at", "updated_at"])
        log_order_event(order, "DELIVERED", "Shipment delivered.", actor=user)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_DELIVERED,
                extra_context={"shipment": shipment},
                idempotency_key=f"ORDER_DELIVERED:{order.id}:{shipment.id}",
            )
        )

    return shipment


@transaction.atomic
def add_shipment_event(
    shipment: Shipment,
    status: str,
    location: str = "",
    description: str = "",
    user=None,
) -> ShipmentEvent:
    """Append a tracking milestone to an existing shipment and update order status on commit."""
    _ensure_shippable(shipment.order)
    now = timezone.now()
    shipment.status = status
    if status == Shipment.Status.SHIPPED and not shipment.shipped_at:
        shipment.shipped_at = now
    if status == Shipment.Status.DELIVERED:
        shipment.delivered_at = now
    shipment.save(update_fields=["status", "shipped_at", "delivered_at", "updated_at"])

    event = ShipmentEvent.objects.create(
        shipment=shipment,
        status=status,
        location=location,
        description=description or f"Status updated to {shipment.get_status_display()}",
        created_by=user,
    )

    order = shipment.order
    if status == Shipment.Status.SHIPPED:
        order.fulfillment_status = Order.FulfillmentStatus.SHIPPED
        order.status = Order.Status.SHIPPED
        if not order.shipped_at:
            order.shipped_at = now
        order.save(update_fields=["fulfillment_status", "status", "shipped_at", "updated_at"])
        log_order_event(order, "SHIPPED", f"Tracking milestone: {event.description}", actor=user)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_SHIPPED,
                {"shipment": shipment},
                idempotency_key=f"ORDER_SHIPPED:{order.id}:{shipment.id}",
            )
        )
    elif status == Shipment.Status.DELIVERED:
        order.fulfillment_status = Order.FulfillmentStatus.DELIVERED
        order.status = Order.Status.DELIVERED
        if not order.delivered_at:
            order.delivered_at = now
        order.save(update_fields=["fulfillment_status", "status", "delivered_at", "updated_at"])
        log_order_event(order, "DELIVERED", f"Tracking milestone: {event.description}", actor=user)
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_DELIVERED,
                {"shipment": shipment},
                idempotency_key=f"ORDER_DELIVERED:{order.id}:{shipment.id}",
            )
        )

    return event
