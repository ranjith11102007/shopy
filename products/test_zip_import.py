"""Tests for the universal, dynamic ZIP product/image importer."""

import csv
import io
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .admin import ProductAdmin
from .models import Category, Product
from .validators import validate_product_image
from .zip_import import (
    ZipImportError,
    ZipImportRowError,
    _assert_public_host,
    _validate_https_url_shape,
    _validate_zip_member,
    build_preview,
    execute_import,
    natural_sort_key,
    parse_zip_file,
)

CATEGORY_HEADERS = ["name", "slug"]
PRODUCT_HEADERS = [
    "name",
    "price",
    "description",
    "stock_quantity",
    "category",
    "slug",
    "image_url",
]

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="shopy-test-media-zip-")
TEST_JOB_ROOT = Path(tempfile.gettempdir()) / f"shopy-zip-imports-test-{uuid4().hex[:8]}"


def png_bytes(color="green", size=(30, 20)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_bytes(color="blue", size=(20, 15)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG")
    return buffer.getvalue()


def webp_bytes(color="red", size=(12, 12)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="WEBP")
    return buffer.getvalue()


def stored_bytes(product):
    with product.image.storage.open(product.image.name, "rb") as handle:
        return handle.read()


def csv_bytes(headers, rows):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def product_row(name, category, slug="", image_url="", price="25.00", stock="5"):
    return [name, price, "A test product description", stock, category, slug, image_url]


def build_zip(categories=None, products=None, images=None, extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        if categories is not None:
            archive.writestr("categories.csv", csv_bytes(CATEGORY_HEADERS, categories))
        if products is not None:
            archive.writestr("products.csv", csv_bytes(PRODUCT_HEADERS, products))
        for name, data in (images or {}).items():
            archive.writestr(name, data)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ZipImporterTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def parse(self, data):
        path = Path(self.tmp.name) / "upload.zip"
        path.write_bytes(data)
        return parse_zip_file(path)

    def parse_and_import(self, data):
        return execute_import(self.parse(data))

    def test_initial_category_and_product_import(self):
        parsed = self.parse(
            build_zip(
                categories=[["Gadgets", "gadgets"], ["Books", "books"]],
                products=[
                    product_row("Orbit Mouse", "Gadgets", "orbit-mouse", "pics/a.png"),
                    product_row("Deep Work", "Books", "deep-work"),
                ],
                images={"pics/a.png": png_bytes()},
            )
        )
        summary = execute_import(parsed)

        self.assertEqual(summary["categories_created"], 2)
        self.assertEqual(summary["products_created"], 2)
        self.assertEqual(summary["products_failed"], 0)
        self.assertEqual(summary["images_saved"], 1)
        self.assertEqual(Category.objects.count(), 2)
        self.assertEqual(Product.objects.count(), 2)

        mouse = Product.objects.get(slug="orbit-mouse")
        self.assertEqual(mouse.category.name, "Gadgets")
        self.assertTrue(Path(mouse.image.name).name.startswith("orbit-mouse-"))
        self.assertTrue(mouse.image.storage.exists(mouse.image.name))

    def test_new_category_and_new_product_created_together(self):
        parsed = self.parse(
            build_zip(
                categories=[["Brand New Category", ""]],
                products=[product_row("Novel Item", "Brand New Category", "novel-item")],
            )
        )
        summary = execute_import(parsed)
        self.assertEqual(summary["categories_created"], 1)
        self.assertEqual(summary["products_created"], 1)
        self.assertTrue(Category.objects.filter(name="Brand New Category").exists())
        self.assertTrue(Product.objects.filter(slug="novel-item").exists())

    def test_add_products_to_existing_category_without_categories_csv(self):
        self.parse_and_import(
            build_zip(
                categories=[["Kitchen", "kitchen"]],
                products=[product_row("Kettle", "Kitchen", "kettle")],
            )
        )
        parsed = self.parse(
            build_zip(products=[product_row("Toaster", "Kitchen", "toaster")])
        )
        summary = execute_import(parsed)

        self.assertEqual(summary["categories_created"], 0)
        self.assertEqual(summary["products_created"], 1)
        self.assertEqual(Category.objects.count(), 1)
        self.assertEqual(Product.objects.count(), 2)
        self.assertEqual(
            Product.objects.get(slug="toaster").category.name, "Kitchen"
        )

    def test_multiple_consecutive_imports_never_delete_older_data(self):
        imports = [
            build_zip(
                categories=[["Alpha", "alpha"]],
                products=[product_row("A1", "Alpha", "a1")],
            ),
            build_zip(
                categories=[["Beta", "beta"]],
                products=[
                    product_row("B1", "Beta", "b1"),
                    product_row("A2", "Alpha", "a2"),
                ],
            ),
            build_zip(
                categories=[["Gamma", "gamma"]],
                products=[product_row("G1", "Gamma", "g1")],
            ),
        ]
        for data in imports:
            self.assertEqual(execute_import(self.parse(data))["products_failed"], 0)

        self.assertEqual(Category.objects.count(), 3)
        self.assertEqual(Product.objects.count(), 4)
        self.assertEqual(
            set(Product.objects.values_list("slug", flat=True)),
            {"a1", "b1", "a2", "g1"},
        )

    def test_arbitrary_image_filenames_and_nested_folders(self):
        weird_name = "odd folder/random-image_42.webp"
        webp = io.BytesIO()
        Image.new("RGB", (12, 12), "red").save(webp, format="WEBP")
        parsed = self.parse(
            build_zip(
                categories=[["Art", "art"]],
                products=[
                    product_row("Canvas", "Art", "canvas", weird_name)
                ],
                images={weird_name: webp.getvalue()},
            )
        )
        summary = execute_import(parsed)
        self.assertEqual(summary["products_failed"], 0)
        canvas = Product.objects.get(slug="canvas")
        self.assertTrue(Path(canvas.image.name).name.startswith("canvas-"))
        self.assertTrue(canvas.image.name.endswith(".webp"))

    def test_exact_relative_path_matching_for_same_basename(self):
        image_a = png_bytes("red")
        image_b = png_bytes("blue")
        parsed = self.parse(
            build_zip(
                categories=[["Mix", "mix"]],
                products=[
                    product_row("First", "Mix", "first", "one/photo.png"),
                    product_row("Second", "Mix", "second", "two/photo.png"),
                ],
                images={"one/photo.png": image_a, "two/photo.png": image_b},
            )
        )
        execute_import(parsed)
        self.assertTrue(
            Path(Product.objects.get(slug="first").image.name).name.startswith("first-")
        )
        self.assertTrue(
            Path(Product.objects.get(slug="second").image.name).name.startswith("second-")
        )

    def test_case_insensitive_nested_path_matching(self):
        summary = self.parse_and_import(
            build_zip(
                categories=[["Style", "style"]],
                products=[
                    product_row(
                        "Shirt", "Style", "shirt", "./Images/Blue Shirt.JPG"
                    )
                ],
                images={"images/blue shirt.jpg": jpeg_bytes()},
            )
        )
        self.assertEqual(summary["images_saved"], 1)
        shirt = Product.objects.get(slug="shirt")
        self.assertTrue(shirt.image.name.endswith(".jpg"))
        self.assertTrue(shirt.image.storage.exists(shirt.image.name))

    def test_suffix_matching_when_zip_has_extra_folder_prefix(self):
        summary = self.parse_and_import(
            build_zip(
                categories=[("Cat", "cat")],
                products=[product_row("Cup", "Cat", "cup", "images/cup.png")],
                images={"uploads/2026/images/cup.png": png_bytes()},
            )
        )
        self.assertEqual(summary["images_saved"], 1)
        self.assertTrue(Product.objects.get(slug="cup").image.name)

    def test_all_supported_image_formats(self):
        webp = io.BytesIO()
        Image.new("RGB", (12, 12), "red").save(webp, format="WEBP")
        formats = {
            "photo.jpg": jpeg_bytes(),
            "photo.jpeg": jpeg_bytes(),
            "photo.png": png_bytes(),
            "photo.webp": webp.getvalue(),
        }
        rows = [
            product_row(f"Item {i}", "Cat", f"item-{i}", name)
            for i, name in enumerate(formats)
        ]
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=rows,
                images=formats,
            )
        )
        self.assertEqual(summary["images_saved"], 4)
        self.assertEqual(summary["images_failed"], 0)
        # JPEG content is normalized to the canonical .jpg extension.
        expected = {".jpg", ".png", ".webp"}
        self.assertEqual(
            {
                Path(product.image.name).suffix
                for product in Product.objects.all()
            },
            expected,
        )
        self.assertEqual(Product.objects.count(), 4)

    def test_archive_noise_does_not_block_import(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Clean", "Cat", "clean", "images/photo.png")],
                images={
                    "images/photo.png": png_bytes(),
                    "__MACOSX/._photo.png": b"not an image",
                    "images/.DS_Store": b"junk",
                },
            )
        )
        self.assertTrue(build_preview(parsed)["can_import"])
        summary = execute_import(parsed)
        self.assertEqual(summary["images_saved"], 1)
        self.assertEqual(summary["images_failed"], 0)
        self.assertTrue(Product.objects.get(slug="clean").image.name)

    def test_image_saved_via_storage_with_public_media_url(self):
        self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Public", "Cat", "public", "photo.png")],
                images={"photo.png": png_bytes()},
            )
        )
        product = Product.objects.get(slug="public")
        self.assertTrue(product.image.name.startswith("products/"))
        self.assertNotIn("\\", product.image.name)
        self.assertFalse(Path(product.image.name).is_absolute())
        self.assertTrue(product.image.storage.exists(product.image.name))
        self.assertIn("products/", product.image.url)

    def test_storage_failure_is_counted_and_reported(self):
        with patch(
            "django.core.files.storage.FileSystemStorage.save",
            side_effect=OSError("storage unavailable"),
        ):
            summary = self.parse_and_import(
                build_zip(
                    categories=[["Cat", "cat"]],
                    products=[product_row("Disk", "Cat", "disk", "photo.png")],
                    images={"photo.png": png_bytes()},
                )
            )
        self.assertEqual(summary["products_created"], 1)
        self.assertEqual(summary["images_failed"], 1)
        self.assertEqual(summary["images_saved"], 0)
        self.assertFalse(Product.objects.get(slug="disk").image.name)
        self.assertTrue(any("Disk" in e for e in summary["errors"]))

    def test_http_image_url_is_rejected_clearly(self):
        with self.assertRaises(ZipImportError) as ctx:
            self.parse(
                build_zip(
                    products=[
                        product_row("Net", "Cat", "net", "http://example.com/a.png")
                    ]
                )
            )
        self.assertIn("only HTTPS image URLs", str(ctx.exception))

    def test_summary_counts_all_image_outcomes(self):
        self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("Existing", "Cat", "existing", "one.png")
                ],
                images={"one.png": png_bytes()},
            )
        )
        summary = self.parse_and_import(
            build_zip(
                products=[
                    product_row("Existing", "Cat", "existing", "two.png"),
                    product_row("Untouched", "Cat", "untouched"),
                    product_row("Broken", "Cat", "broken", "missing.png"),
                    product_row("Fresh", "Cat", "fresh", "three.png"),
                ],
                images={"two.png": png_bytes(), "three.png": png_bytes()},
            )
        )
        self.assertEqual(summary["images_replaced"], 1)
        self.assertEqual(summary["images_skipped"], 1)
        self.assertEqual(summary["images_failed"], 1)
        self.assertEqual(summary["images_saved"], 1)
        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(summary["products_created"], 3)

    def test_image_replacement_when_explicitly_requested(self):
        first = build_zip(
            categories=[["Tech", "tech"]],
            products=[product_row("Phone", "Tech", "phone", "old.png")],
            images={"old.png": png_bytes("red")},
        )
        execute_import(self.parse(first))
        old_image_name = Product.objects.get(slug="phone").image.name

        second = build_zip(
            products=[product_row("Phone", "Tech", "phone", "new.png")],
            images={"new.png": png_bytes("blue")},
        )
        summary = execute_import(self.parse(second))

        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(summary["images_replaced"], 1)
        self.assertEqual(summary["images_saved"], 0)
        phone = Product.objects.get(slug="phone")
        self.assertEqual(Product.objects.count(), 1)
        self.assertNotEqual(phone.image.name, old_image_name)
        self.assertFalse(phone.image.storage.exists(old_image_name))
        self.assertTrue(phone.image.storage.exists(phone.image.name))

    def test_image_preserved_when_image_url_blank_on_update(self):
        self.parse_and_import(
            build_zip(
                categories=[("Home", "home")],
                products=[product_row("Lamp", "Home", "lamp", "lamp.png")],
                images={"lamp.png": png_bytes()},
            )
        )
        original_name = Product.objects.get(slug="lamp").image.name

        summary = execute_import(
            self.parse(
                build_zip(
                    products=[
                        product_row(
                            "Lamp", "Home", "lamp", "", price="99.00", stock="2"
                        )
                    ]
                )
            )
        )
        lamp = Product.objects.get(slug="lamp")
        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(summary["images_skipped"], 1)
        self.assertEqual(lamp.image.name, original_name)
        self.assertEqual(str(lamp.price), "99.00")
        self.assertEqual(lamp.stock_quantity, 2)

    def test_update_existing_product_by_slug_without_duplicate(self):
        self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Widget", "Cat", "widget", price="10.00")],
            )
        )
        summary = execute_import(
            self.parse(
                build_zip(
                    products=[
                        product_row("Widget", "Cat", "widget", price="12.50")
                    ]
                )
            )
        )
        self.assertEqual(summary["products_created"], 0)
        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(str(Product.objects.get(slug="widget").price), "12.50")

    def test_blank_slug_updates_single_unambiguous_name_match(self):
        self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Widget", "Cat", "widget")],
            )
        )
        summary = self.parse_and_import(
            build_zip(
                products=[product_row("Widget", "Cat", "", price="99.00")]
            )
        )
        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(str(Product.objects.get(slug="widget").price), "99.00")

    def test_ambiguous_product_name_is_reported_not_overwritten(self):
        category = Category.objects.create(name="Cat", slug="cat")
        Product.objects.create(
            name="Twin", slug="twin-one", category=category, price=1, description="x"
        )
        Product.objects.create(
            name="Twin", slug="twin-two", category=category, price=1, description="x"
        )

        summary = self.parse_and_import(
            build_zip(
                products=[product_row("Twin", "Cat", "", price="99.00")]
            )
        )
        self.assertEqual(summary["products_failed"], 1)
        self.assertEqual(Product.objects.count(), 2)
        self.assertTrue(any("Multiple products named" in e for e in summary["errors"]))

    def test_duplicate_categories_are_reused(self):
        self.parse_and_import(
            build_zip(categories=[["Duplicate", "duplicate"]], products=[])
        )
        parsed = self.parse(
            build_zip(categories=[["Duplicate", ""], ["duplicate", ""]], products=[])
        )
        summary = execute_import(parsed)
        self.assertEqual(summary["categories_created"], 0)
        self.assertEqual(summary["categories_reused"], 2)
        self.assertEqual(Category.objects.filter(name="Duplicate").count(), 1)

    def test_invalid_csv_headers_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "products.csv",
                csv_bytes(["name", "price"], [["Thing", "5.00"]]),
            )
        with self.assertRaises(ZipImportError) as ctx:
            self.parse(buffer.getvalue())
        self.assertIn("missing required headers", str(ctx.exception))

    def test_invalid_csv_data_rejected(self):
        bad_price = build_zip(products=[product_row("Thing", "Cat", price="abc")])
        with self.assertRaises(ZipImportError):
            self.parse(bad_price)

        bad_stock = build_zip(
            categories=[["Cat", "cat"]],
            products=[product_row("Thing", "Cat", stock="-1")],
        )
        with self.assertRaises(ZipImportError):
            self.parse(bad_stock)

    def test_missing_image_is_reported_without_losing_the_product(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("Found", "Cat", "found", "yes.png"),
                    product_row("Missing", "Cat", "missing", "nope.png"),
                ],
                images={"yes.png": png_bytes()},
            )
        )
        summary = execute_import(parsed)
        self.assertEqual(summary["products_created"], 2)
        self.assertEqual(summary["products_failed"], 0)
        self.assertEqual(summary["images_saved"], 1)
        self.assertEqual(summary["images_failed"], 1)
        self.assertTrue(Product.objects.filter(slug="found").exists())
        missing = Product.objects.get(slug="missing")
        self.assertFalse(missing.image.name)
        self.assertTrue(
            any(
                "Missing" in e and "not found in the ZIP" in e
                for e in summary["errors"]
            )
        )

    def test_invalid_image_is_reported_and_product_still_imported(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Bad", "Cat", "bad", "broken.png")],
                images={"broken.png": b"this is not an image"},
            )
        )
        self.assertTrue(build_preview(parsed)["can_import"])
        self.assertTrue(any("broken.png" in w for w in parsed.warnings))
        summary = execute_import(parsed)
        self.assertEqual(summary["products_created"], 1)
        self.assertEqual(summary["images_failed"], 1)
        self.assertFalse(Product.objects.get(slug="bad").image.name)
        self.assertTrue(any("Bad" in e for e in summary["errors"]))

    def test_invalid_zip_file_rejected(self):
        with self.assertRaises(ZipImportError):
            self.parse(b"not a zip file")

    def test_zip_without_products_csv_rejected(self):
        with self.assertRaises(ZipImportError):
            self.parse(build_zip(categories=[["Cat", "cat"]]))

    def test_path_traversal_entry_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("products.csv", csv_bytes(PRODUCT_HEADERS, []))
            archive.writestr("../evil.png", png_bytes())
        with self.assertRaises(ZipImportError):
            self.parse(buffer.getvalue())

    def test_absolute_path_entry_rejected(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("products.csv", csv_bytes(PRODUCT_HEADERS, []))
            archive.writestr("/tmp/evil.png", png_bytes())
        with self.assertRaises(ZipImportError):
            self.parse(buffer.getvalue())

    def test_zip_bomb_ratio_guard(self):
        info = zipfile.ZipInfo("huge.png")
        info.compress_size = 1
        info.file_size = 10_000
        with self.assertRaises(ZipImportError):
            _validate_zip_member(info)

    def test_symlink_entry_guard(self):
        info = zipfile.ZipInfo("link.png")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ZipImportError):
            _validate_zip_member(info)

    def test_preview_does_not_write_to_database(self):
        parsed = self.parse(
            build_zip(
                categories=[["Future", "future"]],
                products=[product_row("Future Item", "Future", "future-item")],
            )
        )
        preview = build_preview(parsed)
        self.assertTrue(preview["can_import"])
        self.assertEqual(Category.objects.count(), 0)
        self.assertEqual(Product.objects.count(), 0)

    def test_https_image_url_shape_validation(self):
        _validate_https_url_shape("https://cdn.example.com/photo.png")
        for bad in (
            "http://cdn.example.com/photo.png",
            "https://user:pass@cdn.example.com/photo.png",
            "https://cdn.example.com:8443/photo.png",
        ):
            with self.assertRaises(ZipImportRowError):
                _validate_https_url_shape(bad)

    def test_private_and_loopback_hosts_rejected(self):
        for host in ("127.0.0.1", "10.0.0.5", "192.168.1.10", "::1", "localhost"):
            with self.assertRaises(ZipImportRowError):
                _assert_public_host(host)

    def test_https_image_download_is_saved(self):
        with patch("products.zip_import._download_https_image", return_value=png_bytes()):
            parsed = self.parse(
                build_zip(
                    categories=[["Net", "net"]],
                    products=[
                        product_row(
                            "Remote", "Net", "remote",
                            "https://cdn.example.com/photo.png",
                        )
                    ],
                )
            )
            summary = execute_import(parsed)
        self.assertEqual(summary["products_failed"], 0)
        self.assertTrue(Product.objects.get(slug="remote").image.name)

    def test_natural_sort_key_orders_numbers_correctly(self):
        names = ["image10.png", "image2.png", "image1.png", "image11.png"]
        self.assertEqual(
            sorted(names, key=lambda name: (natural_sort_key(name), name)),
            ["image1.png", "image2.png", "image10.png", "image11.png"],
        )

    def test_sequential_auto_assignment_follows_csv_order(self):
        images = {
            "images/image1.png": png_bytes("red"),
            "images/image2.png": png_bytes("blue"),
            "images/image10.png": png_bytes("yellow"),
        }
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("First", "Cat", "first"),
                    product_row("Second", "Cat", "second"),
                    product_row("Third", "Cat", "third"),
                ],
                images=images,
            )
        )
        self.assertEqual(summary["images_saved"], 3)
        self.assertEqual(summary["images_failed"], 0)
        self.assertEqual(summary["images_unused"], 0)
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="first")), images["images/image1.png"]
        )
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="second")),
            images["images/image2.png"],
        )
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="third")),
            images["images/image10.png"],
        )

    def test_explicit_image_is_reserved_before_auto_assignment(self):
        images = {"a.png": png_bytes("red"), "b.png": png_bytes("blue")}
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("Explicit", "Cat", "explicit", "b.png"),
                    product_row("Auto", "Cat", "auto"),
                ],
                images=images,
            )
        )
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(summary["images_unused"], 0)
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="explicit")), images["b.png"]
        )
        self.assertEqual(stored_bytes(Product.objects.get(slug="auto")), images["a.png"])

    def test_auto_assignment_with_nested_folders_and_arbitrary_names(self):
        webp = webp_bytes("green")
        images = {
            "z/deep/photo.webp": webp,
            "a/odd folder/thing.png": png_bytes("purple"),
        }
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("One", "Cat", "one"),
                    product_row("Two", "Cat", "two"),
                ],
                images=images,
            )
        )
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="one")),
            images["a/odd folder/thing.png"],
        )
        self.assertEqual(stored_bytes(Product.objects.get(slug="two")), webp)

    def test_auto_assignment_supports_all_image_formats(self):
        images = {
            "one.jpg": jpeg_bytes(),
            "two.jpeg": jpeg_bytes("green"),
            "three.png": png_bytes(),
            "four.webp": webp_bytes(),
        }
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row(f"Item {i}", "Cat", f"item-{i}") for i in range(1, 5)
                ],
                images=images,
            )
        )
        self.assertEqual(summary["images_saved"], 4)
        self.assertEqual(summary["images_failed"], 0)
        self.assertEqual(
            {
                Path(product.image.name).suffix
                for product in Product.objects.all()
            },
            {".jpg", ".png", ".webp"},
        )
        self.assertTrue(all(product.image.name for product in Product.objects.all()))

    def test_more_products_than_images_leaves_extra_products_without_images(self):
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row(f"Item {i}", "Cat", f"item-{i}") for i in range(1, 5)
                ],
                images={"a.png": png_bytes(), "b.png": png_bytes("blue")},
            )
        )
        self.assertEqual(summary["products_created"], 4)
        self.assertEqual(summary["products_failed"], 0)
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(summary["images_skipped"], 2)
        self.assertEqual(summary["images_failed"], 0)
        self.assertEqual(summary["images_unused"], 0)
        self.assertTrue(Product.objects.get(slug="item-1").image.name)
        self.assertTrue(Product.objects.get(slug="item-2").image.name)
        self.assertFalse(Product.objects.get(slug="item-3").image.name)
        self.assertFalse(Product.objects.get(slug="item-4").image.name)

    def test_more_images_than_products_reports_unused_images(self):
        images = {
            "image1.png": png_bytes(),
            "image2.png": png_bytes("blue"),
            "image3.png": png_bytes("red"),
            "image4.webp": webp_bytes(),
        }
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("One", "Cat", "one"),
                    product_row("Two", "Cat", "two"),
                ],
                images=images,
            )
        )
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(summary["images_unused"], 2)
        self.assertEqual(
            summary["unused_images"], ["image3.png", "image4.webp"]
        )
        self.assertEqual(
            stored_bytes(Product.objects.get(slug="one")), images["image1.png"]
        )

    def test_auto_assignment_replaces_existing_product_image(self):
        first = build_zip(
            categories=[["Tech", "tech"]],
            products=[product_row("Phone", "Tech", "phone", "old.png")],
            images={"old.png": png_bytes("red")},
        )
        self.parse_and_import(first)
        old_name = Product.objects.get(slug="phone").image.name

        summary = self.parse_and_import(
            build_zip(
                products=[product_row("Phone", "Tech", "phone")],
                images={"fresh.png": png_bytes("blue")},
            )
        )
        phone = Product.objects.get(slug="phone")
        self.assertEqual(summary["products_updated"], 1)
        self.assertEqual(summary["images_replaced"], 1)
        self.assertEqual(Product.objects.count(), 1)
        self.assertNotEqual(phone.image.name, old_name)
        self.assertFalse(phone.image.storage.exists(old_name))
        self.assertEqual(stored_bytes(phone), png_bytes("blue"))

    def test_repeated_imports_update_images_without_duplicating_products(self):
        self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("One", "Cat", "one"),
                    product_row("Two", "Cat", "two"),
                ],
                images={"a.png": png_bytes("red"), "b.png": png_bytes("blue")},
            )
        )
        summary = self.parse_and_import(
            build_zip(
                products=[
                    product_row("One", "Cat", "one"),
                    product_row("Two", "Cat", "two"),
                ],
                images={"c.png": png_bytes("yellow"), "d.png": png_bytes("purple")},
            )
        )
        self.assertEqual(summary["products_created"], 0)
        self.assertEqual(summary["products_updated"], 2)
        self.assertEqual(summary["images_replaced"], 2)
        self.assertEqual(Product.objects.count(), 2)
        self.assertEqual(stored_bytes(Product.objects.get(slug="one")), png_bytes("yellow"))
        self.assertEqual(stored_bytes(Product.objects.get(slug="two")), png_bytes("purple"))

    def test_explicit_image_may_be_shared_by_multiple_products(self):
        shared = png_bytes("red")
        summary = self.parse_and_import(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("One", "Cat", "one", "shared.png"),
                    product_row("Two", "Cat", "two", "shared.png"),
                ],
                images={"shared.png": shared},
            )
        )
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(summary["images_unused"], 0)
        self.assertEqual(stored_bytes(Product.objects.get(slug="one")), shared)
        self.assertEqual(stored_bytes(Product.objects.get(slug="two")), shared)

    def test_auto_assignment_storage_failure_is_reported_and_image_unused(self):
        with patch(
            "django.core.files.storage.FileSystemStorage.save",
            side_effect=OSError("storage unavailable"),
        ):
            summary = self.parse_and_import(
                build_zip(
                    categories=[["Cat", "cat"]],
                    products=[product_row("Disk", "Cat", "disk")],
                    images={"photo.png": png_bytes()},
                )
            )
        self.assertEqual(summary["products_created"], 1)
        self.assertEqual(summary["images_failed"], 1)
        self.assertEqual(summary["images_saved"], 0)
        self.assertEqual(summary["images_unused"], 1)
        self.assertFalse(Product.objects.get(slug="disk").image.name)
        self.assertTrue(any("auto-assigned image" in e for e in summary["errors"]))
        self.assertTrue(any("Disk" in e for e in summary["errors"]))

    def test_failed_product_row_reports_its_explicit_image_as_unused(self):
        summary = self.parse_and_import(
            build_zip(
                products=[product_row("Missing Cat", "Unknown", "missing-cat", "x.png")],
                images={"x.png": png_bytes()},
            )
        )
        self.assertEqual(summary["products_failed"], 1)
        self.assertEqual(summary["images_unused"], 1)
        self.assertEqual(summary["unused_images"], ["x.png"])

    def test_preview_shows_expected_assignment_without_consuming_images(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("Explicit", "Cat", "explicit", "b.png"),
                    product_row("Auto", "Cat", "auto"),
                ],
                images={"a.png": png_bytes(), "b.png": png_bytes("blue")},
            )
        )
        preview = build_preview(parsed)
        self.assertEqual(preview["image_order"], ["a.png", "b.png"])
        self.assertEqual(preview["products"][0]["assigned_image"], "b.png")
        self.assertEqual(preview["products"][1]["assigned_image"], "a.png")
        self.assertEqual(build_preview(parsed)["products"], preview["products"])

    def test_https_image_does_not_consume_a_local_image(self):
        with patch("products.zip_import._download_https_image", return_value=png_bytes("red")):
            summary = self.parse_and_import(
                build_zip(
                    categories=[["Cat", "cat"]],
                    products=[
                        product_row(
                            "Remote",
                            "Cat",
                            "remote",
                            "https://cdn.example.com/photo.png",
                        ),
                        product_row("Local", "Cat", "local"),
                    ],
                    images={"a.png": png_bytes("blue")},
                )
            )
        self.assertEqual(summary["images_saved"], 2)
        self.assertEqual(summary["images_unused"], 0)
        self.assertEqual(stored_bytes(Product.objects.get(slug="local")), png_bytes("blue"))

    def test_original_csv_importer_still_works(self):
        from tablib import Dataset

        from .admin import ProductResource

        Category.objects.create(name="Legacy", slug="legacy")
        dataset = Dataset()
        dataset.headers = PRODUCT_HEADERS
        dataset.append(["CSV Item", "30.00", "From CSV", "3", "Legacy", "", ""])
        result = ProductResource().import_data(
            dataset, dry_run=False, raise_errors=True
        )
        self.assertFalse(result.has_errors())
        self.assertTrue(Product.objects.filter(name="CSV Item").exists())


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ZipAdminViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            username="zipadmin", email="zipadmin@example.com", password="not-a-real-password"
        )

    def setUp(self):
        shutil.rmtree(TEST_JOB_ROOT, ignore_errors=True)
        self.addCleanup(lambda: shutil.rmtree(TEST_JOB_ROOT, ignore_errors=True))
        self.url = reverse("admin:products_product_import_zip")

    def test_admin_zip_import_flow(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.user)
        with patch.object(ProductAdmin, "_job_dir", staticmethod(lambda token: TEST_JOB_ROOT / token)):
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Import products from ZIP")

            upload = SimpleUploadedFile(
                "products.zip",
                build_zip(
                    categories=[["ViewCat", "viewcat"]],
                    products=[product_row("ViewProduct", "ViewCat", "viewproduct")],
                ),
                content_type="application/zip",
            )
            response = self.client.post(
                self.url, {"action": "preview", "zip_file": upload}
            )
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Preview")
            self.assertContains(response, "ViewProduct")

            token = self.client.session["shopy_zip_import_job"]["token"]
            response = self.client.post(
                self.url, {"action": "confirm", "token": token}, follow=True
            )
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Import summary")

        self.assertTrue(Category.objects.filter(name="ViewCat").exists())
        self.assertTrue(Product.objects.filter(slug="viewproduct").exists())

    def test_admin_summary_displays_unused_images(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.user)
        with patch.object(
            ProductAdmin, "_job_dir", staticmethod(lambda token: TEST_JOB_ROOT / token)
        ):
            upload = SimpleUploadedFile(
                "products.zip",
                build_zip(
                    categories=[["ViewCat", "viewcat"]],
                    products=[product_row("ViewProduct", "ViewCat", "viewproduct")],
                    images={"a.png": png_bytes(), "unused.png": png_bytes("blue")},
                ),
                content_type="application/zip",
            )
            self.client.post(self.url, {"action": "preview", "zip_file": upload})
            token = self.client.session["shopy_zip_import_job"]["token"]
            response = self.client.post(
                self.url, {"action": "confirm", "token": token}, follow=True
            )

        self.assertContains(response, "Images unused")
        self.assertContains(response, "unused.png")
        self.assertTrue(Product.objects.get(slug="viewproduct").image.name)

    def test_admin_requires_superuser_permission(self):
        user = get_user_model().objects.create_user(
            username="limited", password="not-a-real-password", is_staff=True
        )
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
