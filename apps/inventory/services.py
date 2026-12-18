"""Atomic inventory services using row-level locking to prevent overselling."""

from django.db import transaction
from apps.catalog.models import ProductVariant
from apps.inventory.models import StockMovement


class InsufficientStockError(Exception):
    """Raised when requested quantity exceeds available variant stock."""


@transaction.atomic
def validate_items_in_stock(items: list[tuple[int, int]]) -> None:
    """Validate that all (variant_id, quantity) pairs are active and in stock."""
    variant_ids = sorted({vid for vid, _ in items})
    variants = {
        v.id: v
        for v in ProductVariant.objects.select_related("product").filter(id__in=variant_ids)
    }
    for vid, qty in items:
        variant = variants.get(vid)
        if not variant or not variant.is_active or variant.is_archived or not variant.product.is_active or variant.product.is_archived:
            raise InsufficientStockError("One or more selected items are no longer available.")
        if qty <= 0 or variant.stock_quantity < qty:
            raise InsufficientStockError(
                f"Insufficient stock for {variant.product.name} ({variant.name}). Available: {variant.stock_quantity}."
            )


@transaction.atomic
def deduct_stock_for_order(order) -> None:
    """Atomically deduct stock for all items in an order using select_for_update."""
    if order.stock_deducted:
        return

    items = list(order.items.select_related("variant").order_by("variant_id"))
    variant_ids = [item.variant_id for item in items if item.variant_id is not None]
    locked_variants = {
        v.id: v
        for v in ProductVariant.objects.select_for_update().filter(id__in=variant_ids).order_by("id")
    }

    for item in items:
        variant = locked_variants.get(item.variant_id)
        if not variant:
            raise InsufficientStockError(f"Variant for '{item.product_name}' is unavailable.")
        if variant.stock_quantity < item.quantity:
            raise InsufficientStockError(
                f"Insufficient stock for '{item.product_name}' ({item.variant_name}). "
                f"Requested {item.quantity}, available {variant.stock_quantity}."
            )

    for item in items:
        variant = locked_variants[item.variant_id]
        variant.stock_quantity -= item.quantity
        variant.save(update_fields=["stock_quantity", "updated_at"])
        StockMovement.objects.create(
            variant=variant,
            movement_type=StockMovement.MovementType.DEDUCT,
            quantity_delta=-item.quantity,
            balance_after=variant.stock_quantity,
            reference_type="ORDER",
            reference_id=order.order_number,
            note=f"Order {order.order_number} confirmed",
        )

    order.stock_deducted = True
    order.save(update_fields=["stock_deducted", "updated_at"])


@transaction.atomic
def restock_for_order(order, user=None, reason: str = "Order cancelled") -> None:
    """Atomically restore stock when a paid/deducted order is cancelled or refunded."""
    if not order.stock_deducted:
        return

    items = list(order.items.order_by("variant_id"))
    variant_ids = [item.variant_id for item in items if item.variant_id is not None]
    locked_variants = {
        v.id: v
        for v in ProductVariant.objects.select_for_update().filter(id__in=variant_ids).order_by("id")
    }

    for item in items:
        variant = locked_variants.get(item.variant_id)
        if not variant:
            continue
        variant.stock_quantity += item.quantity
        variant.save(update_fields=["stock_quantity", "updated_at"])
        StockMovement.objects.create(
            variant=variant,
            movement_type=StockMovement.MovementType.RETURN,
            quantity_delta=item.quantity,
            balance_after=variant.stock_quantity,
            reference_type="ORDER",
            reference_id=order.order_number,
            note=reason[:255],
            created_by=user,
        )

    order.stock_deducted = False
    order.save(update_fields=["stock_deducted", "updated_at"])


@transaction.atomic
def adjust_variant_stock(variant_id: int, new_quantity: int, user=None, note: str = "Manual update") -> ProductVariant:
    """Set a variant's stock quantity atomically and record a StockMovement."""
    if new_quantity < 0:
        raise ValueError("Stock quantity cannot be negative.")
    variant = ProductVariant.objects.select_for_update().get(pk=variant_id)
    delta = new_quantity - variant.stock_quantity
    if delta == 0:
        return variant
    variant.stock_quantity = new_quantity
    variant.save(update_fields=["stock_quantity", "updated_at"])
    StockMovement.objects.create(
        variant=variant,
        movement_type=(
            StockMovement.MovementType.RESTOCK if delta > 0 else StockMovement.MovementType.ADJUSTMENT
        ),
        quantity_delta=delta,
        balance_after=variant.stock_quantity,
        reference_type="MANUAL",
        reference_id=str(variant.sku),
        note=note[:255],
        created_by=user,
    )
    return variant
