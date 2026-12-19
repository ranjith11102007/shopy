"""Admin configuration for the SHOPY catalogue."""

import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import path
from django.utils.html import format_html
from PIL import Image, UnidentifiedImageError

from import_export import fields, resources, widgets
from import_export.admin import ImportExportModelAdmin

from .forms import ProductAdminForm, ZipImportConfirmForm, ZipImportForm
from .models import PRODUCT_PLACEHOLDER, Category, Product, _unique_slug
from .validators import (
    ALLOWED_IMAGE_FORMATS,
    MAX_PRODUCT_IMAGE_DIMENSION,
    MAX_PRODUCT_IMAGE_SIZE,
)
from .zip_import import (
    MAX_ZIP_UPLOAD_BYTES,
    ZipImportError,
    build_preview,
    execute_import,
    parse_zip_file,
)

ZIP_IMPORT_TEMP_ROOT = Path(tempfile.gettempdir()) / "shopy-zip-imports"
ZIP_JOB_SESSION_KEY = "shopy_zip_import_job"
ZIP_RESULT_SESSION_KEY = "shopy_zip_import_result"
ZIP_JOB_MAX_AGE_SECONDS = 60 * 60


class ProductResource(resources.ModelResource):
    """Resource for importing/exporting Product data.

    Category is matched by name (not ID) so CSV can use readable names.
    Slug is optional - the model auto-generates a unique slug on save.
    image_url is optional: when provided (http/https), the image is downloaded
    and saved to the product during a real import (skipped during dry-run preview).
    """

    category = fields.Field(
        column_name="category",
        attribute="category",
        widget=widgets.ForeignKeyWidget(Category, field="name"),
    )
    image_url = fields.Field(column_name="image_url", attribute="image_url", readonly=True)

    class Meta:
        model = Product
        import_id_fields = ("name",)
        skip_unchanged = False
        report_skipped = True
        fields = (
            "name",
            "price",
            "description",
            "stock_quantity",
            "is_active",
            "category",
            "slug",
            "image_url",
        )

    def dehydrate_image_url(self, instance):
        """Export the current image URL/name (no secrets)."""
        if not getattr(instance, "image", None):
            return ""
        try:
            return instance.image.url
        except Exception:
            return instance.image.name or ""

    def before_import_row(self, row, **kwargs):
        # Normalize common header/blank cases; keep CSV backward compatible.
        if row is None:
            return
        if "image_url" in row and isinstance(row["image_url"], str):
            row["image_url"] = row["image_url"].strip()
        # Allow blank slug/stock/is_active to fall back to model defaults.
        for key in ("slug", "image_url"):
            if key in row and row[key] == "":
                row[key] = None

    def before_save_instance(self, instance, row, **kwargs):
        """Validate and stash image URL for real import; never download on dry-run."""
        url = ""
        if row:
            url = (row.get("image_url") or "").strip()
        instance._import_image_url = url or None

        # Category is matched by name for convenience.
        if row:
            category_value = row.get("category")
            if isinstance(category_value, str) and category_value.strip():
                name = category_value.strip()
                category = Category.objects.filter(name__iexact=name).first()
                if category is None:
                    category = Category.objects.filter(slug__iexact=name).first()
                if category is None:
                    raise ValueError(
                        f"Category '{name}' was not found. Import categories first (match by name)."
                    )
                instance.category = category

        # Validate numeric/required fields with friendly errors.
        if row and row.get("price") not in (None, ""):
            try:
                price = Decimal(str(row.get("price")).strip())
            except (InvalidOperation, ValueError):
                raise ValueError(f"Invalid price '{row.get('price')}'. Use a number like 25.00.")
            if price <= 0:
                raise ValueError("Price must be greater than zero.")
            instance.price = price

        if row and row.get("stock_quantity") not in (None, ""):
            try:
                stock = int(str(row.get("stock_quantity")).strip())
            except (TypeError, ValueError):
                raise ValueError(f"Invalid stock_quantity '{row.get('stock_quantity')}'. Use a whole number.")
            if stock < 0:
                raise ValueError("stock_quantity cannot be negative.")
            instance.stock_quantity = stock

        # If URL provided, do a lightweight validation now (actual download happens after save on real import).
        if instance._import_image_url:
            _validate_image_url_format(instance._import_image_url)

    def after_save_instance(self, instance, row, **kwargs):
        """Download and attach image after a real (non-dry-run) save."""
        url = getattr(instance, "_import_image_url", None)
        if not url:
            return
        if self._is_dry_run(kwargs):
            return

        try:
            filename, content = _download_product_image(url, instance)
            # Save image through Django storage (B2 in production).
            instance.image.save(filename, content, save=True)
        except ValueError as exc:
            # Show a clear per-row error in the admin import preview/confirm screen.
            raise ValueError(f"image_url: {exc}") from exc






