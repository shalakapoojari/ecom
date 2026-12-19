"""Atomic inventory services using row-level locking and stock reservations."""

from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from apps.catalog.models import ProductVariant
from apps.inventory.models import StockMovement, StockReservation


class InsufficientStockError(Exception):
    """Raised when requested quantity exceeds available variant stock."""


def get_reserved_quantity(variant_id: int, exclude_order_id: int | None = None) -> int:
    """Return total active, unexpired reserved quantity for a variant."""
    qs = StockReservation.objects.filter(
        variant_id=variant_id,
        status=StockReservation.Status.ACTIVE,
        expires_at__gt=timezone.now(),
    )
    if exclude_order_id is not None:
        qs = qs.exclude(order_id=exclude_order_id)
    return qs.aggregate(total=Sum("quantity"))["total"] or 0


def get_available_stock(variant: ProductVariant, exclude_order_id: int | None = None) -> int:
    """Return purchasable stock after subtracting active reservations."""
    reserved = get_reserved_quantity(variant.id, exclude_order_id=exclude_order_id)
    return max(0, variant.stock_quantity - reserved)


@transaction.atomic
def validate_items_in_stock(items: list[tuple[int, int]], exclude_order_id: int | None = None) -> None:
    """Validate that all (variant_id, quantity) pairs are active and available."""
    variant_ids = sorted({vid for vid, _ in items})
    variants = {
        v.id: v
        for v in ProductVariant.objects.select_related("product").filter(id__in=variant_ids)
    }
    for vid, qty in items:
        variant = variants.get(vid)
        if (
            not variant
            or not variant.is_active
            or variant.is_archived
            or not variant.product.is_active
            or variant.product.is_archived
        ):
            raise InsufficientStockError("One or more selected items are no longer available.")
        available = get_available_stock(variant, exclude_order_id=exclude_order_id)
        if qty <= 0 or available < qty:
            raise InsufficientStockError(
                f"Insufficient stock for {variant.product.name} ({variant.name}). Available: {available}."
            )


@transaction.atomic
def reserve_stock_for_order(order) -> None:
    """Create or refresh active stock reservations for an order using select_for_update."""
    ttl_minutes = getattr(settings, "STOCK_RESERVATION_MINUTES", 15)
    expires_at = timezone.now() + timedelta(minutes=ttl_minutes)

    items = list(order.items.order_by("variant_id"))
    variant_ids = [item.variant_id for item in items if item.variant_id is not None]
    locked_variants = {
        v.id: v
        for v in ProductVariant.objects.select_for_update().filter(id__in=variant_ids).order_by("id")
    }

    # Release any prior reservations for this order before re-reserving
    StockReservation.objects.filter(order=order, status=StockReservation.Status.ACTIVE).update(
        status=StockReservation.Status.RELEASED,
        updated_at=timezone.now(),
    )

    for item in items:
        variant = locked_variants.get(item.variant_id)
        if not variant:
            raise InsufficientStockError(f"Variant for '{item.product_name}' is unavailable.")
        available = get_available_stock(variant, exclude_order_id=order.id)
        if available < item.quantity:
            raise InsufficientStockError(
                f"Insufficient stock for '{item.product_name}' ({item.variant_name}). Available: {available}."
            )

    for item in items:
        StockReservation.objects.create(
            variant_id=item.variant_id,
            order=order,
            quantity=item.quantity,
            expires_at=expires_at,
            status=StockReservation.Status.ACTIVE,
        )


@transaction.atomic
def release_reservations_for_order(order) -> int:
    """Release any active stock reservations held by an order."""
    return StockReservation.objects.filter(
        order=order,
        status=StockReservation.Status.ACTIVE,
    ).update(status=StockReservation.Status.RELEASED, updated_at=timezone.now())


def release_expired_reservations() -> int:
    """Release all expired active stock reservations."""
    return StockReservation.objects.filter(
        status=StockReservation.Status.ACTIVE,
        expires_at__lte=timezone.now(),
    ).update(status=StockReservation.Status.RELEASED, updated_at=timezone.now())


@transaction.atomic
def deduct_stock_for_order(order) -> None:
    """Atomically deduct stock and consume reservations for all items in an order."""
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

    StockReservation.objects.filter(
        order=order,
        status=StockReservation.Status.ACTIVE,
    ).update(status=StockReservation.Status.CONSUMED, updated_at=timezone.now())

    order.stock_deducted = True
    order.save(update_fields=["stock_deducted", "updated_at"])


@transaction.atomic
def restock_for_order(order, user=None, reason: str = "Order cancelled") -> None:
    """Atomically restore stock when a paid/deducted order is cancelled or refunded."""
    release_reservations_for_order(order)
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
