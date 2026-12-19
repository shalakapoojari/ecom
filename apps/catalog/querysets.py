"""Queryset helpers for loading storefront product data efficiently."""

from django.db.models import Exists, Min, OuterRef, Prefetch, Subquery, Sum
from apps.catalog.models import Product, ProductImage, ProductVariant


def product_card_queryset(queryset=None):
    """Load the image, active variants, price, stock, and category data used by product cards."""
    queryset = queryset if queryset is not None else Product.objects.all()
    active_variants = ProductVariant.objects.filter(product_id=OuterRef("pk"), is_active=True, is_archived=False)
    variant_rollup = (
        active_variants.order_by()
        .values("product_id")
        .annotate(min_price=Min("price"), total_stock=Sum("stock_quantity"))
    )
    return (
        queryset.select_related(
            "category",
            "category__parent",
            "category__parent__parent",
            "category__parent__parent__parent",
            "category__parent__parent__parent__parent",
        )
        .annotate(
            min_price=Subquery(variant_rollup.values("min_price")[:1]),
            _total_stock=Subquery(variant_rollup.values("total_stock")[:1]),
            _has_stock=Exists(active_variants.filter(stock_quantity__gt=0)),
        )
        .prefetch_related(
            Prefetch(
                "images",
                queryset=ProductImage.objects.select_related("variant").order_by(
                    "-is_primary", "display_order", "id"
                ),
                to_attr="prefetched_images",
            ),
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.filter(is_active=True, is_archived=False).order_by("price", "id"),
                to_attr="prefetched_active_variants",
            ),
        )
    )
