"""Inventory audit trail model."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.catalog.models import ProductVariant
from apps.core.models import TimeStampedModel


class StockMovement(TimeStampedModel):
    """Immutable audit log of all variant stock changes."""

    class MovementType(models.TextChoices):
        DEDUCT = "DEDUCT", "Order Deduction"
        RESTOCK = "RESTOCK", "Restock"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"
        RETURN = "RETURN", "Order Cancellation / Return"

    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices, db_index=True)
    quantity_delta = models.IntegerField()
    balance_after = models.PositiveIntegerField()
    reference_type = models.CharField(max_length=40, blank=True)
    reference_id = models.CharField(max_length=80, blank=True, db_index=True)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["variant", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.variant.sku}: {self.quantity_delta:+d} -> {self.balance_after}"


class StockReservation(TimeStampedModel):
    """Temporary stock hold created at order placement and consumed on payment capture."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CONSUMED = "CONSUMED", "Consumed"
        RELEASED = "RELEASED", "Released"

    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="reservations",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="stock_reservations",
    )
    quantity = models.PositiveIntegerField()
    expires_at = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    class Meta:
        indexes = [
            models.Index(fields=["variant", "status", "expires_at"]),
            models.Index(fields=["status", "expires_at"]),
        ]

    @property
    def is_active_now(self) -> bool:
        return self.status == self.Status.ACTIVE and self.expires_at > timezone.now()

    def __str__(self) -> str:
        return f"Reserve {self.quantity} x {self.variant.sku} for {self.order.order_number} ({self.status})"
