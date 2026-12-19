"""Catalog image processing signals."""

from django.db.models.signals import post_save
from apps.catalog.images import generate_product_image_derivatives
from apps.catalog.models import ProductImage


def process_product_image(sender, instance: ProductImage, created: bool, **kwargs):
    if created or instance.image and not all(
        getattr(instance, f"derivative_{size}") for size in (400, 800, 1600)
    ):
        generate_product_image_derivatives(instance)


post_save.connect(process_product_image, sender=ProductImage, dispatch_uid="catalog_product_image_webp")
