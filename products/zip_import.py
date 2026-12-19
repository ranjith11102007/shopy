"""Safe, dynamic ZIP-based category/product/image importer for SHOPY.

The importer is deliberately generic: category names, product names and image
filenames all come from the uploaded ZIP. Nothing is hardcoded.

Products are matched using the existing unique ``slug`` field. A blank slug is
resolved by an unambiguous existing product name; ambiguous matches are
reported instead of silently overwriting a product.

Image handling is outcome-based: the summary reflects what actually happened to
each ImageField (saved, replaced, skipped or failed), not merely what the CSV
claimed. A failed image is reported per product and never rolls back the
product data itself.

Images may be referenced explicitly in ``image_url``. When that column is blank,
the importer automatically assigns the next unused image from the ZIP, in a
deterministic natural-sorted order (image2 before image10). Explicitly
referenced files are reserved first, so an image is never handed to two
products automatically.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import re
import socket
import stat
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.text import slugify
from PIL import Image

from .models import Category, Product
from .validators import (
    ALLOWED_IMAGE_EXTENSIONS,
    MAX_PRODUCT_IMAGE_SIZE,
    validate_product_image,
)

MAX_ZIP_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_ZIP_ENTRIES = 250
MAX_ZIP_TOTAL_UNCOMPRESSED = 100 * 1024 * 1024
MAX_ZIP_ENTRY_UNCOMPRESSED = 10 * 1024 * 1024
MAX_ZIP_COMPRESSION_RATIO = 200
MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PATH_LENGTH = 500
HTTPS_TIMEOUT_SECONDS = 15
MAX_HTTPS_REDIRECTS = 3

REDIRECT_CODES = {301, 302, 303, 307, 308}
PIL_FORMAT_TO_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
CATEGORY_HEADERS = ("name", "slug")
PRODUCT_HEADERS = (
    "name",
    "price",
    "description",
    "stock_quantity",
    "category",
    "slug",
    "image_url",
)


class ZipImportError(Exception):
    """Raised for a whole-ZIP problem (bad file, invalid structure, etc.)."""


class ZipImportRowError(Exception):
    """Raised for a single-row problem; that row is skipped safely."""


@dataclass
class ParsedZip:
    """Validated, in-memory representation of an uploaded ZIP."""

    categories: list[dict] = field(default_factory=list)
    products: list[dict] = field(default_factory=list)
    images: dict[str, bytes] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class ImageOutcome:
    """What actually happened to one product's ImageField."""

    status: str  # saved | replaced | skipped | failed
    image_name: str = ""
    error: str = ""


@dataclass
class ProductOutcome:
    """Result of importing one product row, including its image outcome."""

    status: str  # created | updated | skipped
    image: ImageOutcome
    error: str = ""


def natural_sort_key(value: str) -> tuple:
    """Return a deterministic key where ``image2`` sorts before ``image10``."""
    tokens = re.split(r"(\d+)", value.casefold())
    return tuple(
        (1, int(token), "") if token.isdigit() else (0, 0, token)
        for token in tokens
    )


@dataclass(frozen=True)
class _ImageSource:
    data: bytes
    name: str
    local_name: str = ""


class _ImageAssigner:
    """Reserve explicit images and hand out the rest once, in natural order."""

    def __init__(self, images: dict[str, bytes]):
        self.images = images
        self.image_index = _build_image_index(images)
        self.ordered = sorted(images, key=lambda name: (natural_sort_key(name), name))
        self.reserved: set[str] = set()
        self.attached: set[str] = set()

    def reserve_explicit(self, rows: list[dict]) -> None:
        """Claim locally referenced images before automatic assignment starts."""
        for row in rows:
            image_url = row.get("image_url", "")
            if not image_url or image_url.casefold().startswith("https://"):
                continue
            try:
                name = _locate_local_image(image_url, self.images, self.image_index)
            except ZipImportRowError:
                # The row itself reports this error during the real import.
                continue
            self.reserved.add(name)

    def resolve_explicit(self, image_url: str) -> _ImageSource:
        if image_url.casefold().startswith("https://"):
            data = _download_https_image(image_url)
            name = PurePosixPath(urlparse(image_url).path).name or "product-image.jpg"
            return _ImageSource(data, name)
        name = _locate_local_image(image_url, self.images, self.image_index)
        self.reserved.add(name)
        return _ImageSource(self.images[name], name, name)

    def next_auto(self) -> _ImageSource | None:
        for name in self.ordered:
            if name not in self.reserved:
                self.reserved.add(name)
                return _ImageSource(self.images[name], name, name)
        return None

    def mark_attached(self, source: _ImageSource) -> None:
        if source.local_name:
            self.attached.add(source.local_name)

    def unused(self) -> list[str]:
        return [name for name in self.ordered if name not in self.attached]


