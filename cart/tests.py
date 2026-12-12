"""Tests for the SHOPY session cart (Phase 3)."""

from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.test import Client, TestCase
from django.urls import reverse

from products.models import Category, Product

from . import cart as cart_service

User = get_user_model()


def make_product(category, name, price="19.99", stock=10, is_active=True):
    return Product.objects.create(
        name=name,
        category=category,
        description=f"Description for {name}.",
        price=Decimal(price),
        stock_quantity=stock,
        is_active=is_active,
    )


class CartServiceTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Cart Tests")
        self.product = make_product(self.category, "Canvas Tote", "19.99", 5)
        self.other = make_product(self.category, "Coffee Mug", "8.50", 3)
        self.session = SessionStore()

    def test_new_cart_is_empty(self):
        self.assertEqual(cart_service.get_cart(self.session), {})
        self.assertEqual(cart_service.cart_count(self.session), 0)

        data = cart_service.build_cart(self.session)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["quantity"], 0)
        self.assertEqual(data["total"], Decimal("0.00"))
        self.assertEqual(data["removed"], [])
        self.assertEqual(data["adjusted"], [])

    def test_add_product_stores_only_product_id_and_quantity(self):
        status = cart_service.add_product(self.session, self.product, 2)

        self.assertEqual(status, "added")
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 2})
        self.assertEqual(
            self.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 2},
        )
        self.assertEqual(cart_service.cart_count(self.session), 2)

    def test_add_product_accumulates_quantities(self):
        cart_service.add_product(self.session, self.product, 2)
        cart_service.add_product(self.session, self.product, 1)

        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 3})

    def test_add_product_rejects_invalid_quantities(self):
        for quantity in (0, -2, "abc", "1.5", None, 1.5, True):
            with self.subTest(quantity=quantity):
                status = cart_service.add_product(
                    self.session, self.product, quantity
                )
                self.assertEqual(status, "invalid")
                self.assertEqual(cart_service.get_cart(self.session), {})

    def test_add_product_rejects_inactive_and_out_of_stock_products(self):
        inactive = make_product(
            self.category, "Hidden Item", "12.00", 4, is_active=False
        )
        sold_out = make_product(self.category, "Sold Out Item", "12.00", 0)

        self.assertEqual(
            cart_service.add_product(self.session, inactive, 1), "unavailable"
        )
        self.assertEqual(
            cart_service.add_product(self.session, sold_out, 1), "out_of_stock"
        )
        self.assertEqual(cart_service.get_cart(self.session), {})

    def test_add_product_caps_quantity_at_current_stock(self):
        status = cart_service.add_product(self.session, self.product, 99)

        self.assertEqual(status, "limited")
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 5})

    def test_add_product_at_limit_does_not_exceed_stock(self):
        cart_service.add_product(self.session, self.product, 5)
        status = cart_service.add_product(self.session, self.product, 2)

        self.assertEqual(status, "at_limit")
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 5})

    def test_add_product_reduces_a_stale_quantity_above_stock(self):
        cart_service.save_cart(self.session, {self.product.pk: 8})

        status = cart_service.add_product(self.session, self.product, 1)

        self.assertEqual(status, "limited")
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 5})

    def test_update_product_changes_and_caps_quantity(self):
        cart_service.add_product(self.session, self.product, 1)

        self.assertEqual(
            cart_service.update_product(self.session, self.product, 3), "updated"
        )
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 3})

        self.assertEqual(
            cart_service.update_product(self.session, self.product, 99), "limited"
        )
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 5})

    def test_update_product_rejects_invalid_quantities_and_missing_lines(self):
        self.assertEqual(
            cart_service.update_product(self.session, self.product, 2), "missing"
        )

        cart_service.add_product(self.session, self.product, 2)
        for quantity in (0, -1, "nope", None):
            with self.subTest(quantity=quantity):
                status = cart_service.update_product(
                    self.session, self.product, quantity
                )
                self.assertEqual(status, "invalid")
                self.assertEqual(
                    cart_service.get_cart(self.session), {self.product.pk: 2}
                )

    def test_update_product_handles_unavailable_products(self):
        cart_service.add_product(self.session, self.product, 2)

        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        self.assertEqual(
            cart_service.update_product(self.session, self.product, 2),
            "unavailable",
        )

        self.product.is_active = True
        self.product.stock_quantity = 0
        self.product.save(update_fields=["is_active", "stock_quantity"])
        self.assertEqual(
            cart_service.update_product(self.session, self.product, 2),
            "out_of_stock",
        )

    def test_remove_product_only_removes_the_requested_line(self):
        cart_service.add_product(self.session, self.product, 2)
        cart_service.add_product(self.session, self.other, 1)

        self.assertTrue(cart_service.remove_product(self.session, self.product.pk))
        self.assertEqual(cart_service.get_cart(self.session), {self.other.pk: 1})
        self.assertFalse(cart_service.remove_product(self.session, self.product.pk))
        self.assertFalse(cart_service.remove_product(self.session, "not-an-id"))

    def test_build_cart_uses_current_database_prices(self):
        cart_service.add_product(self.session, self.product, 3)

        self.product.price = Decimal("21.50")
        self.product.save(update_fields=["price"])

        data = cart_service.build_cart(self.session)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["quantity"], 3)
        self.assertEqual(data["items"][0]["subtotal"], Decimal("64.50"))
        self.assertEqual(data["total"], Decimal("64.50"))
        self.assertEqual(data["quantity"], 3)
        self.assertIsInstance(data["total"], Decimal)

    def test_build_cart_sums_decimal_subtotals(self):
        cart_service.add_product(self.session, self.product, 3)
        cart_service.add_product(self.session, self.other, 2)

        data = cart_service.build_cart(self.session)
        self.assertEqual(data["quantity"], 5)
        self.assertEqual(data["total"], Decimal("76.97"))

    def test_build_cart_removes_deleted_products(self):
        cart_service.add_product(self.session, self.product, 2)
        self.product.delete()

        data = cart_service.build_cart(self.session)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["removed"], ["An unavailable item"])
        self.assertEqual(cart_service.get_cart(self.session), {})

    def test_build_cart_removes_inactive_and_out_of_stock_products(self):
        cart_service.add_product(self.session, self.product, 2)
        cart_service.add_product(self.session, self.other, 1)

        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        self.other.stock_quantity = 0
        self.other.save(update_fields=["stock_quantity"])

        data = cart_service.build_cart(self.session)
        self.assertEqual(data["items"], [])
        self.assertEqual(
            sorted(data["removed"]),
            sorted(["Canvas Tote", "Coffee Mug"]),
        )
        self.assertEqual(cart_service.get_cart(self.session), {})

    def test_build_cart_reduces_quantities_above_current_stock(self):
        cart_service.add_product(self.session, self.product, 5)
        self.product.stock_quantity = 2
        self.product.save(update_fields=["stock_quantity"])

        data = cart_service.build_cart(self.session)
        self.assertEqual(data["adjusted"], ["Canvas Tote"])
        self.assertEqual(data["items"][0]["quantity"], 2)
        self.assertEqual(data["total"], Decimal("39.98"))
        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 2})

    def test_get_cart_ignores_malformed_session_entries(self):
        self.session[cart_service.SESSION_CART_KEY] = {
            "abc": 1,
            "-4": 2,
            "0": 3,
            str(self.product.pk): "2",
            str(self.other.pk): 0,
        }

        self.assertEqual(cart_service.get_cart(self.session), {self.product.pk: 2})
        self.assertEqual(cart_service.cart_count(self.session), 2)


class CartViewTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Cart Views")
        self.product = make_product(self.category, "Canvas Tote", "19.99", 5)
        self.other = make_product(self.category, "Coffee Mug", "8.50", 3)

    def add_to_cart(self, product=None, quantity=1, **extra):
        product = product or self.product
        data = {"quantity": quantity}
        data.update(extra)
        return self.client.post(
            reverse("cart:add", kwargs={"product_id": product.pk}), data
        )

    def test_empty_cart_page_renders(self):
        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your cart is empty")
        self.assertContains(response, reverse("products:product_list"))
        self.assertEqual(response.context["cart_total"], Decimal("0.00"))
        self.assertEqual(response.context["cart_quantity"], 0)

    def test_add_requires_post(self):
        response = self.client.get(
            reverse("cart:add", kwargs={"product_id": self.product.pk})
        )
        self.assertEqual(response.status_code, 405)

    def test_update_and_remove_require_post(self):
        for url_name in ("cart:update", "cart:remove"):
            with self.subTest(url_name=url_name):
                response = self.client.get(
                    reverse(url_name, kwargs={"product_id": self.product.pk})
                )
                self.assertEqual(response.status_code, 405)

    def test_mutating_actions_require_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        requests = (
            ("cart:add", {"quantity": 1}),
            ("cart:update", {"quantity": 2}),
            ("cart:remove", {}),
        )
        for url_name, data in requests:
            with self.subTest(url_name=url_name):
                response = client.post(
                    reverse(url_name, kwargs={"product_id": self.product.pk}),
                    data,
                )
                self.assertEqual(response.status_code, 403)

        self.assertEqual(self.client.get(reverse("cart:detail")).status_code, 200)

    def test_add_defaults_to_quantity_one(self):
        response = self.client.post(
            reverse("cart:add", kwargs={"product_id": self.product.pk}), {}
        )

        self.assertRedirects(response, self.product.get_absolute_url())
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 1},
        )

    def test_add_accepts_quantity_and_redirects_to_supplied_next_url(self):
        next_url = reverse("products:product_list") + "?q=tote"
        response = self.client.post(
            reverse("cart:add", kwargs={"product_id": self.product.pk}),
            {"quantity": 2, "next": next_url},
        )

        self.assertRedirects(response, next_url)
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 2},
        )

    def test_add_rejects_external_next_url(self):
        response = self.client.post(
            reverse("cart:add", kwargs={"product_id": self.product.pk}),
            {"quantity": 1, "next": "https://evil.example/steal"},
        )

        self.assertRedirects(response, self.product.get_absolute_url())

    def test_add_shows_success_message_and_updates_navbar_count(self):
        response = self.add_to_cart(quantity=2)

        self.assertRedirects(response, self.product.get_absolute_url())
        home = self.client.get(reverse("home"))
        self.assertContains(home, 'aria-label="Shopping cart, 2 items"')

    def test_add_rejects_invalid_quantities(self):
        for quantity in ("0", "-1", "abc", "1.5"):
            with self.subTest(quantity=quantity):
                response = self.add_to_cart(quantity=quantity)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    self.client.session.get(cart_service.SESSION_CART_KEY), None
                )

    def test_add_rejects_inactive_unknown_and_out_of_stock_products(self):
        inactive = make_product(
            self.category, "Hidden Item", "12.00", 4, is_active=False
        )
        sold_out = make_product(self.category, "Sold Out Item", "12.00", 0)

        for product in (inactive, sold_out):
            with self.subTest(product=product.name):
                response = self.add_to_cart(product=product, quantity=1)
                self.assertEqual(response.status_code, 302)
                self.assertFalse(
                    self.client.session.get(cart_service.SESSION_CART_KEY)
                )

        response = self.client.post(
            reverse("cart:add", kwargs={"product_id": 999999}), {"quantity": 1}
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_add_caps_quantity_to_stock_and_warns(self):
        response = self.add_to_cart(quantity=99)
        self.assertRedirects(
            response,
            self.product.get_absolute_url(),
            fetch_redirect_response=False,
        )

        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 5},
        )
        detail = self.client.get(reverse("cart:detail"))
        self.assertContains(detail, "Only 5 of Canvas Tote available")

    def test_update_changes_quantity(self):
        self.add_to_cart(quantity=1)

        response = self.client.post(
            reverse("cart:update", kwargs={"product_id": self.product.pk}),
            {"quantity": 3},
        )

        self.assertRedirects(
            response,
            reverse("cart:detail"),
            fetch_redirect_response=False,
        )
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 3},
        )
        page = self.client.get(reverse("cart:detail"))
        self.assertContains(page, "Updated Canvas Tote quantity to 3")
        self.assertContains(page, 'aria-label="Shopping cart, 3 items"')

    def test_update_caps_quantity_to_stock(self):
        self.add_to_cart(quantity=1)

        response = self.client.post(
            reverse("cart:update", kwargs={"product_id": self.product.pk}),
            {"quantity": 99},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 5},
        )

    def test_update_rejects_invalid_quantity_without_changing_cart(self):
        self.add_to_cart(quantity=2)

        for quantity in ("0", "-2", "abc", "2.5"):
            with self.subTest(quantity=quantity):
                response = self.client.post(
                    reverse(
                        "cart:update", kwargs={"product_id": self.product.pk}
                    ),
                    {"quantity": quantity},
                )
                self.assertRedirects(response, reverse("cart:detail"))
                self.assertEqual(
                    self.client.session[cart_service.SESSION_CART_KEY],
                    {str(self.product.pk): 2},
                )

    def test_update_removes_inactive_or_out_of_stock_lines(self):
        self.add_to_cart(quantity=2)
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("cart:update", kwargs={"product_id": self.product.pk}),
            {"quantity": 2},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_update_removes_product_deleted_from_database(self):
        self.add_to_cart(quantity=2)
        product_id = self.product.pk
        self.product.delete()

        response = self.client.post(
            reverse("cart:update", kwargs={"product_id": product_id}),
            {"quantity": 2},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_update_missing_line_is_handled(self):
        response = self.client.post(
            reverse("cart:update", kwargs={"product_id": self.product.pk}),
            {"quantity": 2},
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_remove_deletes_only_selected_line(self):
        self.add_to_cart(quantity=2)
        self.add_to_cart(product=self.other, quantity=1)

        response = self.client.post(
            reverse("cart:remove", kwargs={"product_id": self.product.pk})
        )

        self.assertRedirects(
            response,
            reverse("cart:detail"),
            fetch_redirect_response=False,
        )
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.other.pk): 1},
        )
        page = self.client.get(reverse("cart:detail"))
        self.assertContains(page, "Removed Canvas Tote from your cart")

    def test_remove_missing_line_is_handled(self):
        response = self.client.post(
            reverse("cart:remove", kwargs={"product_id": self.product.pk})
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_cart_page_displays_items_prices_quantities_and_totals(self):
        self.add_to_cart(quantity=2)
        self.add_to_cart(product=self.other, quantity=1)

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["cart_quantity"], 3)
        self.assertEqual(response.context["cart_total"], Decimal("48.48"))
        self.assertContains(response, "Canvas Tote")
        self.assertContains(response, "Coffee Mug")
        currency = settings.SHOPY_CURRENCY_SYMBOL
        self.assertContains(response, f"{currency}19.99 each")
        self.assertContains(response, f"{currency}39.98")
        self.assertContains(response, f"{currency}48.48")
        self.assertContains(
            response,
            reverse("cart:remove", kwargs={"product_id": self.product.pk}),
        )
        self.assertContains(
            response,
            reverse("cart:update", kwargs={"product_id": self.product.pk}),
        )

    def test_cart_page_uses_current_price_after_price_change(self):
        self.add_to_cart(quantity=2)
        self.product.price = Decimal("12.50")
        self.product.save(update_fields=["price"])

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.context["cart_total"], Decimal("25.00"))
        self.assertContains(
            response, f"{settings.SHOPY_CURRENCY_SYMBOL}25.00"
        )

    def test_cart_page_cleans_deleted_and_unavailable_items(self):
        self.add_to_cart(quantity=2)
        self.add_to_cart(product=self.other, quantity=1)
        self.product.delete()
        self.other.stock_quantity = 0
        self.other.save(update_fields=["stock_quantity"])

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your cart is empty")
        self.assertContains(response, "no longer available")
        self.assertFalse(self.client.session.get(cart_service.SESSION_CART_KEY))

    def test_cart_page_reduces_quantity_above_stock(self):
        self.add_to_cart(quantity=5)
        self.product.stock_quantity = 2
        self.product.save(update_fields=["stock_quantity"])

        response = self.client.get(reverse("cart:detail"))

        self.assertEqual(response.context["items"][0]["quantity"], 2)
        self.assertEqual(response.context["cart_total"], Decimal("39.98"))
        self.assertContains(response, "Quantity adjusted to the available stock")

    def test_cart_is_isolated_between_sessions(self):
        first = Client()
        second = Client()

        first.post(
            reverse("cart:add", kwargs={"product_id": self.product.pk}),
            {"quantity": 2},
        )

        self.assertFalse(second.session.get(cart_service.SESSION_CART_KEY))
        self.assertEqual(second.get(reverse("cart:detail")).context["cart_quantity"], 0)

    def test_guest_cart_survives_login(self):
        self.add_to_cart(quantity=2)

        user = User.objects.create_user(
            username="cartshopper",
            email="cartshopper@example.com",
            password="Sh0pyPass!2026",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("cart:detail"))
        self.assertEqual(response.context["cart_quantity"], 2)
        self.assertContains(response, "Canvas Tote")

    def test_authenticated_user_can_use_the_cart(self):
        user = User.objects.create_user(
            username="signedin",
            email="signedin@example.com",
            password="Sh0pyPass!2026",
        )
        self.client.force_login(user)

        response = self.add_to_cart(quantity=1)

        self.assertRedirects(response, self.product.get_absolute_url())
        self.assertEqual(
            self.client.session[cart_service.SESSION_CART_KEY],
            {str(self.product.pk): 1},
        )
