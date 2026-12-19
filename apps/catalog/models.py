"""Flexible, category-agnostic catalog models for Shivani Arts."""

from decimal import Decimal
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils.text import slugify
from apps.core.models import TimeStampedModel


def unique_slugify(instance, value: str, slug_field_name: str = "slug") -> str:
    """Generate a unique slug for any model instance."""
    base_slug = slugify(value) or "item"
    slug = base_slug
    model_cls = instance.__class__
    counter = 1
    while model_cls.objects.filter(**{slug_field_name: slug}).exclude(pk=instance.pk).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1
    return slug


class Category(TimeStampedModel):
    """Hierarchical product category supporting arbitrary parent-child depth."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="categories/%Y/%m/", blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.TextField(blank=True)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    hsn_code = models.CharField(max_length=8, blank=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["display_order", "name"]
        indexes = [
            models.Index(fields=["parent", "is_active", "display_order"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("storefront:category_detail", kwargs={"slug": self.slug})

    def get_descendant_ids(self) -> list[int]:
        """Return this category ID and all active descendant category IDs."""
        ids = [self.id]
        queue = [self.id]
        seen = {self.id}
        while queue:
            current_id = queue.pop(0)
            child_ids = list(
                Category.objects.filter(parent_id=current_id, is_active=True).values_list("id", flat=True)
            )
            for cid in child_ids:
                if cid not in seen:
                    seen.add(cid)
                    ids.append(cid)
                    queue.append(cid)
        return ids

    @property
    def full_path_name(self) -> str:
        names = [self.name]
        parent = self.parent
        guard = 0
        while parent and guard < 10:
            names.append(parent.name)
            parent = parent.parent
            guard += 1
        return " / ".join(reversed(names))

    def __str__(self) -> str:
        return self.full_path_name


class Collection(TimeStampedModel):
    """Curated product collection independent of category hierarchy."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="collections/%Y/%m/", blank=True, null=True)
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("storefront:collection_detail", kwargs={"slug": self.slug})

    def __str__(self) -> str:
        return self.name


class AttributeDefinition(TimeStampedModel):
    """Dynamic, typed product attribute definition (e.g., Material, Dimensions, Metal Type)."""

    class DataType(models.TextChoices):
        TEXT = "TEXT", "Text"
        NUMBER = "NUMBER", "Number"
        BOOLEAN = "BOOLEAN", "Yes / No"
        SELECT = "SELECT", "Single Select"

    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=100, unique=True)
    data_type = models.CharField(max_length=20, choices=DataType.choices, default=DataType.TEXT)
    unit = models.CharField(max_length=20, blank=True, help_text="Optional unit, e.g., cm, g, inches.")
    is_filterable = models.BooleanField(default=True)
    is_variant_axis = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = unique_slugify(self, self.name, slug_field_name="code")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.get_data_type_display()})"


class AttributeOption(models.Model):
    """Predefined options for SELECT-type AttributeDefinition."""

    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
        related_name="options",
    )
    value = models.CharField(max_length=120)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "value"]
        unique_together = [("attribute", "value")]

    def __str__(self) -> str:
        return f"{self.attribute.name}: {self.value}"


class CategoryAttribute(models.Model):
    """Links dynamic AttributeDefinitions to Categories."""

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="category_attributes",
    )
    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
        related_name="category_links",
    )
    is_required = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]
        unique_together = [("category", "attribute")]

    def __str__(self) -> str:
        return f"{self.category.name} -> {self.attribute.name}"


