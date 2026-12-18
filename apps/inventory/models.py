"""Inventory audit trail model."""

from django.conf import settings
from django.db import models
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