def _validate_image_url_format(url: str) -> None:
    """Validate an image URL string without making network requests."""
    if not isinstance(url, str) or not url.strip():
        return
    value = url.strip()
    if not (value.startswith("http://") or value.startswith("https://")):
        raise ValueError("image_url must start with http:// or https://")
    # Basic sanity; actual content validated after download.
    if len(value) > 1000:
        raise ValueError("image_url is too long.")


def _download_product_image(url: str, instance) -> tuple[str, ContentFile]:
    """Download and validate a product image from a public URL.

    The file is fully read into memory with a hard size cap and validated with
    Pillow before being saved through Django's storage backend.
    """
    _validate_image_url_format(url)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SHOPY-Product-Import/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            content_type = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            data = resp.read(MAX_PRODUCT_IMAGE_SIZE + 1)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
        raise ValueError(f"Could not download image_url: {exc}") from exc

    if len(data) > MAX_PRODUCT_IMAGE_SIZE:
        raise ValueError("Downloaded image is larger than 5 MB.")

    try:
        with Image.open(BytesIO(data)) as image:
            image_format = (image.format or "").upper()
            width, height = image.size
            image.verify()
        # reopen for load check
        with Image.open(BytesIO(data)) as image:
            image.load()
            image_format = (image.format or image_format or "").upper()
            width, height = image.size
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("image_url did not return a valid JPEG, PNG, or WebP image.") from exc

    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise ValueError("Only JPEG, PNG, or WebP images are supported for image_url.")
    if width > MAX_PRODUCT_IMAGE_DIMENSION or height > MAX_PRODUCT_IMAGE_DIMENSION:
        raise ValueError("Image dimensions are too large (max 8000px per side).")

    format_to_ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
    ext = format_to_ext.get(image_format)
    if not ext:
        # fallback by content-type
        ct_ext = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
        }.get(content_type)
        ext = ct_ext or ".jpg"

    base = getattr(instance, "slug", None) or _unique_slug(instance, getattr(instance, "name", "product") or "product")
    filename = f"{base}-{uuid4().hex[:8]}{ext}"
    return filename, ContentFile(data)
class CategoryResource(resources.ModelResource):
    """Resource for importing/exporting Category data.

    Categories are matched by name so re-importing the same CSV updates
    existing categories instead of creating duplicates.
    """

    class Meta:
        model = Category
        import_id_fields = ("name",)
        skip_unchanged = False
        report_skipped = True
        fields = ("name", "slug")

    def before_import_row(self, row, **kwargs):
        if row is None:
            return
        if row.get("slug") == "":
            row["slug"] = None


