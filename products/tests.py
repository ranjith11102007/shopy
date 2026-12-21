"""Tests for the SHOPY product catalogue (Phase 2)."""

import io
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .forms import ProductAdminForm
from .models import Category, Product
from .validators import MAX_PRODUCT_IMAGE_DIMENSION, MAX_PRODUCT_IMAGE_SIZE

User = get_user_model()

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="shopy-test-media-")


def tearDownModule():
    shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)


def image_bytes(image_format="PNG", size=(80, 60), colour=(108, 60, 233)):
    """Return a real image as bytes for upload tests."""
    buffer = io.BytesIO()
    image = Image.new("RGB", size, colour)
    image.save(buffer, format=image_format)
    return buffer.getvalue()


def image_upload(name="product.png", image_format="PNG", **kwargs):
    content_types = {
        "JPEG": "image/jpeg",
        "PNG": "image/png",
        "WEBP": "image/webp",
    }
    return SimpleUploadedFile(
        name,
        image_bytes(image_format, **kwargs),
        content_type=content_types[image_format],
    )


def make_product(category, name, price="19.99", stock=10, is_active=True):
    return Product.objects.create(
        name=name,
        category=category,
        description=f"Description for {name}.",
        price=Decimal(price),
        stock_quantity=stock,
        is_active=is_active,
    )


class CategoryModelTests(TestCase):
    def test_category_creation_generates_slug_and_timestamps(self):
        category = Category.objects.create(
            name="Home & Living",
            description="Comfort and decor.",
        )

        self.assertEqual(category.slug, "home-living")
        self.assertEqual(str(category), "Home & Living")
        self.assertIsNotNone(category.created_at)
        self.assertIsNotNone(category.updated_at)
        self.assertIn("?category=home-living", category.get_absolute_url())

    def test_category_slug_is_unique_for_similar_names(self):
        first = Category.objects.create(name="Home & Living")
        second = Category.objects.create(name="Home  Living")

        self.assertEqual(first.slug, "home-living")
        self.assertEqual(second.slug, "home-living-2")

    def test_category_slug_accepts_and_normalises_explicit_value(self):
        category = Category.objects.create(
            name="Books",
            slug="Books and Reading",
        )

        self.assertEqual(category.slug, "books-and-reading")


class ProductModelTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Electronics")

    def test_product_creation_generates_unique_slug(self):
        first = make_product(self.category, "Wireless Headphones")
        second = make_product(self.category, "Wireless Headphones")

        self.assertEqual(first.slug, "wireless-headphones")
        self.assertEqual(second.slug, "wireless-headphones-2")
        self.assertEqual(str(first), "Wireless Headphones")
        self.assertTrue(first.is_active)
        self.assertEqual(first.category, self.category)
        self.assertEqual(
            first.get_absolute_url(),
            reverse("products:product_detail", kwargs={"slug": first.slug}),
        )

    def test_product_price_must_be_positive(self):
        product = Product(
            name="Zero Price",
            category=self.category,
            description="Invalid price.",
            price=Decimal("0.00"),
            stock_quantity=1,
        )
        with self.assertRaises(ValidationError) as context:
            product.full_clean()
        self.assertIn("price", context.exception.message_dict)

    def test_product_negative_price_is_invalid(self):
        product = Product(
            name="Negative Price",
            category=self.category,
            description="Invalid price.",
            price=Decimal("-5.00"),
            stock_quantity=1,
        )
        with self.assertRaises(ValidationError) as context:
            product.full_clean()
        self.assertIn("price", context.exception.message_dict)

    def test_product_stock_cannot_be_negative(self):
        product = Product(
            name="Negative Stock",
            category=self.category,
            description="Invalid stock.",
            price=Decimal("10.00"),
            stock_quantity=-2,
        )
        with self.assertRaises(ValidationError) as context:
            product.full_clean()
        self.assertIn("stock_quantity", context.exception.message_dict)

    def test_missing_image_uses_static_placeholder(self):
        product = make_product(self.category, "No Image Product")

        self.assertFalse(product.image)
        self.assertEqual(
            product.image_url,
            settings.STATIC_URL + "img/product-placeholder.svg",
        )

    def test_stock_availability_labels(self):
        out_of_stock = make_product(self.category, "Sold Out", stock=0)
        low_stock = make_product(self.category, "Low Stock", stock=3)
        in_stock = make_product(self.category, "Plenty", stock=20)

        self.assertEqual(out_of_stock.availability_label, "Out of stock")
        self.assertEqual(low_stock.availability_label, "Only 3 left")
        self.assertEqual(in_stock.availability_label, "In stock")


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ProductImageValidationTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Fashion")

    def form_data(self):
        return {
            "name": "Uploaded Product",
            "category": self.category.pk,
            "description": "A product with an uploaded image.",
            "price": "49.99",
            "stock_quantity": "4",
            "is_active": "on",
        }

    def test_valid_jpeg_png_and_webp_uploads_are_accepted(self):
        formats = (
            ("JPEG", "photo.jpg"),
            ("PNG", "photo.png"),
            ("WEBP", "photo.webp"),
        )
        for image_format, filename in formats:
            with self.subTest(image_format=image_format):
                form = ProductAdminForm(
                    data=self.form_data(),
                    files={"image": image_upload(filename, image_format)},
                )
                self.assertTrue(form.is_valid(), form.errors)
                product = form.save()
                self.assertTrue(product.image.name.startswith("products/"))
                self.assertTrue(
                    (Path(settings.MEDIA_ROOT) / product.image.name).exists()
                )
                product.delete()

    def test_corrupted_image_is_rejected(self):
        form = ProductAdminForm(
            data=self.form_data(),
            files={
                "image": SimpleUploadedFile(
                    "broken.jpg",
                    b"this is definitely not an image",
                    content_type="image/jpeg",
                )
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)

    def test_svg_upload_is_rejected(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="5" height="5"/></svg>'
        form = ProductAdminForm(
            data=self.form_data(),
            files={
                "image": SimpleUploadedFile(
                    "vector.svg",
                    svg,
                    content_type="image/svg+xml",
                )
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)

    def test_image_over_five_megabytes_is_rejected(self):
        oversized = image_bytes("PNG") + b"\x00" * (MAX_PRODUCT_IMAGE_SIZE + 1)
        form = ProductAdminForm(
            data=self.form_data(),
            files={
                "image": SimpleUploadedFile(
                    "huge.png",
                    oversized,
                    content_type="image/png",
                )
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)
        self.assertIn("5 MB", " ".join(form.errors["image"]))

    def test_image_with_oversized_dimensions_is_rejected(self):
        oversized = image_upload(
            "wide.png",
            "PNG",
            size=(MAX_PRODUCT_IMAGE_DIMENSION + 1, 1),
        )
        form = ProductAdminForm(
            data=self.form_data(),
            files={"image": oversized},
        )

        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)
        self.assertIn("8000 pixels", " ".join(form.errors["image"]))

    def test_valid_image_with_disallowed_extension_is_rejected(self):
        form = ProductAdminForm(
            data=self.form_data(),
            files={"image": image_upload("photo.gif", "PNG")},
        )

        self.assertFalse(form.is_valid())
        self.assertIn("image", form.errors)

    def test_product_can_be_saved_without_an_image(self):
        form = ProductAdminForm(data=self.form_data())

        self.assertTrue(form.is_valid(), form.errors)
        product = form.save()
        self.assertFalse(product.image)
        self.assertTrue(product.image_url.endswith("product-placeholder.svg"))


class HomepageTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(
            name="Beauty",
            description="Skincare and self-care.",
        )

    def test_homepage_responds_and_handles_empty_catalogue(self):
        Category.objects.all().delete()
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your World.")
        self.assertContains(response, "Shop now")
        self.assertContains(response, "No categories yet")

    def test_homepage_displays_real_categories_and_active_products_only(self):
        active = make_product(self.category, "Active Serum")
        inactive = make_product(
            self.category,
            "Hidden Serum",
            is_active=False,
        )
        make_product(self.category, "Sold Out Serum", stock=0)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.category.name)
        self.assertContains(response, "Active Serum")
        self.assertContains(response, "Sold Out Serum")
        self.assertNotContains(response, inactive.name)
        self.assertEqual(response.context["total_products"], 2)
        self.assertEqual(response.context["category_count"], 1)

    def test_empty_category_is_shown_without_products(self):
        Product.objects.all().delete()

        response = self.client.get(reverse("home"))

        self.assertContains(response, self.category.name)
        self.assertContains(response, "No products yet")

    def test_promo_slider_uses_real_featured_products(self):
        make_product(self.category, "Slider Serum", price="120.00", stock=4)

        response = self.client.get(reverse("home"))

        self.assertContains(response, "data-promo-slider")
        self.assertContains(response, "data-promo-slide")
        self.assertContains(response, "Slider Serum")
        self.assertContains(response, "₹120.00")
        self.assertNotContains(response, "fake offer")


class CatalogueViewTests(TestCase):
    def setUp(self):
        self.electronics = Category.objects.create(name="Electronics")
        self.fashion = Category.objects.create(name="Fashion")
        self.phone = make_product(
            self.electronics,
            "Smart Phone",
            price="500.00",
            stock=8,
        )
        self.laptop = make_product(
            self.electronics,
            "Studio Laptop",
            price="1200.00",
            stock=3,
        )
        self.shirt = make_product(
            self.fashion,
            "Cotton Shirt",
            price="40.00",
            stock=0,
        )

    def test_catalogue_responds_and_lists_active_products(self):
        response = self.client.get(reverse("products:product_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Shop all products")
        self.assertContains(response, self.phone.name)
        self.assertContains(response, self.laptop.name)
        self.assertContains(response, self.shirt.name)
        self.assertEqual(response.context["total_results"], 3)

    def test_inactive_products_are_hidden_from_catalogue(self):
        hidden = make_product(
            self.electronics,
            "Secret Prototype",
            is_active=False,
        )

        response = self.client.get(reverse("products:product_list"))

        self.assertNotContains(response, hidden.name)
        self.assertNotIn(hidden, response.context["products"])

    def test_category_filter_limits_results(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"category": self.electronics.slug},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.phone.name)
        self.assertContains(response, self.laptop.name)
        self.assertNotContains(response, self.shirt.name)
        self.assertEqual(response.context["selected_category"], self.electronics)

    def test_unknown_category_shows_empty_state(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"category": "does-not-exist"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["category_not_found"])
        self.assertContains(response, "could not find that category")

    def test_price_band_filters_products(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"price": "1000_2000"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.laptop.name)
        self.assertNotContains(response, self.phone.name)
        self.assertNotContains(response, self.shirt.name)
        self.assertEqual(response.context["price_band"], "1000_2000")

    def test_invalid_price_band_is_ignored(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"price": "not-a-band"},
        )

        self.assertEqual(response.context["price_band"], "")
        self.assertEqual(response.context["total_results"], 3)

    def test_min_and_max_price_filters_products(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"min_price": "100", "max_price": "600"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.phone.name)
        self.assertNotContains(response, self.laptop.name)
        self.assertNotContains(response, self.shirt.name)
        self.assertEqual(response.context["total_results"], 1)
        self.assertEqual(response.context["min_price"], "100")
        self.assertEqual(response.context["max_price"], "600")

    def test_unsafe_price_inputs_are_ignored(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"min_price": "not-a-number", "max_price": "-50"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["min_price"], "")
        self.assertEqual(response.context["max_price"], "")
        self.assertEqual(response.context["total_results"], 3)

    def test_reversed_price_range_is_normalised(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"min_price": "600", "max_price": "100"},
        )

        self.assertEqual(response.context["min_price"], "100")
        self.assertEqual(response.context["max_price"], "600")
        self.assertEqual(response.context["total_results"], 1)

    def test_active_filter_chips_expose_safe_remove_links(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"category": self.electronics.slug, "min_price": "100", "page": "2"},
        )

        chips = response.context["active_filters"]
        self.assertEqual(len(chips), 2)

        category_chip = next(chip for chip in chips if chip["label"] == "Category")
        price_chip = next(chip for chip in chips if chip["label"] == "Min price")

        self.assertNotIn("page=", category_chip["remove_url"])
        self.assertIn("min_price=100", category_chip["remove_url"])
        self.assertIn("category=", price_chip["remove_url"])
        self.assertNotIn("min_price=", price_chip["remove_url"])
        self.assertContains(response, "Clear all")

    def test_results_render_under_toolbar_beside_filters(self):
        response = self.client.get(reverse("products:product_list"))
        content = response.content.decode()

        self.assertContains(response, 'class="container shop-page-layout"')
        self.assertContains(response, 'class="shop-main"')
        self.assertContains(response, 'id="shop-filter-form"')
        self.assertContains(response, 'form="shop-filter-form"')
        self.assertNotContains(response, "shop-filter-layout")

        toolbar_position = content.index('id="shop-filter-form"')
        results_position = content.index("Catalogue results")
        self.assertLess(toolbar_position, results_position)

    def test_product_cards_expose_quick_view_data(self):
        response = self.client.get(reverse("products:product_list"))

        self.assertContains(response, "data-quick-view-modal")
        self.assertContains(response, 'data-name="%s"' % self.phone.name)
        self.assertContains(response, 'data-in-stock="1"')
        self.assertContains(response, 'data-in-stock="0"')
        self.assertContains(
            response,
            'data-cart-url="%s"' % reverse("cart:add", args=[self.phone.pk]),
        )
        self.assertContains(response, "Quick view")

    def test_in_stock_filter_hides_sold_out_products(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"in_stock": "1"},
        )

        self.assertContains(response, self.phone.name)
        self.assertContains(response, self.laptop.name)
        self.assertNotContains(response, self.shirt.name)
        self.assertTrue(response.context["in_stock_only"])

    def test_product_search_is_case_insensitive(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"q": "smart"},
        )

        self.assertContains(response, self.phone.name)
        self.assertNotContains(response, self.laptop.name)
        self.assertNotContains(response, self.shirt.name)
        self.assertEqual(response.context["query"], "smart")

    def test_price_sorting_low_to_high(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"sort": "price_asc"},
        )

        prices = [product.price for product in response.context["products"]]
        self.assertEqual(prices, sorted(prices))
        self.assertEqual(prices[0], Decimal("40.00"))

    def test_price_sorting_high_to_low(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"sort": "price_desc"},
        )

        prices = [product.price for product in response.context["products"]]
        self.assertEqual(prices, sorted(prices, reverse=True))
        self.assertEqual(prices[0], Decimal("1200.00"))

    def test_newest_sorting_puts_latest_product_first(self):
        newest = make_product(self.electronics, "Newest Device", price="10.00")

        response = self.client.get(
            reverse("products:product_list"),
            {"sort": "newest"},
        )

        self.assertEqual(response.context["products"][0], newest)

    def test_search_category_and_sort_work_together(self):
        older = make_product(
            self.electronics,
            "Budget Tablet",
            price="100.00",
        )
        newer = make_product(
            self.electronics,
            "Pro Tablet",
            price="900.00",
        )
        make_product(self.fashion, "Tablet Sleeve", price="25.00")

        response = self.client.get(
            reverse("products:product_list"),
            {
                "q": "tablet",
                "category": self.electronics.slug,
                "sort": "price_desc",
            },
        )

        results = list(response.context["products"])
        self.assertEqual(results, [newer, older])
        self.assertEqual(response.context["sort"], "price_desc")

    def test_pagination_splits_the_catalogue(self):
        for number in range(10):
            make_product(
                self.electronics,
                f"Paged Product {number}",
                price=f"{number + 1}.00",
            )

        first_page = self.client.get(reverse("products:product_list"))
        second_page = self.client.get(
            reverse("products:product_list"),
            {"page": 2},
        )

        self.assertEqual(len(first_page.context["products"]), 9)
        self.assertEqual(second_page.context["page_obj"].number, 2)
        self.assertEqual(len(second_page.context["products"]), 4)
        self.assertContains(first_page, "Next")

    def test_pagination_preserves_search_and_filter_parameters(self):
        for number in range(10):
            make_product(
                self.electronics,
                f"Searchable Device {number}",
                price=f"{number + 10}.00",
            )

        response = self.client.get(
            reverse("products:product_list"),
            {"q": "Searchable", "sort": "price_asc"},
        )

        self.assertContains(response, "q=Searchable")
        self.assertContains(response, "sort=price_asc")

    def test_empty_search_shows_reset_link(self):
        response = self.client.get(
            reverse("products:product_list"),
            {"q": "nothing-matches-this"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No products found")
        self.assertContains(response, "Reset search")
        self.assertContains(
            response,
            f'href="{reverse("products:product_list")}"',
            html=False,
        )

    def test_empty_catalogue_shows_useful_message(self):
        Product.objects.all().delete()

        response = self.client.get(reverse("products:product_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No products found")
        self.assertContains(response, "There are no active products")


class ProductDetailViewTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Sports")
        self.other_category = Category.objects.create(name="Books")
        self.product = make_product(
            self.category,
            "Trail Running Shoe",
            price="1299.00",
            stock=6,
        )

    def test_active_product_detail_renders(self):
        response = self.client.get(self.product.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, "₹1,299.00")
        self.assertContains(response, self.product.description)
        self.assertContains(response, self.category.name)
        self.assertContains(response, "In stock")
        self.assertContains(response, "Back to shop")

    def test_inactive_product_detail_is_not_accessible(self):
        hidden = make_product(
            self.category,
            "Hidden Product",
            is_active=False,
        )

        response = self.client.get(hidden.get_absolute_url())

        self.assertEqual(response.status_code, 404)

    def test_related_products_are_from_same_category(self):
        related = make_product(self.category, "Running Sock", price="25.00")
        unrelated = make_product(
            self.other_category,
            "Unrelated Novel",
            price="15.00",
        )

        response = self.client.get(self.product.get_absolute_url())

        self.assertContains(response, related.name)
        self.assertNotContains(response, unrelated.name)
        self.assertEqual(
            list(response.context["related_products"]),
            [related],
        )

    def test_detail_without_image_uses_placeholder(self):
        response = self.client.get(self.product.get_absolute_url())

        self.assertContains(response, "product-placeholder.svg")

    def test_lightbox_markup_uses_real_product_image(self):
        response = self.client.get(self.product.get_absolute_url())

        self.assertContains(response, "data-lightbox-trigger")
        self.assertContains(response, "data-lightbox hidden")
        self.assertContains(response, self.product.image_url)

    def test_recently_viewed_products_are_session_based(self):
        earlier = make_product(self.category, "Earlier Trail Sock", price="25.00")

        self.client.get(earlier.get_absolute_url())
        response = self.client.get(self.product.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recently viewed")
        self.assertIn(earlier, response.context["recently_viewed_products"])
        self.assertNotIn(self.product, response.context["recently_viewed_products"])
        self.assertEqual(
            self.client.session["shopy_recently_viewed"][0],
            self.product.pk,
        )

    def test_unknown_product_slug_returns_404(self):
        response = self.client.get(
            reverse("products:product_detail", kwargs={"slug": "missing"})
        )

        self.assertEqual(response.status_code, 404)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class CatalogueAdminTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Home")
        self.product = make_product(self.category, "Desk Lamp", price="35.00")
        self.admin_user = User.objects.create_superuser(
            username="phase2admin",
            email="phase2admin@example.com",
            password="Adm1nPass!2026",
        )
        self.client.force_login(self.admin_user)

    def test_models_are_registered_in_admin(self):
        self.assertIn(Category, admin.site._registry)
        self.assertIn(Product, admin.site._registry)

    def test_product_changelist_displays_and_searches_products(self):
        response = self.client.get(
            reverse("admin:products_product_changelist"),
            {"q": "Desk"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.product.name)
        self.assertContains(response, self.category.name)

    def test_product_changelist_filters_by_category_and_availability(self):
        other_category = Category.objects.create(name="Garden")
        inactive = make_product(
            self.category,
            "Retired Floor Lamp",
            price="15.00",
            is_active=False,
        )
        other = make_product(other_category, "Garden Hose", price="22.00")

        by_category = self.client.get(
            reverse("admin:products_product_changelist"),
            {"category__id__exact": self.category.pk},
        )
        self.assertContains(by_category, self.product.name)
        self.assertContains(by_category, inactive.name)
        self.assertNotContains(by_category, other.name)

        by_active = self.client.get(
            reverse("admin:products_product_changelist"),
            {"is_active__exact": "0"},
        )
        self.assertContains(by_active, inactive.name)
        self.assertNotContains(by_active, self.product.name)

    def test_product_add_page_loads(self):
        response = self.client.get(reverse("admin:products_product_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Product image")

    def test_admin_can_add_product_with_uploaded_image(self):
        response = self.client.post(
            reverse("admin:products_product_add"),
            {
                "name": "Uploaded Desk Clock",
                "slug": "",
                "category": self.category.pk,
                "description": "A clock uploaded through the SHOPY admin.",
                "price": "59.99",
                "stock_quantity": "7",
                "is_active": "on",
                "image": image_upload("clock.png"),
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        product = Product.objects.get(name="Uploaded Desk Clock")
        self.assertTrue(product.image.name.startswith("products/"))
        self.assertTrue((Path(settings.MEDIA_ROOT) / product.image.name).exists())

    def test_admin_can_open_change_and_delete_pages(self):
        change_response = self.client.get(
            reverse("admin:products_product_change", args=[self.product.pk])
        )
        delete_response = self.client.get(
            reverse("admin:products_product_delete", args=[self.product.pk])
        )

        self.assertEqual(change_response.status_code, 200)
        self.assertEqual(delete_response.status_code, 200)
        self.assertContains(change_response, "Desk Lamp")

    def test_admin_can_delete_a_product(self):
        product = make_product(self.category, "Disposable Item", price="9.00")

        response = self.client.post(
            reverse("admin:products_product_delete", args=[product.pk]),
            {"post": "yes"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())

    def test_category_admin_add_and_delete_work(self):
        add_response = self.client.get(reverse("admin:products_category_add"))
        self.assertEqual(add_response.status_code, 200)

        category = Category.objects.create(name="Temporary Category")
        delete_response = self.client.post(
            reverse("admin:products_category_delete", args=[category.pk]),
            {"post": "yes"},
        )

        self.assertEqual(delete_response.status_code, 302)
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())
