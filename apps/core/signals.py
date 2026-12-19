"""Invalidate cached public site data when its source models change."""

from django.apps import apps
from django.db.models.signals import m2m_changed, post_delete, post_save
from apps.core.cache_keys import invalidate_public_site_cache


def connect_cache_invalidation() -> None:
    for label in (
        "core.SiteSettings",
        "catalog.Product",
        "catalog.ProductVariant",
        "catalog.ProductImage",
        "catalog.Category",
        "catalog.Collection",
        "storefront.HeroBanner",
        "storefront.HomepageSection",
    ):
        model = apps.get_model(label)
        post_save.connect(invalidate_public_site_cache, sender=model, dispatch_uid=f"invalidate_cache_save_{label}")
        post_delete.connect(invalidate_public_site_cache, sender=model, dispatch_uid=f"invalidate_cache_delete_{label}")

    product = apps.get_model("catalog.Product")
    m2m_changed.connect(
        invalidate_public_site_cache,
        sender=product.collections.through,
        dispatch_uid="invalidate_cache_product_collections",
    )