class Product(TimeStampedModel):
    """Generic, archivable product independent of specific product types."""

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    collections = models.ManyToManyField(
        Collection,
        blank=True,
        related_name="products",
    )
    short_description = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    base_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_featured = models.BooleanField(default=False, db_index=True)
    is_new_arrival = models.BooleanField(default=False, db_index=True)
    is_best_seller = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.TextField(blank=True)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    hsn_code = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_archived", "is_active", "category"]),
            models.Index(fields=["is_archived", "is_active", "is_new_arrival"]),
            models.Index(fields=["is_archived", "is_active", "is_best_seller"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slugify(self, self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("storefront:product_detail", kwargs={"slug": self.slug})

    @property
    def active_variants(self):
        if hasattr(self, "prefetched_active_variants"):
            return self.prefetched_active_variants
        return self.variants.filter(is_active=True, is_archived=False).order_by("price", "id")

    @property
    def primary_image(self):
        if hasattr(self, "prefetched_images"):
            return self.prefetched_images[0] if self.prefetched_images else None
        img = self.images.filter(is_primary=True).first()
        return img or self.images.order_by("display_order", "id").first()

    @property
    def display_price(self) -> Decimal:
        if "min_price" in self.__dict__:
            return self.min_price if self.min_price is not None else self.base_price
        first_var = self.active_variants.first()
        return first_var.price if first_var else self.base_price

    @property
    def total_stock(self) -> int:
        if "_total_stock" in self.__dict__:
            return self._total_stock or 0
        return sum(v.stock_quantity for v in self.active_variants)

    @property
    def in_stock(self) -> bool:
        if "_has_stock" in self.__dict__:
            return self._has_stock
        return self.active_variants.filter(stock_quantity__gt=0).exists()

    def __str__(self) -> str:
        return self.name


class ProductAttributeValue(TimeStampedModel):
    """Typed attribute value assigned to a specific product."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="attribute_values",
    )
    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
        related_name="product_values",
    )
    value_text = models.CharField(max_length=255, blank=True)
    value_number = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    value_boolean = models.BooleanField(null=True, blank=True)
    selected_option = models.ForeignKey(
        AttributeOption,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        unique_together = [("product", "attribute")]

    @property
    def display_value(self) -> str:
        dt = self.attribute.data_type
        unit = f" {self.attribute.unit}" if self.attribute.unit else ""
        if dt == AttributeDefinition.DataType.SELECT and self.selected_option:
            return f"{self.selected_option.value}{unit}"
        if dt == AttributeDefinition.DataType.NUMBER and self.value_number is not None:
            num = self.value_number.normalize()
            return f"{num}{unit}"
        if dt == AttributeDefinition.DataType.BOOLEAN and self.value_boolean is not None:
            return "Yes" if self.value_boolean else "No"
        if self.value_text:
            return f"{self.value_text}{unit}"
        return ""

    def __str__(self) -> str:
        return f"{self.product.name} - {self.attribute.name}: {self.display_value}"


class ProductVariant(TimeStampedModel):
    """Purchasable SKU-level variant with independent price and stock."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    sku = models.CharField(max_length=80, unique=True, db_index=True)
    name = models.CharField(max_length=150, help_text="e.g., Burgundy / Standard")
    color_name = models.CharField(max_length=60, blank=True)
    color_hex = models.CharField(max_length=12, blank=True, help_text="Optional hex code e.g. #6B1D2F")
    option_values = models.JSONField(default=dict, blank=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    compare_at_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    stock_quantity = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=3)
    is_active = models.BooleanField(default=True, db_index=True)
    is_archived = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["price", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="variant_price_non_negative"),
            models.CheckConstraint(condition=Q(stock_quantity__gte=0), name="variant_stock_non_negative"),
        ]
        indexes = [
            models.Index(fields=["product", "is_active", "is_archived"]),
        ]

    @property
    def is_in_stock(self) -> bool:
        return self.is_active and not self.is_archived and self.stock_quantity > 0

    @property
    def is_low_stock(self) -> bool:
        return 0 < self.stock_quantity <= self.low_stock_threshold

    def __str__(self) -> str:
        return f"{self.product.name} ({self.name}) [{self.sku}]"


class ProductImage(TimeStampedModel):
    """Local media image attached to a product and optionally to a specific variant."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="images",
    )
    image = models.ImageField(upload_to="products/%Y/%m/")
    derivative_400 = models.ImageField(upload_to="products/derived/%Y/%m/", blank=True)
    derivative_800 = models.ImageField(upload_to="products/derived/%Y/%m/", blank=True)
    derivative_1600 = models.ImageField(upload_to="products/derived/%Y/%m/", blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    alt_text = models.CharField(max_length=200, blank=True)
    is_primary = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-is_primary", "display_order", "id"]

    def __str__(self) -> str:
        return f"Image for {self.product.name}"

    @property
    def srcset(self) -> str:
        """Return available WebP derivatives as a responsive srcset value."""
        sources = []
        for size in (400, 800, 1600):
            derivative = getattr(self, f"derivative_{size}")
            if derivative:
                sources.append(f"{derivative.url} {size}w")
        return ", ".join(sources)