@admin.register(Category)
class CategoryAdmin(ImportExportModelAdmin):
    resource_class = CategoryResource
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
    change_list_template = "admin/products/product/change_list.html"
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

    # ------------------------------------------------------------------
    # Universal ZIP import (categories + products + images)
    # ------------------------------------------------------------------
    @staticmethod
    def _job_dir(token: str) -> Path:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", token or ""):
            raise ZipImportError("The import session is invalid. Upload the ZIP again.")
        return ZIP_IMPORT_TEMP_ROOT / token

    @staticmethod
    def _cleanup_job(request) -> None:
        job = request.session.pop(ZIP_JOB_SESSION_KEY, None)
        if job and job.get("token"):
            shutil.rmtree(ProductAdmin._job_dir(job["token"]), ignore_errors=True)

    @staticmethod
    def _cleanup_stale_jobs() -> None:
        try:
            ZIP_IMPORT_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
            now = time.time()
            for child in ZIP_IMPORT_TEMP_ROOT.iterdir():
                if child.is_dir() and now - child.stat().st_mtime > ZIP_JOB_MAX_AGE_SECONDS:
                    shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass

    @staticmethod
    def _save_upload(uploaded) -> tuple[str, Path]:
        token = str(uuid4())
        job_dir = ProductAdmin._job_dir(token)
        job_dir.mkdir(parents=True, exist_ok=True)
        target = job_dir / "upload.zip"
        written = 0
        try:
            with target.open("wb") as destination:
                for chunk in uploaded.chunks():
                    written += len(chunk)
                    if written > MAX_ZIP_UPLOAD_BYTES:
                        raise ZipImportError("The ZIP file is too large (maximum 25 MB).")
                    destination.write(chunk)
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        return token, target

    def _has_import_permission(self, request) -> bool:
        return (
            request.user.has_perm("products.add_category")
            and request.user.has_perm("products.add_product")
            and request.user.has_perm("products.change_product")
        )

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "import-zip/",
                self.admin_site.admin_view(self.import_zip_view),
                name="products_product_import_zip",
            ),
        ]
        return custom_urls + urls

    def import_zip_view(self, request):
        if not self._has_import_permission(request):
            raise PermissionDenied

        self._cleanup_stale_jobs()
        result = request.session.pop(ZIP_RESULT_SESSION_KEY, None)
        preview = None
        confirm_form = None
        form = ZipImportForm()

        if request.method == "POST":
            action = request.POST.get("action", "preview")

            if action == "cancel":
                self._cleanup_job(request)
                messages.info(request, "ZIP import cancelled. No changes were made.")
                return redirect("admin:products_product_import_zip")

            if action == "confirm":
                job = request.session.get(ZIP_JOB_SESSION_KEY)
                confirm_form = ZipImportConfirmForm(request.POST)
                if not job or not confirm_form.is_valid():
                    messages.error(request, "The import session expired. Upload the ZIP again.")
                    self._cleanup_job(request)
                    return redirect("admin:products_product_import_zip")

                if confirm_form.cleaned_data["token"] != job.get("token"):
                    messages.error(request, "The import session does not match. Upload the ZIP again.")
                    self._cleanup_job(request)
                    return redirect("admin:products_product_import_zip")

                try:
                    target = self._job_dir(job["token"]) / "upload.zip"
                    if not target.exists():
                        raise ZipImportError("The uploaded ZIP is no longer available.")
                    parsed = parse_zip_file(target)
                    result = execute_import(parsed)
                    messages.success(
                        request,
                        "ZIP import finished. See the import summary below.",
                    )
                except ZipImportError as exc:
                    messages.error(request, str(exc))
                    result = None
                finally:
                    self._cleanup_job(request)

                if result is not None:
                    request.session[ZIP_RESULT_SESSION_KEY] = result
                return redirect("admin:products_product_import_zip")

            form = ZipImportForm(request.POST, request.FILES)
            if form.is_valid():
                token = None
                try:
                    token, target = self._save_upload(form.cleaned_data["zip_file"])
                    parsed = parse_zip_file(target)
                    preview = build_preview(parsed)
                except ZipImportError as exc:
                    if token:
                        shutil.rmtree(self._job_dir(token), ignore_errors=True)
                    messages.error(request, str(exc))
                    form.add_error(None, str(exc))
                else:
                    job = {
                        "token": token,
                        "name": form.cleaned_data["zip_file"].name,
                        "preview": preview,
                    }
                    request.session[ZIP_JOB_SESSION_KEY] = job
                    if preview["can_import"]:
                        confirm_form = ZipImportConfirmForm(initial={"token": token})
                    else:
                        self._cleanup_job(request)
                        messages.error(
                            request,
                            "The ZIP has validation errors. Fix them and upload it again.",
                        )

        context = {
            **self.admin_site.each_context(request),
            "title": "Import products from ZIP",
            "form": form,
            "preview": preview,
            "confirm_form": confirm_form,
            "job": request.session.get(ZIP_JOB_SESSION_KEY),
            "result": result,
            "opts": Product._meta,
        }
        return render(request, "admin/products/product/import_zip.html", context)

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