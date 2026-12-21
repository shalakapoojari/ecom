"""Upload validation and EXIF stripping for local media images."""

import io
import os
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import InMemoryUploadedFile
from PIL import Image, ImageOps

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_IMAGE_DIMENSION = 6000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_DIMENSION * MAX_IMAGE_DIMENSION


def validate_and_sanitize_image(uploaded_file) -> InMemoryUploadedFile | None:
    """Validate extension, content type, size, verify with Pillow, and strip EXIF metadata."""
    if not uploaded_file:
        return None

    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(f"Unsupported image extension '{ext}'. Allowed: JPG, PNG, WebP.")

    content_type = getattr(uploaded_file, "content_type", "")
    if content_type and content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise ValidationError("Invalid image content type.")

    if uploaded_file.size > MAX_IMAGE_BYTES:
        raise ValidationError("Image size must not exceed 8 MB.")

    try:
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img = ImageOps.exif_transpose(img)
        if img.width > MAX_IMAGE_DIMENSION or img.height > MAX_IMAGE_DIMENSION:
            raise ValidationError("Image dimensions must not exceed 6000 by 6000 pixels.")
    except Exception as exc:
        raise ValidationError("Uploaded file is not a valid image.") from exc

    # Re-encode cleanly to strip all EXIF/GPS metadata
    output = io.BytesIO()
    fmt = "WEBP" if ext == ".webp" else ("PNG" if ext == ".png" else "JPEG")
    if fmt == "JPEG" and img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    save_kwargs = {"quality": 88} if fmt in {"JPEG", "WEBP"} else {}
    img.save(output, format=fmt, **save_kwargs)
    output.seek(0)

    return InMemoryUploadedFile(
        output,
        field_name=getattr(uploaded_file, "field_name", "image"),
        name=uploaded_file.name,
        content_type=f"image/{fmt.lower()}",
        size=output.getbuffer().nbytes,
        charset=None,
    )
