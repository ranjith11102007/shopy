"""Catalogue models for the SHOPY marketplace."""

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.templatetags.static import static
from django.urls import reverse
from django.utils.text import slugify

from .validators import validate_product_image

PRODUCT_PLACEHOLDER = "img/product-placeholder.svg"


def _unique_slug(instance, value):
    """Build a safe, unique slug for ``instance`` from ``value``."""
    model = type(instance)
    max_length = model._meta.get_field("slug").max_length
    base_slug = slugify(value)[:max_length] or "item"

    candidate = base_slug
    counter = 2
    while (
        model.objects.filter(slug=candidate)
        .exclude(pk=instance.pk)
        .exists()
    ):
        suffix = f"-{counter}"
        candidate = f"{base_slug[: max_length - len(suffix)]}{suffix}"
        counter += 1
    return candidate


class Category(models.Model):
    """A marketplace category that groups related products."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(
        max_length=140,
        unique=True,
        blank=True,
        help_text="Leave blank to generate a unique slug from the name.",
    )
    description = models.TextField(
        blank=True,
        help_text="A short introduction shown on category cards.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.slug = _unique_slug(self, self.slug or self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return f"{reverse('products:product_list')}?category={self.slug}"


class Product(models.Model):
    """A product listed in the SHOPY catalogue."""

    name = models.CharField(max_length=180)
    slug = models.SlugField(
        max_length=200,
        unique=True,
        blank=True,
        help_text="Leave blank to generate a unique slug from the name.",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    description = models.TextField()
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Price in the marketplace currency. Must be greater than zero.",
    )
    image = models.ImageField(
        upload_to="products/",
        blank=True,
        validators=[validate_product_image],
        help_text="JPEG, PNG or WebP, up to 5 MB. A placeholder is shown when empty.",
    )
    stock_quantity = models.PositiveIntegerField(
        default=0,
        validators=[MinValueValidator(0)],
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Inactive products are hidden from the public catalogue.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=("is_active", "-created_at"),
                name="product_active_created_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="product_price_positive",
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.slug = _unique_slug(self, self.slug or self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("products:product_detail", kwargs={"slug": self.slug})

    @property
    def in_stock(self):
        return self.stock_quantity > 0

    @property
    def is_low_stock(self):
        return 0 < self.stock_quantity <= 5

    @property
    def availability_label(self):
        if not self.in_stock:
            return "Out of stock"
        if self.is_low_stock:
            return f"Only {self.stock_quantity} left"
        return "In stock"

    @property
    def image_url(self):
        if self.image:
            try:
                return self.image.url
            except ValueError:
                pass
        return static(PRODUCT_PLACEHOLDER)
