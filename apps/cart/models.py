"""Shopping cart models supporting both guest sessions and logged-in users."""

from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import DecimalField, F, Sum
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
        return self._get_totals()[0]

    @property
    def subtotal(self) -> Decimal:
        return self._get_totals()[1]

    def _get_totals(self) -> tuple[int, Decimal]:
        """Fetch cart item count and subtotal together, once per model instance."""
        cached = getattr(self, "_totals_cache", None)
        if cached is None:
            total_expr = F("quantity") * F("variant__price")
            totals = self.items.aggregate(
                item_count=Sum("quantity"),
                subtotal=Sum(total_expr, output_field=DecimalField(max_digits=12, decimal_places=2)),
            )
            cached = (totals["item_count"] or 0, totals["subtotal"] or Decimal("0.00"))
            self._totals_cache = cached
        return cached

    @property
    def shipping_cost(self) -> Decimal:
        item_count, subtotal = self._get_totals()
        if not item_count:
            return Decimal("0.00")
        settings_obj = SiteSettings.get_solo()
        if subtotal >= settings_obj.free_shipping_threshold:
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
