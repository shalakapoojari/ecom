"""Order creation and lifecycle management services."""

from decimal import Decimal
from django.db import transaction
from apps.cart.models import Cart
from apps.core.models import SiteSettings
from apps.inventory.services import InsufficientStockError, restock_for_order, validate_items_in_stock
from apps.notifications.models import NotificationLog
from apps.notifications.services import send_order_notification
from apps.orders.models import Order, OrderItem


@transaction.atomic
def create_order_from_cart(cart: Cart, checkout_data: dict, user=None) -> Order:
    """Validate stock and create an Order + immutable OrderItem snapshots from a cart."""
    cart_items = list(cart.items.select_related("variant__product").all())
    if not cart_items:
        raise ValueError("Your shopping bag is empty.")

    validate_items_in_stock([(item.variant_id, item.quantity) for item in cart_items])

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

    transaction.on_commit(
        lambda: send_order_notification(order, NotificationLog.EventType.ORDER_PLACED)
    )
    return order


@transaction.atomic
def cancel_order(order: Order, user=None, reason: str = "Cancelled by owner") -> Order:
    """Cancel an order and restore stock if it had already been deducted."""
    if order.status == Order.Status.CANCELLED:
        return order

    if order.stock_deducted:
        restock_for_order(order, user=user, reason=reason)

    order.status = Order.Status.CANCELLED
    order.fulfillment_status = Order.FulfillmentStatus.CANCELLED
    order.save(update_fields=["status", "fulfillment_status", "updated_at"])
    return order