class _NoRedirectHandler(HTTPRedirectHandler):
    """Let the importer validate each redirect target manually."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def parse_zip_file(path) -> ParsedZip:
    """Read and validate a ZIP file without extracting it to the filesystem."""
    if not zipfile.is_zipfile(path):
        raise ZipImportError("The uploaded file is not a valid ZIP archive.")

    parsed = ParsedZip()
    raw: dict[str, bytes] = {}
    total_uncompressed = 0

    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ZipImportError(
                    f"The ZIP contains too many entries (max {MAX_ZIP_ENTRIES})."
                )

            for info in infos:
                _validate_zip_member(info)
                if info.file_size > MAX_ZIP_ENTRY_UNCOMPRESSED:
                    raise ZipImportError(
                        f" '{info.filename}' is larger than the per-file limit."
                    )
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_ZIP_TOTAL_UNCOMPRESSED:
                    raise ZipImportError("The ZIP is too large when uncompressed.")

                data = archive.read(info)
                if len(data) > MAX_ZIP_ENTRY_UNCOMPRESSED:
                    raise ZipImportError(
                        f" '{info.filename}' is larger than the per-file limit."
                    )

                name = _normalize_zip_name(info.filename)
                if name in raw:
                    raise ZipImportError(f"The ZIP contains duplicate entries: {name}.")
                raw[name] = data
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise ZipImportError(f"Could not read the ZIP file: {exc}") from exc

    categories_data = raw.pop("categories.csv", None)
    products_data = raw.pop("products.csv", None)
    if products_data is None:
        raise ZipImportError("products.csv is required in the ZIP.")

    if categories_data is not None:
        parsed.categories = _normalize_category_rows(
            _parse_csv(categories_data, "categories.csv", CATEGORY_HEADERS, parsed)
        )

    parsed.products = _normalize_product_rows(
        _parse_csv(products_data, "products.csv", PRODUCT_HEADERS, parsed)
    )

    for name, data in raw.items():
        if _is_archive_noise(name):
            continue
        suffix = PurePosixPath(name).suffix.lower()
        if suffix not in ALLOWED_IMAGE_EXTENSIONS:
            parsed.warnings.append(
                f"{name}: skipped (not a JPG, JPEG, PNG or WebP file)."
            )
            continue
        try:
            validate_product_image(ContentFile(data, name=name))
        except ValidationError as exc:
            # A stray bad file must not block the whole import. If a product
            # actually references it, that row reports a failed image instead.
            parsed.warnings.append(
                f"{name}: skipped, invalid image ({'; '.join(exc.messages)})."
            )
            continue
        parsed.images[name] = data

    if not parsed.images:
        parsed.warnings.append("No local image files were found in the ZIP.")

    return parsed


def _preview_image_plan(parsed: ParsedZip) -> list[str]:
    """Simulate assignment order without changing the database or the job."""
    assigner = _ImageAssigner(parsed.images)
    assigner.reserve_explicit(parsed.products)
    plan: list[str] = []
    for row in parsed.products:
        if row["image_url"]:
            plan.append(row["image_url"])
            continue
        source = assigner.next_auto()
        plan.append(source.name if source else "(none available)")
    return plan


def build_preview(parsed: ParsedZip) -> dict:
    """Return a JSON-serializable preview of a validated ZIP."""
    plan = _preview_image_plan(parsed)
    return {
        "categories": [
            {"name": row["name"], "slug": row["slug"] or "(generated)"}
            for row in parsed.categories
        ],
        "products": [
            {
                "name": row["name"],
                "category": row["category"],
                "slug": row["slug"] or "(generated)",
                "image_url": row["image_url"] or "(none)",
                "assigned_image": plan[index],
            }
            for index, row in enumerate(parsed.products)
        ],
        "category_count": len(parsed.categories),
        "product_count": len(parsed.products),
        "image_count": len(parsed.images),
        "image_order": _ImageAssigner(parsed.images).ordered,
        "warnings": parsed.warnings,
        "errors": parsed.errors,
        "can_import": not parsed.errors,
    }


def execute_import(parsed: ParsedZip) -> dict:
    """Import a validated ZIP, reporting the real outcome of every image."""
    summary = {
        "categories_created": 0,
        "categories_reused": 0,
        "products_created": 0,
        "products_updated": 0,
        "products_skipped": 0,
        "products_failed": 0,
        "images_saved": 0,
        "images_replaced": 0,
        "images_skipped": 0,
        "images_failed": 0,
        "images_unused": 0,
        "unused_images": [],
        "errors": [],
    }

    assigner = _ImageAssigner(parsed.images)
    assigner.reserve_explicit(parsed.products)

    for index, row in enumerate(parsed.categories, start=1):
        try:
            with transaction.atomic():
                _, created = _get_or_create_category(row)
            if created:
                summary["categories_created"] += 1
            else:
                summary["categories_reused"] += 1
        except Exception as exc:  # noqa: BLE001 - reported to the admin user
            summary["errors"].append(f"categories.csv row {index}: {_error_text(exc)}")

    for index, row in enumerate(parsed.products, start=1):
        label = f"products.csv row {index} ({row['name']})"
        try:
            outcome = _import_product_row(row, assigner)
        except ZipImportRowError as exc:
            summary["products_failed"] += 1
            if row["image_url"]:
                summary["images_failed"] += 1
            summary["errors"].append(f"{label}: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 - reported to the admin user
            summary["products_failed"] += 1
            if row["image_url"]:
                summary["images_failed"] += 1
            summary["errors"].append(f"{label}: {_error_text(exc)}")
            continue

        if outcome.status == "created":
            summary["products_created"] += 1
        elif outcome.status == "updated":
            summary["products_updated"] += 1
        else:
            summary["products_skipped"] += 1

        image = outcome.image
        if image.status == "saved":
            summary["images_saved"] += 1
        elif image.status == "replaced":
            summary["images_replaced"] += 1
        elif image.status == "skipped":
            summary["images_skipped"] += 1
        elif image.status == "failed":
            summary["images_failed"] += 1
            summary["errors"].append(f"{label}: {image.error}")

    unused = assigner.unused()
    summary["images_unused"] = len(unused)
    summary["unused_images"] = unused
    return summary


def _error_text(exc: Exception) -> str:
    messages = getattr(exc, "messages", None)
    if messages:
        return "; ".join(str(message) for message in messages)
    return str(exc) or exc.__class__.__name__


def _validate_zip_member(info: zipfile.ZipInfo) -> None:
    name = info.filename
    if not name or "\x00" in name or len(name) > MAX_IMAGE_PATH_LENGTH:
        raise ZipImportError("The ZIP contains an invalid entry name.")

    if info.flag_bits & 0x1:
        raise ZipImportError("Encrypted ZIP entries are not supported.")

    mode = info.external_attr >> 16
    if mode and stat.S_ISLNK(mode):
        raise ZipImportError("Symbolic links in ZIP files are not supported.")

    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ZipImportError("Absolute paths are not allowed in the ZIP.")

    if any(part == ".." for part in PurePosixPath(normalized).parts):
        raise ZipImportError("Parent-directory paths are not allowed in the ZIP.")

    if info.compress_size > 0:
        ratio = info.file_size / info.compress_size
        if ratio > MAX_ZIP_COMPRESSION_RATIO:
            raise ZipImportError("The ZIP contains a suspiciously compressed file.")


def _normalize_zip_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ZipImportError("Absolute paths are not allowed in the ZIP.")
    if any(part == ".." for part in PurePosixPath(normalized).parts):
        raise ZipImportError("Parent-directory paths are not allowed in the ZIP.")
    return normalized


def _normalize_relative_image_path(value: str) -> str:
    normalized = value.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ZipImportRowError("image_url must be a relative ZIP path or an HTTPS URL.")
    if any(part == ".." for part in PurePosixPath(normalized).parts):
        raise ZipImportRowError("image_url cannot use parent-directory paths.")
    if not normalized:
        raise ZipImportRowError("image_url is empty.")
    return normalized


def _canonical_path_key(value: str) -> str:
    """Canonical lookup key for a ZIP path or a CSV image_url value."""
    normalized = value.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return unquote(normalized).casefold()


def _is_archive_noise(name: str) -> bool:
    parts = PurePosixPath(name).parts
    if any(part == "__MACOSX" for part in parts):
        return True
    basename = parts[-1] if parts else ""
    return basename.startswith("._") or basename in {".DS_Store", "Thumbs.db"}


def _build_image_index(images: dict[str, bytes]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for name in images:
        index.setdefault(_canonical_path_key(name), []).append(name)
    return index


def _parse_csv(
    data: bytes, filename: str, required: tuple[str, ...], parsed: ParsedZip
) -> list[dict]:
    if len(data) > MAX_CSV_BYTES:
        raise ZipImportError(f"{filename} is too large.")

    try:
        text = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        raw_headers = reader.fieldnames
        if not raw_headers:
            raise ZipImportError(f"{filename} has no header row.")

        headers = [header.strip() for header in raw_headers]
        if len(set(headers)) != len(headers):
            raise ZipImportError(f"{filename} has duplicate headers.")
        reader.fieldnames = headers

        missing = [header for header in required if header not in headers]
        if missing:
            raise ZipImportError(
                f"{filename} is missing required headers: {', '.join(missing)}."
            )
        extra = [header for header in headers if header not in required]
        if extra:
            parsed.warnings.append(
                f"{filename}: ignored extra headers: {', '.join(extra)}."
            )

        rows: list[dict] = []
        for row in reader:
            if None in row:
                raise ZipImportError(
                    f"{filename} row {reader.line_num} has too many columns."
                )
            rows.append({header: (row.get(header) or "").strip() for header in headers})
    except UnicodeDecodeError as exc:
        raise ZipImportError(f"{filename} must be UTF-8 encoded.") from exc
    except csv.Error as exc:
        raise ZipImportError(f"Could not read {filename}: {exc}") from exc

    return rows


def _normalize_category_rows(rows: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for index, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        if not name:
            raise ZipImportError(f"categories.csv row {index}: name is required.")

        slug = row.get("slug", "").strip()
        if slug:
            slug = slugify(slug)
            if not slug:
                raise ZipImportError(
                    f"categories.csv row {index}: slug is not valid."
                )
        normalized.append({"name": name, "slug": slug})
    return normalized


def _normalize_product_rows(rows: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for index, row in enumerate(rows, start=2):
        name = row.get("name", "").strip()
        if not name:
            raise ZipImportError(f"products.csv row {index}: name is required.")

        category = row.get("category", "").strip()
        if not category:
            raise ZipImportError(f"products.csv row {index}: category is required.")

        description = row.get("description", "").strip()
        if not description:
            raise ZipImportError(f"products.csv row {index}: description is required.")

        try:
            price = Decimal(row.get("price", "").strip())
        except (InvalidOperation, ValueError) as exc:
            raise ZipImportError(
                f"products.csv row {index}: price must be a valid number."
            ) from exc
        if not price.is_finite() or price <= 0:
            raise ZipImportError(
                f"products.csv row {index}: price must be greater than zero."
            )

        try:
            stock = int(row.get("stock_quantity", "").strip())
        except (TypeError, ValueError) as exc:
            raise ZipImportError(
                f"products.csv row {index}: stock_quantity must be a whole number."
            ) from exc
        if stock < 0:
            raise ZipImportError(
                f"products.csv row {index}: stock_quantity cannot be negative."
            )

        slug = row.get("slug", "").strip()
        if slug:
            slug = slugify(slug)
            if not slug:
                raise ZipImportError(f"products.csv row {index}: slug is not valid.")

        image_url = row.get("image_url", "").strip()
        if image_url:
            if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", image_url):
                if not image_url.casefold().startswith("https://"):
                    raise ZipImportError(
                        f"products.csv row {index}: only HTTPS image URLs are supported."
                    )
                _validate_https_url_shape(image_url)
            else:
                image_url = _normalize_relative_image_path(image_url)
                suffix = PurePosixPath(unquote(image_url)).suffix.lower()
                if suffix not in ALLOWED_IMAGE_EXTENSIONS:
                    raise ZipImportError(
                        f"products.csv row {index}: image_url must point to a JPG, JPEG, PNG or WebP image."
                    )

        normalized.append(
            {
                "name": name,
                "category": category,
                "description": description,
                "price": price,
                "stock_quantity": stock,
                "slug": slug,
                "image_url": image_url,
            }
        )
    return normalized


def _get_or_create_category(row: dict) -> tuple[Category, bool]:
    name = row["name"]
    slug = row.get("slug", "")

    existing = Category.objects.filter(name__exact=name).first()
    if existing is None:
        existing = Category.objects.filter(name__iexact=name).first()
    if existing is None and slug:
        existing = Category.objects.filter(slug=slug).first()
        if existing is not None and existing.name.casefold() != name.casefold():
            raise ZipImportRowError(
                f"slug '{slug}' belongs to another category: {existing.name}."
            )

    if existing is not None:
        return existing, False

    category = Category(name=name, slug=slug)
    category.save()
    return category, True


def _resolve_category(name: str) -> Category:
    category = Category.objects.filter(name__exact=name).first()
    if category is None:
        category = Category.objects.filter(name__iexact=name).first()
    if category is None:
        category = Category.objects.filter(slug=slugify(name)).first()
    if category is None:
        raise ZipImportRowError(
            f"Category '{name}' does not exist. Add it in categories.csv or create it first."
        )
    return category


def _match_product(row: dict) -> tuple[Product, bool]:
    name = row["name"]
    slug = row.get("slug", "")
    queryset = Product.objects.select_for_update()

    if slug:
        product = queryset.filter(slug=slug).first()
        if product is not None:
            return product, False

        matches = list(queryset.filter(name__iexact=name)[:2])
        if len(matches) == 1:
            raise ZipImportRowError(
                f"Product '{name}' already exists with slug '{matches[0].slug}'. "
                "Use that slug to update it, or choose a different product name."
            )
        if len(matches) > 1:
            raise ZipImportRowError(
                f"Multiple products named '{name}' exist. Provide a slug to identify the product."
            )
        return Product(name=name, slug=slug), True

    matches = list(queryset.filter(name__iexact=name)[:2])
    if len(matches) == 1:
        return matches[0], False
    if len(matches) > 1:
        raise ZipImportRowError(
            f"Multiple products named '{name}' exist. Provide a slug to identify the product."
        )
    return Product(name=name), True


def _import_product_row(row: dict, assigner: _ImageAssigner) -> ProductOutcome:
    """Save one product and attach its explicit or automatically assigned image."""
    image_url = row.get("image_url", "")
    orphan_name = ""
    pending_delete: tuple[object, str] | None = None

    def store_image(product: Product, created: bool, source: _ImageSource) -> ImageOutcome:
        nonlocal orphan_name, pending_delete
        extension = _detect_image_extension(source.data, source.name)
        safe_filename = f"{product.slug or 'product'}-{uuid4().hex[:10]}{extension}"
        content = ContentFile(source.data, name=safe_filename)
        validate_product_image(content)
        content.seek(0)

        previous = "" if created else product.image.name
        product.image.save(safe_filename, content, save=False)
        orphan_name = product.image.name
        product.save(update_fields=["image"])

        stored_name = product.image.name
        if not stored_name or not product.image.storage.exists(stored_name):
            raise ZipImportRowError("storage did not confirm the saved image")
        orphan_name = ""

        assigner.mark_attached(source)
        status = "replaced" if previous else "saved"
        if previous and previous != stored_name:
            pending_delete = (product.image.storage, previous)
        return ImageOutcome(status, stored_name)

    def fail_image(label: str, exc: Exception) -> ImageOutcome:
        nonlocal orphan_name
        if orphan_name:
            try:
                Product._meta.get_field("image").storage.delete(orphan_name)
            except Exception:  # noqa: BLE001 - best effort
                pass
            orphan_name = ""
        return ImageOutcome("failed", error=f"{label}: {_error_text(exc)}")

    try:
        with transaction.atomic():
            category = _resolve_category(row["category"])
            product, created = _match_product(row)

            tracked = ("name", "category_id", "description", "price", "stock_quantity")
            original = {name: getattr(product, name) for name in tracked}
            product.name = row["name"]
            product.category = category
            product.description = row["description"]
            product.price = row["price"]
            product.stock_quantity = row["stock_quantity"]

            if product.pk is None:
                product.save()
            else:
                changed = [
                    name for name in tracked if getattr(product, name) != original[name]
                ]
                if changed:
                    product.save(update_fields=changed)

            if image_url:
                # Explicit paths (and HTTPS URLs) always win.
                try:
                    with transaction.atomic():
                        source = assigner.resolve_explicit(image_url)
                        image_outcome = store_image(product, created, source)
                except Exception as exc:  # noqa: BLE001 - reported per product
                    image_outcome = fail_image(f"image '{image_url}'", exc)
            else:
                source = assigner.next_auto()
                if source is None:
                    # No replacement available: keep any existing image.
                    image_outcome = ImageOutcome("skipped")
                else:
                    try:
                        with transaction.atomic():
                            image_outcome = store_image(product, created, source)
                    except Exception as exc:  # noqa: BLE001 - reported per product
                        image_outcome = fail_image(
                            f"auto-assigned image '{source.name}'", exc
                        )

        # Only after the outer transaction commits remove a replaced file.
        if pending_delete is not None:
            storage, name = pending_delete
            try:
                storage.delete(name)
            except Exception:  # noqa: BLE001 - cleanup is best-effort
                pass

        return ProductOutcome("created" if created else "updated", image_outcome)
    except Exception:
        if orphan_name:
            try:
                Product._meta.get_field("image").storage.delete(orphan_name)
            except Exception:  # noqa: BLE001 - best effort
                pass
        raise


def _resolve_image(
    image_url: str, images: dict[str, bytes], image_index: dict[str, list[str]]
) -> tuple[bytes, str]:
    """Resolve an explicit image reference (kept as a small public helper)."""
    if image_url.casefold().startswith("https://"):
        data = _download_https_image(image_url)
        path = PurePosixPath(urlparse(image_url).path).name or "product-image.jpg"
        return data, path

    name = _locate_local_image(image_url, images, image_index)
    return images[name], name


def _locate_local_image(
    image_url: str, images: dict[str, bytes], image_index: dict[str, list[str]]
) -> str:
    """Find the ZIP entry for an explicit relative image path."""
    normalized = _normalize_relative_image_path(image_url)
    key = _canonical_path_key(normalized)

    # 1) Exact normalized path (case-insensitive, separators and ./ normalized).
    matches = sorted(image_index.get(key, []))
    if matches:
        return matches[0]

    # 2) Suffix match: CSV path is the tail of a deeper ZIP path.
    matches = sorted(
        name for name in images if _canonical_path_key(name).endswith("/" + key)
    )
    if matches:
        return matches[0]

    # 3) Basename match for arbitrary folder names.
    basename = PurePosixPath(key).name
    matches = sorted(
        name
        for name in images
        if PurePosixPath(_canonical_path_key(name)).name == basename
    )
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ZipImportRowError(
            f"image_url '{image_url}' is ambiguous; use the full relative path."
        )
    raise ZipImportRowError(f"Image '{image_url}' was not found in the ZIP.")


def _detect_image_extension(data: bytes, fallback_name: str) -> str:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = (image.format or "").upper()
    except Exception as exc:  # noqa: BLE001 - Pillow errors vary
        raise ZipImportRowError("the image file is not a valid image") from exc

    extension = PIL_FORMAT_TO_EXT.get(image_format)
    if extension:
        return extension

    fallback = PurePosixPath(unquote(fallback_name)).suffix.lower()
    if fallback in ALLOWED_IMAGE_EXTENSIONS:
        return fallback
    raise ZipImportRowError("only JPG, JPEG, PNG and WebP images are supported")


def _validate_https_url_shape(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.casefold() != "https":
        raise ZipImportRowError("image_url must use HTTPS.")
    if not parsed.hostname:
        raise ZipImportRowError("image_url has no hostname.")
    if parsed.username or parsed.password:
        raise ZipImportRowError("image_url must not include credentials.")
    if parsed.port not in (None, 443):
        raise ZipImportRowError("image_url must use the standard HTTPS port.")


def _assert_public_host(hostname: str) -> None:
    try:
        if ipaddress.ip_address(hostname).is_global:
            return
        raise ZipImportRowError(f"image_url host '{hostname}' is not public.")
    except ValueError:
        pass

    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ZipImportRowError(f"Could not resolve image_url host '{hostname}'.") from exc

    if not infos:
        raise ZipImportRowError(f"Could not resolve image_url host '{hostname}'.")

    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise ZipImportRowError(f"Could not validate image_url host '{hostname}'.")
        if not ip.is_global:
            raise ZipImportRowError(f"image_url host '{hostname}' is not public.")


def _download_https_image(url: str) -> bytes:
    _validate_https_url_shape(url)
    opener = build_opener(_NoRedirectHandler())
    current = url

    for _ in range(MAX_HTTPS_REDIRECTS + 1):
        _validate_https_url_shape(current)
        _assert_public_host(urlparse(current).hostname or "")
        request = Request(
            current,
            headers={
                "User-Agent": "SHOPY-ZIP-Product-Import/1.0",
                "Accept": "image/jpeg,image/png,image/webp",
            },
        )

        try:
            with opener.open(request, timeout=HTTPS_TIMEOUT_SECONDS) as response:
                status = getattr(response, "status", None) or response.getcode()
                if status in REDIRECT_CODES:
                    location = response.headers.get("Location")
                    if not location:
                        raise ZipImportRowError("image_url redirect has no destination.")
                    current = urljoin(current, location)
                    continue

                length_header = response.headers.get("Content-Length")
                if length_header:
                    try:
                        if int(length_header) > MAX_PRODUCT_IMAGE_SIZE:
                            raise ZipImportRowError("The downloaded image is too large.")
                    except ValueError:
                        pass

                data = response.read(MAX_PRODUCT_IMAGE_SIZE + 1)
        except HTTPError as exc:
            if exc.code in REDIRECT_CODES and exc.headers.get("Location"):
                current = urljoin(current, exc.headers["Location"])
                continue
            raise ZipImportRowError(
                f"Could not download image_url (HTTP {exc.code})."
            ) from exc
        except (URLError, OSError, TimeoutError, ValueError) as exc:
            raise ZipImportRowError(f"Could not download image_url: {exc}") from exc

        if len(data) > MAX_PRODUCT_IMAGE_SIZE:
            raise ZipImportRowError("The downloaded image is too large.")
        if not data:
            raise ZipImportRowError("The downloaded image is empty.")
        return data

    raise ZipImportRowError("image_url redirected too many times.")
