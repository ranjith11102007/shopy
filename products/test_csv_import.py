"""Tests for CSV product import with optional image URLs."""

import io
import shutil
import tempfile
from unittest.mock import patch

from django.test import TestCase, override_settings
from PIL import Image
from tablib import Dataset

from .admin import ProductResource
from .models import Category, Product


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "blue").save(buffer, format="PNG")
    return buffer.getvalue()


class FakeResponse(io.BytesIO):
    headers = {"Content-Type": "image/png"}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="shopy-test-media-csv-")


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ProductResourceImageUrlTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.category = Category.objects.create(name="Fashion", slug="fashion")

    def dataset(self, row):
        dataset = Dataset()
        dataset.headers = [
            "name",
            "price",
            "description",
            "stock_quantity",
            "category",
            "slug",
            "image_url",
        ]
        dataset.append(row)
        return dataset

    def test_import_without_image_url_still_works(self):
        result = ProductResource().import_data(
            self.dataset(
                [
                    "Wallet",
                    "25.00",
                    "A wallet",
                    "5",
                    "Fashion",
                    "",
                    "",
                ]
            ),
            dry_run=False,
            raise_errors=True,
        )
        self.assertFalse(result.has_errors())
        product = Product.objects.get(name="Wallet")
        self.assertEqual(product.category, self.category)
        self.assertEqual(product.slug, "wallet")
        self.assertFalse(product.image.name)

    @patch("products.admin.urllib.request.urlopen")
    def test_import_downloads_and_saves_image(self, urlopen):
        urlopen.return_value = FakeResponse(png_bytes())
        result = ProductResource().import_data(
            self.dataset(
                [
                    "Photo Wallet",
                    "25.00",
                    "A wallet",
                    "5",
                    "Fashion",
                    "",
                    "https://example.com/wallet.png",
                ]
            ),
            dry_run=False,
            raise_errors=True,
        )
        self.assertFalse(result.has_errors())
        product = Product.objects.get(name="Photo Wallet")
        self.assertTrue(product.image.name.startswith("products/"))
        self.assertTrue(product.image.name.endswith(".png"))

    @patch("products.admin.urllib.request.urlopen")
    def test_dry_run_does_not_download_image(self, urlopen):
        result = ProductResource().import_data(
            self.dataset(
                [
                    "Preview Wallet",
                    "25.00",
                    "A wallet",
                    "5",
                    "Fashion",
                    "",
                    "https://example.com/wallet.png",
                ]
            ),
            dry_run=True,
            raise_errors=True,
        )
        self.assertFalse(result.has_errors())
        urlopen.assert_not_called()
