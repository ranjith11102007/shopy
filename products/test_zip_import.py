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

    def test_missing_image_fails_only_that_row(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[
                    product_row("Found", "Cat", "found"),
                    product_row("Missing", "Cat", "missing", "nope.png"),
                ],
            )
        )
        summary = execute_import(parsed)
        self.assertEqual(summary["products_created"], 1)
        self.assertEqual(summary["products_failed"], 1)
        self.assertTrue(Product.objects.filter(slug="found").exists())
        self.assertFalse(Product.objects.filter(slug="missing").exists())
        self.assertTrue(any("not found in the ZIP" in e for e in summary["errors"]))

    def test_invalid_image_is_reported_and_not_imported(self):
        parsed = self.parse(
            build_zip(
                categories=[["Cat", "cat"]],
                products=[product_row("Bad", "Cat", "bad", "broken.png")],
                images={"broken.png": b"this is not an image"},
            )
        )
        self.assertFalse(build_preview(parsed)["can_import"])
        self.assertTrue(any("broken.png" in e for e in parsed.errors))
        summary = execute_import(parsed)
        self.assertEqual(summary["products_failed"], 1)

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

    def test_admin_requires_superuser_permission(self):
        user = get_user_model().objects.create_user(
            username="limited", password="not-a-real-password", is_staff=True
        )
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
