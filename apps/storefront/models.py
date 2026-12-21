"""Dynamic homepage banners, sections, content pages, and contact inquiries."""

from django.db import models
from apps.catalog.models import Category, Collection
from apps.core.models import TimeStampedModel


class HeroBanner(TimeStampedModel):
    """Editable homepage hero banner."""

    title = models.CharField(max_length=180)
    subtitle = models.CharField(max_length=300, blank=True)
    cta_text = models.CharField(max_length=60, blank=True, default="Explore Collection")
    cta_url = models.CharField(max_length=255, blank=True, default="/shop/")
    image = models.ImageField(upload_to="banners/%Y/%m/", blank=True, null=True)
    mobile_image = models.ImageField(upload_to="banners/mobile/%Y/%m/", blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "-created_at"]

    def __str__(self) -> str:
        return self.title


class HomepageSection(TimeStampedModel):
    """Owner-configurable homepage sections."""

    class SectionType(models.TextChoices):
        FEATURED_CATEGORIES = "FEATURED_CATEGORIES", "Featured Categories"
        NEW_ARRIVALS = "NEW_ARRIVALS", "New Arrivals"
        BEST_SELLERS = "BEST_SELLERS", "Best Sellers"
        COLLECTION_SPOTLIGHT = "COLLECTION_SPOTLIGHT", "Collection Spotlight"
        PROMO_BANNER = "PROMO_BANNER", "Promotional Banner"
        BRAND_STORY = "BRAND_STORY", "Brand Introduction / Story"

    title = models.CharField(max_length=160)
    subtitle = models.CharField(max_length=300, blank=True)
    section_type = models.CharField(max_length=32, choices=SectionType.choices, db_index=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    collection = models.ForeignKey(Collection, on_delete=models.SET_NULL, null=True, blank=True)
    promo_image = models.ImageField(upload_to="sections/%Y/%m/", blank=True, null=True)
    cta_text = models.CharField(max_length=60, blank=True)
    cta_url = models.CharField(max_length=255, blank=True)
    content = models.TextField(blank=True)
    max_items = models.PositiveSmallIntegerField(default=8)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_section_type_display()})"


class ContentPage(TimeStampedModel):
    """Editable informational pages such as About Us and Policies."""

    slug = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=180)
    body = models.TextField()
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.TextField(blank=True)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class ContactInquiry(TimeStampedModel):
    """Customer inquiry submitted through the Contact Us page."""

    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=180)
    message = models.TextField()
    is_resolved = models.BooleanField(default=False, db_index=True)

    class Meta:
        verbose_name_plural = "Contact Inquiries"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.subject} — {self.name}"


class SearchQuery(TimeStampedModel):
    """Aggregated storefront search query and result count for catalog tuning."""

    query = models.CharField(max_length=255, db_index=True)
    result_count = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["result_count", "created_at"], name="search_zero_result_idx")]

    def __str__(self) -> str:
        return f"{self.query} ({self.result_count} results)"


class InstagramTile(TimeStampedModel):
    """Owner-managed image and destination for the storefront Instagram strip."""

    image = models.ImageField(upload_to="instagram/%Y/%m/")
    link = models.URLField(blank=True)
    alt_text = models.CharField(max_length=180, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "id"]
