"""Validation helpers for product image uploads."""

from pathlib import Path

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_PRODUCT_IMAGE_SIZE = 5 * 1024 * 1024  # 5 MB
MAX_PRODUCT_IMAGE_DIMENSION = 8000  # pixels per side
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def validate_product_image(value):
    """Validate a product image by size, extension and real image content.

    The file extension alone is never trusted: Pillow opens and verifies the
    file, and only JPEG, PNG and WebP content is accepted. SVG and all other
    formats are rejected.
    """
    if not value:
        return

    if value.size > MAX_PRODUCT_IMAGE_SIZE:
        raise ValidationError(
            "Product images must be 5 MB or smaller.",
            code="image_too_large",
        )

    suffix = Path(getattr(value, "name", "")).suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            "Upload a JPEG, PNG or WebP image.",
            code="unsupported_image_extension",
        )

    try:
        value.seek(0)
        with Image.open(value) as image:
            image_format = image.format
            width, height = image.size
            image.verify()

        if image_format not in ALLOWED_IMAGE_FORMATS:
            raise ValidationError(
                "Upload a JPEG, PNG or WebP image.",
                code="unsupported_image_format",
            )

        if width > MAX_PRODUCT_IMAGE_DIMENSION or height > MAX_PRODUCT_IMAGE_DIMENSION:
            raise ValidationError(
                "Product images must not exceed 8000 pixels on either side.",
                code="image_dimensions_too_large",
            )
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValidationError(
            "Upload a valid image. The file is corrupted or is not an image.",
            code="invalid_image",
        )
    finally:
        try:
            value.seek(0)
        except (AttributeError, OSError, ValueError):
            pass
