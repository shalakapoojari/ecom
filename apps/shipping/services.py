"""Shipping and tracking services."""

from django.db import transaction
from django.utils import timezone
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification
from apps.orders.models import Order
from apps.shipping.models import Shipment, ShipmentEvent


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
    """Create a shipment (or update latest), log ShipmentEvent, sync Order status, and notify customer."""
    shipment = Shipment.objects.create(
        order=order,
        courier_name=courier_name,
        tracking_number=tracking_number,
        tracking_url=tracking_url,
        status=status,
        shipped_at=timezone.now() if status in {Shipment.Status.SHIPPED, Shipment.Status.IN_TRANSIT} else None,
        delivered_at=timezone.now() if status == Shipment.Status.DELIVERED else None,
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
        order.save(update_fields=["fulfillment_status", "status", "updated_at"])
        send_order_notification(
            order,
            NotificationLog.EventType.ORDER_SHIPPED,
            extra_context={"shipment": shipment},
        )
    elif status == Shipment.Status.DELIVERED:
        order.fulfillment_status = Order.FulfillmentStatus.DELIVERED
        order.status = Order.Status.DELIVERED
        order.save(update_fields=["fulfillment_status", "status", "updated_at"])
        send_order_notification(
            order,
            NotificationLog.EventType.ORDER_DELIVERED,
            extra_context={"shipment": shipment},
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
    """Append a tracking milestone to an existing shipment and update order status if needed."""
    shipment.status = status
    if status == Shipment.Status.SHIPPED and not shipment.shipped_at:
        shipment.shipped_at = timezone.now()
    if status == Shipment.Status.DELIVERED:
        shipment.delivered_at = timezone.now()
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
        order.save(update_fields=["fulfillment_status", "status", "updated_at"])
        send_order_notification(order, NotificationLog.EventType.ORDER_SHIPPED, {"shipment": shipment})
    elif status == Shipment.Status.DELIVERED:
        order.fulfillment_status = Order.FulfillmentStatus.DELIVERED
        order.status = Order.Status.DELIVERED
        order.save(update_fields=["fulfillment_status", "status", "updated_at"])
        send_order_notification(order, NotificationLog.EventType.ORDER_DELIVERED, {"shipment": shipment})

    return event
