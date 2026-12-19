"""Generate responsive WebP image derivatives for catalog images."""

from io import BytesIO
from pathlib import Path
from PIL import Image, ImageOps
from django.core.files.base import ContentFile


DERIVATIVE_WIDTHS = (400, 800, 1600)


def generate_product_image_derivatives(product_image, force: bool = False) -> bool:
    """Create bounded 400/800/1600px WebP variants and persist source dimensions."""
    if not product_image.image:
        return False
    if not force and all(getattr(product_image, f"derivative_{size}") for size in DERIVATIVE_WIDTHS):
        return False

    with product_image.image.open("rb") as source:
        original = ImageOps.exif_transpose(Image.open(source))
        source_width, source_height = original.size
        has_alpha = original.mode in {"RGBA", "LA"} or (original.mode == "P" and "transparency" in original.info)
        converted = original.convert("RGBA" if has_alpha else "RGB")

        update_fields = ["width", "height", "updated_at"]
        product_image.width = source_width
        product_image.height = source_height
        for size in DERIVATIVE_WIDTHS:
            derivative = converted.copy()
            derivative.thumbnail((size, size), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            derivative.save(buffer, format="WEBP", quality=84, method=6)
            buffer.seek(0)
            file_field = getattr(product_image, f"derivative_{size}")
            basename = Path(product_image.image.name).stem
            file_field.save(f"{basename}-{size}.webp", ContentFile(buffer.read()), save=False)
            update_fields.append(f"derivative_{size}")

    product_image.save(update_fields=update_fields)
    return True
