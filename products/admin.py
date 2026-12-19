"""Admin configuration for the SHOPY catalogue."""
from import_export import resources
from import_export.admin import ImportExportModelAdmin

from django.contrib import admin
from django.db.models import Count, Q
from django.templatetags.static import static
from django.utils.html import format_html

from .forms import ProductAdminForm
from .models import PRODUCT_PLACEHOLDER, Category, Product


class ProductResource(resources.ModelResource):
    """Resource for importing/exporting Product data.

    Category is matched by name (not ID) so CSV can use readable names.
    Slug is optional — the model auto-generates a unique slug on save.
    """

    class Meta:
        model = Product
        fields = (
            "name",
            "price",
            "description",
            "stock_quantity",
            "is_active",
            "category",
            "slug",
        )


class CategoryResource(resources.ModelResource):
    """Resource for importing/exporting Category data."""

    class Meta:
        model = Category
        fields = ("name", "slug")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "active_products", "created_at")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset.annotate(
            active_products=Count(
                "products",
                filter=Q(products__is_active=True),
            )
        )

    @admin.display(description="Active products", ordering="active_products")
    def active_products(self, obj):
        return obj.active_products


@admin.register(Product)
class ProductAdmin(ImportExportModelAdmin):
    form = ProductAdminForm
    resource_class = ProductResource
    list_display = (
        "image_preview",
        "name",
        "category",
        "price",
        "stock_quantity",
        "availability",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "category", "created_at")
    list_display_links = ("name",)
    list_editable = ("stock_quantity", "is_active")
    search_fields = ("name", "slug", "category__name", "description")
    list_select_related = ("category",)
    list_per_page = 25
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("image_preview", "created_at", "updated_at")

    fieldsets = (
        (
            "Product information",
            {
                "fields": (
                    "name",
                    "slug",
                    "category",
                    "description",
                )
            },
        ),
        (
            "Pricing and stock",
            {
                "fields": (
                    "price",
                    "stock_quantity",
                    "is_active",
                )
            },
        ),
        (
            "Product image",
            {
                "fields": ("image", "image_preview"),
                "description": (
                    "Upload a JPEG, PNG or WebP image up to 5 MB. "
                    "An 8000-pixel maximum applies to either side."
                ),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

    class Media:
        css = {"all": ("products/css/admin_product.css",)}

    @admin.display(description="Preview")
    def image_preview(self, obj):
        return format_html(
            '<img class="shopy-admin-thumb" src="{}" alt="{}" '
            'onerror="this.onerror=null;this.src=\'{}\';">',
            obj.image_url,
            obj.name,
            static(PRODUCT_PLACEHOLDER),
        )

    @admin.display(description="Availability", ordering="stock_quantity")
    def availability(self, obj):
        if not obj.in_stock:
            return "Out of stock"
        if obj.is_low_stock:
            return f"Low stock ({obj.stock_quantity})"
        return "In stock"