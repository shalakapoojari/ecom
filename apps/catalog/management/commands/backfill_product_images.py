"""Generate missing responsive WebP derivatives for uploaded product images."""

from django.core.management.base import BaseCommand
from django.db.models import Q
from apps.catalog.images import generate_product_image_derivatives
from apps.catalog.models import ProductImage


class Command(BaseCommand):
    help = "Generate missing 400/800/1600px WebP derivatives for catalog images."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        batch_size = max(1, options["batch_size"])
        queryset = ProductImage.objects.filter(
            Q(derivative_400="") | Q(derivative_800="") | Q(derivative_1600="")
        ).order_by("pk")
        processed = 0
        for image in queryset.iterator(chunk_size=batch_size):
            if generate_product_image_derivatives(image):
                processed += 1
        self.stdout.write(self.style.SUCCESS(f"Generated derivatives for {processed} product image(s)."))
