"""Shopping cart models supporting both guest sessions and logged-in users."""

from decimal import Decimal
from django.conf import settings
from django.db import models
from apps.catalog.models import ProductVariant
from apps.core.models import SiteSettings, TimeStampedModel


class Cart(TimeStampedModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="carts",
    )
    session_key = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    abandoned_reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["session_key", "is_active"]),
        ]

    @property
    def item_count(self) -> int:
        return sum(item.quantity for item in self.items.all())

    @property
    def subtotal(self) -> Decimal:
        total = Decimal("0.00")
        for item in self.items.select_related("variant"):
            total += item.line_total
        return total

    @property
    def shipping_cost(self) -> Decimal:
        if not self.items.exists():
            return Decimal("0.00")
        settings_obj = SiteSettings.get_solo()
        if self.subtotal >= settings_obj.free_shipping_threshold:
            return Decimal("0.00")
        return settings_obj.flat_shipping_fee

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.shipping_cost

    def __str__(self) -> str:
        return f"Cart #{self.pk}"


class CartItem(TimeStampedModel):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name="cart_items")
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = [("cart", "variant")]

    @property
    def line_total(self) -> Decimal:
        return self.variant.price * self.quantity

    def __str__(self) -> str:
        return f"{self.quantity} x {self.variant.sku}"
