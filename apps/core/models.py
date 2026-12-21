"""Core abstract models and singleton site settings."""

from decimal import Decimal
from django.core.cache import cache
from django.core.validators import MinValueValidator
from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base model adding created_at and updated_at timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteSettings(TimeStampedModel):
    """Singleton configuration for Shivani Arts storefront and shipping defaults."""

    brand_name = models.CharField(max_length=120, default="Shivani Arts")
    tagline = models.CharField(
        max_length=255,
        default="Timeless Women's Fashion & Handcrafted Accessories",
    )
    support_email = models.EmailField(default="care@shivaniarts.com")
    support_phone = models.CharField(max_length=20, default="+91 98765 43210")
    whatsapp_number = models.CharField(
        max_length=20,
        default="919876543210",
        help_text="Digits with country code, no + sign (e.g. 919876543210).",
    )
    whatsapp_default_message = models.CharField(
        max_length=255,
        default="Hello Shivani Arts, I have a question about your collection.",
    )
    instagram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    pinterest_url = models.URLField(blank=True)
    address = models.TextField(blank=True, default="Mumbai, Maharashtra, India")
    gst_number = models.CharField(max_length=30, blank=True)
    seller_state = models.CharField(max_length=100, default="Maharashtra")
    free_shipping_threshold = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("1999.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    flat_shipping_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("99.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    meta_title = models.CharField(
        max_length=160,
        default="Shivani Arts | Women's Fashion & Accessories",
    )
    meta_description = models.TextField(
        default="Discover curated women's fashion, handcrafted bags, and timeless accessories by Shivani Arts."
    )

    class Meta:
        verbose_name = "Site Settings"
        verbose_name_plural = "Site Settings"
        permissions = [("access_dashboard", "Can access the operations dashboard")]

    def __str__(self) -> str:
        return self.brand_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> "SiteSettings":
        from apps.core.cache_keys import SITE_SETTINGS_KEY

        def get_or_create():
            obj, _ = cls.objects.get_or_create(pk=1)
            return obj

        return cache.get_or_set(SITE_SETTINGS_KEY, get_or_create, timeout=300)
