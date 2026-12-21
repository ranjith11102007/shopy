"""Automated tests for the SHOPY checkout and order-processing workflow."""

from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlencode

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.contrib.sessions.backends.db import SessionStore
from django.db import DatabaseError
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase
from django.urls import reverse

from cart import cart as cart_service
from products.models import Category, Product

from .forms import CheckoutForm
from .models import Order, OrderItem
from .services import (
    CheckoutError,
    DuplicateOrderError,
    create_order_from_cart,
)
from .views import CHECKOUT_SHIPPING_KEY, CHECKOUT_TOKEN_KEY

User = get_user_model()

PASSWORD = "Sh0pyPass!2026"

VALID_SHIPPING = {
    "full_name": "Alex Morgan",
    "email": "alex.morgan@example.com",
    "phone_number": "+91 98765 43210",
    "address_line_1": "12 Market Street",
    "address_line_2": "Apt 4B",
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560001",
    "country": "India",
}


def make_product(category, name, price="19.99", stock=10, is_active=True):
    return Product.objects.create(
        name=name,
        category=category,
        description=f"Description for {name}.",
        price=Decimal(price),
        stock_quantity=stock,
        is_active=is_active,
    )


def make_order(user, **overrides):
    data = {
        "user": user,
        "full_name": overrides.pop("full_name", "Alex Morgan"),
        "email": overrides.pop("email", "alex.morgan@example.com"),
        "phone_number": overrides.pop("phone_number", "+91 98765 43210"),
        "address_line_1": overrides.pop("address_line_1", "12 Market Street"),
        "address_line_2": overrides.pop("address_line_2", "Apt 4B"),
        "city": overrides.pop("city", "Bengaluru"),
        "state": overrides.pop("state", "Karnataka"),
        "postal_code": overrides.pop("postal_code", "560001"),
        "country": overrides.pop("country", "India"),
        "subtotal": overrides.pop("subtotal", Decimal("19.99")),
        "total_amount": overrides.pop("total_amount", Decimal("19.99")),
    }
    data.update(overrides)
    return Order.objects.create(**data)


def message_text(response):
    return " ".join(str(message) for message in get_messages(response.wsgi_request))


class OrderModelTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Order Model Tests")
        self.product = make_product(self.category, "Canvas Tote", "19.99", 10)
        self.user = User.objects.create_user(
            username="orderowner",
            email="owner@example.com",
            password=PASSWORD,
        )
        self.order = make_order(self.user)

    def test_order_creation_generates_reference_and_defaults(self):
        self.assertTrue(self.order.order_number.startswith("SHP-"))
        self.assertEqual(self.order.status, Order.Status.PENDING)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.PENDING)
        self.assertIn(self.order.order_number, str(self.order))
        self.assertIsNotNone(self.order.created_at)
        self.assertIsNotNone(self.order.updated_at)
        self.assertIn(self.order.order_number, self.order.get_absolute_url())

    def test_order_numbers_are_unique(self):
        numbers = {self.order.order_number}
        for _ in range(5):
            numbers.add(make_order(self.user).order_number)
        self.assertEqual(len(numbers), 6)

    def test_order_item_creation_calculates_line_total_and_snapshot(self):
        item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name="Canvas Tote — snapshot",
            product_price=Decimal("19.99"),
            quantity=3,
            line_total=Decimal("0.00"),
        )

        self.assertEqual(item.product_name, "Canvas Tote — snapshot")
        self.assertEqual(item.product_price, Decimal("19.99"))
        self.assertEqual(item.quantity, 3)
        self.assertEqual(item.line_total, Decimal("59.97"))

    def test_historical_item_snapshot_survives_product_changes(self):
        item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name="Original Tote",
            product_price=Decimal("19.99"),
            quantity=2,
            line_total=Decimal("39.98"),
        )

        self.product.name = "Renamed Tote"
        self.product.price = Decimal("99.99")
        self.product.save(update_fields=["name", "price"])

        item.refresh_from_db()
        self.assertEqual(item.product_name, "Original Tote")
        self.assertEqual(item.product_price, Decimal("19.99"))
        self.assertEqual(item.line_total, Decimal("39.98"))

    def test_historical_item_snapshot_survives_product_deletion(self):
        item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name="Original Tote",
            product_price=Decimal("19.99"),
            quantity=2,
            line_total=Decimal("39.98"),
        )
        product_pk = self.product.pk
        self.product.delete()

        item.refresh_from_db()
        self.assertIsNone(item.product)
        self.assertEqual(item.product_name, "Original Tote")
        self.assertEqual(item.product_price, Decimal("19.99"))
        self.assertEqual(item.line_total, Decimal("39.98"))
        self.assertFalse(Product.objects.filter(pk=product_pk).exists())

    def test_order_user_is_protected_from_deletion(self):
        with self.assertRaises(ProtectedError):
            self.user.delete()
        self.assertTrue(Order.objects.filter(pk=self.order.pk).exists())

    def test_status_values_and_labels_are_stable(self):
        self.assertEqual(
            Order.Status.values,
            [
                "pending",
                "confirmed",
                "processing",
                "shipped",
                "delivered",
                "cancelled",
            ],
        )
        self.assertEqual(Order.Status.PENDING.label, "Pending")
        self.assertEqual(Order.PaymentStatus.PENDING.label, "Payment pending")

    def test_total_units_sums_order_item_quantities(self):
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            product_price=self.product.price,
            quantity=2,
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            product_price=self.product.price,
            quantity=3,
        )

        self.assertEqual(self.order.total_units, 5)


class CheckoutFormTests(TestCase):
    def test_valid_shipping_details_are_accepted(self):
        form = CheckoutForm(data=VALID_SHIPPING)
        self.assertTrue(form.is_valid(), form.errors)

    def test_required_shipping_fields_are_validated(self):
        form = CheckoutForm(data={})

        self.assertFalse(form.is_valid())
        for field in (
            "full_name",
            "email",
            "phone_number",
            "address_line_1",
            "city",
            "state",
            "postal_code",
            "country",
        ):
            with self.subTest(field=field):
                self.assertIn(field, form.errors)
        self.assertNotIn("address_line_2", form.errors)

    def test_invalid_email_is_rejected(self):
        form = CheckoutForm(data={**VALID_SHIPPING, "email": "not-an-email"})
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_invalid_phone_numbers_are_rejected(self):
        for phone in (
            "abc",
            "123",
            "1234567890123456",
            "++91 98765 43210",
            "98765-43210 ext 9",
        ):
            with self.subTest(phone=phone):
                form = CheckoutForm(
                    data={**VALID_SHIPPING, "phone_number": phone}
                )
                self.assertFalse(form.is_valid())
                self.assertIn("phone_number", form.errors)

    def test_invalid_postal_codes_are_rejected(self):
        for postal in ("AB", "!!", "1234567890123", "a" * 13):
            with self.subTest(postal=postal):
                form = CheckoutForm(
                    data={**VALID_SHIPPING, "postal_code": postal}
                )
                self.assertFalse(form.is_valid())
                self.assertIn("postal_code", form.errors)

    def test_overlong_values_are_rejected(self):
        form = CheckoutForm(
            data={
                **VALID_SHIPPING,
                "full_name": "A" * 121,
                "address_line_1": "B" * 201,
                "city": "C" * 101,
                "state": "D" * 101,
                "country": "E" * 101,
            }
        )

        self.assertFalse(form.is_valid())
        for field in (
            "full_name",
            "address_line_1",
            "city",
            "state",
            "country",
        ):
            with self.subTest(field=field):
                self.assertIn(field, form.errors)

    def test_values_are_trimmed_and_email_is_normalised(self):
        form = CheckoutForm(
            data={
                **VALID_SHIPPING,
                "full_name": "  Alex Morgan  ",
                "email": "ALEX.MORGAN@EXAMPLE.COM",
                "address_line_2": "  ",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["full_name"], "Alex Morgan")
        self.assertEqual(form.cleaned_data["email"], "alex.morgan@example.com")
        self.assertEqual(form.cleaned_data["address_line_2"], "")

    def test_international_phone_and_postal_formats_are_accepted(self):
        form = CheckoutForm(
            data={
                **VALID_SHIPPING,
                "phone_number": "+44 20 7946 0958",
                "postal_code": "SW1A 1AA",
                "country": "United Kingdom",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)


class CheckoutViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="shopper",
            email="shopper@example.com",
            password=PASSWORD,
            first_name="Alex",
        )
        self.category = Category.objects.create(name="Checkout Tests")
        self.product = make_product(self.category, "Canvas Tote", "19.99", 10)
        self.other = make_product(self.category, "Coffee Mug", "8.50", 5)
        self.shipping = VALID_SHIPPING.copy()

    def login(self):
        self.client.force_login(self.user)

    def set_cart(self, items):
        session = self.client.session
        cart_service.save_cart(session, items)
        session.save()

    def test_guest_checkout_redirects_to_login_with_next(self):
        response = self.client.get(reverse("orders:checkout"))

        expected = f"{reverse('accounts:login')}?{urlencode({'next': reverse('orders:checkout')})}"
        self.assertRedirects(response, expected)

    def test_empty_cart_cannot_open_checkout(self):
        self.login()
        response = self.client.get(reverse("orders:checkout"), follow=True)

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertContains(response, "Your cart is empty")

    def test_checkout_page_shows_cart_form_and_summary(self):
        self.login()
        self.set_cart({self.product.pk: 2})

        response = self.client.get(reverse("orders:checkout"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Canvas Tote")
        self.assertContains(response, "Alex")
        self.assertContains(response, "shopper@example.com")
        self.assertContains(response, 'name="checkout_token"')
        self.assertContains(response, "Payment pending")
        self.assertContains(response, "Continue to review")
        self.assertContains(response, "Free")

    def test_valid_shipping_moves_to_review_without_creating_order(self):
        self.login()
        self.set_cart({self.product.pk: 2})

        response = self.client.post(
            reverse("orders:checkout"),
            data=self.shipping,
        )

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(
            self.client.session[CHECKOUT_SHIPPING_KEY]["full_name"],
            "Alex Morgan",
        )

        review = self.client.get(reverse("orders:checkout_review"))
        self.assertEqual(review.status_code, 200)
        self.assertContains(review, "Alex Morgan")
        self.assertContains(review, "12 Market Street")
        self.assertContains(review, "Canvas Tote")
        self.assertContains(review, "Place order")
        self.assertContains(review, "Payment pending")
        self.assertEqual(Order.objects.count(), 0)

    def test_invalid_email_is_rejected_and_values_are_preserved(self):
        self.login()
        self.set_cart({self.product.pk: 1})

        response = self.client.post(
            reverse("orders:checkout"),
            data={**self.shipping, "email": "bad-email"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "Enter a valid email address.",
        )
        self.assertContains(response, "Alex Morgan")
        self.assertContains(response, "bad-email")
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)

    def test_invalid_phone_is_rejected(self):
        self.login()
        self.set_cart({self.product.pk: 1})

        response = self.client.post(
            reverse("orders:checkout"),
            data={**self.shipping, "phone_number": "123"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "phone_number",
            "Enter a phone number with between 7 and 15 digits.",
        )
        self.assertEqual(Order.objects.count(), 0)

    def test_invalid_postal_code_is_rejected(self):
        self.login()
        self.set_cart({self.product.pk: 1})

        response = self.client.post(
            reverse("orders:checkout"),
            data={**self.shipping, "postal_code": "!!"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("postal_code", response.context["form"].errors)
        self.assertEqual(Order.objects.count(), 0)

    def test_missing_required_fields_are_rejected(self):
        self.login()
        self.set_cart({self.product.pk: 1})

        response = self.client.post(reverse("orders:checkout"), data={})

        self.assertEqual(response.status_code, 200)
        for field in (
            "full_name",
            "email",
            "phone_number",
            "address_line_1",
            "city",
            "state",
            "postal_code",
            "country",
        ):
            with self.subTest(field=field):
                self.assertIn(field, response.context["form"].errors)
        self.assertEqual(Order.objects.count(), 0)

    def test_review_requires_shipping_draft(self):
        self.login()
        self.set_cart({self.product.pk: 1})

        response = self.client.get(reverse("orders:checkout_review"))

        self.assertRedirects(response, reverse("orders:checkout"))

    def test_review_requires_authentication(self):
        response = self.client.get(reverse("orders:checkout_review"))

        expected = f"{reverse('accounts:login')}?{urlencode({'next': reverse('orders:checkout_review')})}"
        self.assertRedirects(response, expected)

    def test_review_with_empty_cart_returns_to_cart(self):
        self.login()
        self.client.session[CHECKOUT_SHIPPING_KEY] = self.shipping
        self.client.session.save()

        response = self.client.get(
            reverse("orders:checkout_review"),
            follow=True,
        )

        self.assertRedirects(response, reverse("cart:detail"))
        self.assertContains(response, "Your cart is empty")


class PlaceOrderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="buyer",
            email="buyer@example.com",
            password=PASSWORD,
        )
        self.category = Category.objects.create(name="Place Order Tests")
        self.product = make_product(self.category, "Canvas Tote", "19.99", 10)
        self.other = make_product(self.category, "Coffee Mug", "8.50", 5)
        self.shipping = VALID_SHIPPING.copy()
        self.client.force_login(self.user)

    def set_cart(self, items):
        session = self.client.session
        cart_service.save_cart(session, items)
        session.save()

    def go_to_review(self, items=None):
        if items is None:
            items = {self.product.pk: 2}
        self.set_cart(items)
        response = self.client.post(
            reverse("orders:checkout"),
            data=self.shipping,
        )
        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        review = self.client.get(reverse("orders:checkout_review"))
        self.assertEqual(review.status_code, 200)
        return review.context["checkout_token"]

    def place(self, token):
        return self.client.post(
            reverse("orders:place_order"),
            data={"checkout_token": token},
        )

    def test_successful_order_creation_records_snapshots_and_clears_cart(self):
        token = self.go_to_review()

        response = self.place(token)
        order = Order.objects.get()

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_number": order.order_number},
            ),
        )
        self.assertEqual(order.user, self.user)
        self.assertEqual(order.full_name, "Alex Morgan")
        self.assertEqual(order.email, "alex.morgan@example.com")
        self.assertEqual(order.phone_number, "+91 98765 43210")
        self.assertEqual(order.address_line_1, "12 Market Street")
        self.assertEqual(order.address_line_2, "Apt 4B")
        self.assertEqual(order.city, "Bengaluru")
        self.assertEqual(order.state, "Karnataka")
        self.assertEqual(order.postal_code, "560001")
        self.assertEqual(order.country, "India")
        self.assertEqual(order.subtotal, Decimal("39.98"))
        self.assertEqual(order.total_amount, Decimal("39.98"))
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(order.items.count(), 1)

        item = order.items.get()
        self.assertEqual(item.product, self.product)
        self.assertEqual(item.product_name, "Canvas Tote")
        self.assertEqual(item.product_price, Decimal("19.99"))
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.line_total, Decimal("39.98"))

        self.assertEqual(cart_service.get_cart(self.client.session), {})
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)

        confirmation = self.client.get(
            reverse(
                "orders:confirmation",
                kwargs={"order_number": order.order_number},
            )
        )
        self.assertContains(confirmation, order.order_number)
        self.assertContains(confirmation, "Canvas Tote")
        self.assertContains(confirmation, "₹39.98")
        self.assertContains(confirmation, "Alex Morgan")
        self.assertContains(confirmation, "Payment pending")

    def test_multiple_products_are_priced_with_decimal_totals(self):
        token = self.go_to_review(
            {self.product.pk: 2, self.other.pk: 1}
        )

        response = self.place(token)
        order = Order.objects.get()

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_number": order.order_number},
            ),
        )
        self.assertEqual(order.subtotal, Decimal("48.48"))
        self.assertEqual(order.total_amount, Decimal("48.48"))
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(
            order.items.get(product=self.product).line_total,
            Decimal("39.98"),
        )
        self.assertEqual(
            order.items.get(product=self.other).line_total,
            Decimal("8.50"),
        )

        self.product.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)
        self.assertEqual(self.other.stock_quantity, 4)

    def test_insufficient_stock_rejects_order_and_preserves_cart(self):
        token = self.go_to_review({self.product.pk: 3})
        self.product.stock_quantity = 1
        self.product.save(update_fields=["stock_quantity"])

        response = self.place(token)

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 1)
        self.assertEqual(
            cart_service.get_cart(self.client.session),
            {self.product.pk: 3},
        )
        self.assertIn("Only 1 of Canvas Tote remain", message_text(response))

    def test_inactive_product_rejects_order_and_preserves_cart(self):
        token = self.go_to_review()
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])

        response = self.place(token)

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(
            cart_service.get_cart(self.client.session),
            {self.product.pk: 2},
        )
        self.assertIn("no longer available", message_text(response))

    def test_out_of_stock_product_rejects_order(self):
        token = self.go_to_review()
        self.product.stock_quantity = 0
        self.product.save(update_fields=["stock_quantity"])

        response = self.place(token)

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 0)
        self.assertIn("out of stock", message_text(response))

    def test_deleted_product_rejects_order(self):
        token = self.go_to_review()
        self.product.delete()

        response = self.place(token)

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.assertIn("no longer available", message_text(response))

    def test_empty_cart_rejects_order(self):
        token = self.go_to_review()
        self.set_cart({})

        response = self.place(token)

        self.assertRedirects(
            response,
            reverse("orders:checkout_review"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)
        self.assertIn("Your cart is empty", message_text(response))

    def test_repeated_submission_does_not_create_duplicate_order(self):
        token = self.go_to_review()

        first = self.place(token)
        order = Order.objects.get()
        second = self.place(token)

        self.assertRedirects(
            first,
            reverse(
                "orders:confirmation",
                kwargs={"order_number": order.order_number},
            ),
        )
        self.assertRedirects(
            second,
            reverse(
                "orders:confirmation",
                kwargs={"order_number": order.order_number},
            ),
        )
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(OrderItem.objects.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 8)
        self.assertIn("already been placed", message_text(second))

    def test_service_rejects_duplicate_submission_token(self):
        session = SessionStore()
        cart_service.save_cart(session, {self.product.pk: 1})
        order = create_order_from_cart(
            user=self.user,
            session=session,
            shipping=self.shipping,
            submission_token="duplicate-token",
        )

        cart_service.save_cart(session, {self.product.pk: 1})
        with self.assertRaises(DuplicateOrderError) as context:
            create_order_from_cart(
                user=self.user,
                session=session,
                shipping=self.shipping,
                submission_token="duplicate-token",
            )

        self.assertEqual(context.exception.order.pk, order.pk)
        self.assertEqual(Order.objects.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 9)

    def test_invalid_checkout_form_does_not_create_order_or_deduct_stock(self):
        self.set_cart({self.product.pk: 2})

        response = self.client.post(
            reverse("orders:checkout"),
            data={**self.shipping, "email": "invalid"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)

    def test_get_place_order_is_rejected(self):
        response = self.client.get(reverse("orders:place_order"))
        self.assertEqual(response.status_code, 405)

    def test_place_order_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        session = csrf_client.session
        cart_service.save_cart(session, {self.product.pk: 1})
        session.save()

        response = csrf_client.post(
            reverse("orders:place_order"),
            data={"checkout_token": "anything"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Order.objects.count(), 0)

    def test_atomic_order_creation_rolls_back_on_database_error(self):
        session = SessionStore()
        cart_service.save_cart(session, {self.product.pk: 2})

        with patch(
            "orders.services.OrderItem.objects.bulk_create",
            side_effect=DatabaseError("simulated failure"),
        ):
            with self.assertRaises(DatabaseError):
                create_order_from_cart(
                    user=self.user,
                    session=session,
                    shipping=self.shipping,
                    submission_token="atomic-token",
                )

        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 10)
        self.assertEqual(
            cart_service.get_cart(session),
            {self.product.pk: 2},
        )

    def test_service_prevents_negative_stock(self):
        session = SessionStore()
        cart_service.save_cart(session, {self.product.pk: 3})
        self.product.stock_quantity = 2
        self.product.save(update_fields=["stock_quantity"])

        with self.assertRaises(CheckoutError):
            create_order_from_cart(
                user=self.user,
                session=session,
                shipping=self.shipping,
                submission_token="negative-stock",
            )

        self.assertEqual(Order.objects.count(), 0)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 2)
        self.assertEqual(
            cart_service.get_cart(session),
            {self.product.pk: 3},
        )

    def test_non_ascii_checkout_token_is_rejected_instead_of_erroring(self):
        self.go_to_review()

        response = self.place("not-the-token-\u00e9")

        self.assertRedirects(
            response,
            reverse("orders:checkout"),
            fetch_redirect_response=False,
        )
        self.assertEqual(Order.objects.count(), 0)

    def test_order_detail_uses_snapshot_after_product_price_change(self):
        token = self.go_to_review({self.product.pk: 1})
        self.place(token)
        order = Order.objects.get()

        self.product.name = "Renamed Tote"
        self.product.price = Decimal("999.99")
        self.product.save(update_fields=["name", "price"])

        detail = self.client.get(
            reverse(
                "orders:order_detail",
                kwargs={"order_number": order.order_number},
            )
        )

        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Canvas Tote")
        self.assertContains(detail, "₹19.99")
        self.assertNotContains(detail, "₹999.99")
        self.assertEqual(order.total_amount, Decimal("19.99"))


class OrderHistorySecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="historyowner",
            email="history@example.com",
            password=PASSWORD,
        )
        self.other_user = User.objects.create_user(
            username="otherowner",
            email="other@example.com",
            password=PASSWORD,
        )
        self.category = Category.objects.create(name="History Tests")
        self.product = make_product(self.category, "History Tote", "19.99", 10)
        self.order = make_order(self.user)
        self.other_order = make_order(
            self.other_user,
            full_name="Other Customer",
            email="other.customer@example.com",
        )
        self.item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name="Snapshot Tote",
            product_price=Decimal("19.99"),
            quantity=2,
        )

    def test_order_list_requires_authentication(self):
        response = self.client.get(reverse("orders:order_list"))

        expected = f"{reverse('accounts:login')}?{urlencode({'next': reverse('orders:order_list')})}"
        self.assertRedirects(response, expected)

    def test_order_list_shows_only_the_customers_orders(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("orders:order_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertNotContains(response, self.other_order.order_number)
        self.assertEqual(response.context["order_count"], 1)
        self.assertContains(response, "My orders")

    def test_order_list_uses_newest_first_ordering(self):
        newer = make_order(self.user)
        self.client.force_login(self.user)

        response = self.client.get(reverse("orders:order_list"))

        orders = list(response.context["orders"])
        self.assertEqual(orders[0].pk, newer.pk)
        self.assertEqual(orders[1].pk, self.order.pk)

    def test_order_list_has_useful_empty_state(self):
        self.client.force_login(self.other_user)
        Order.objects.filter(user=self.other_user).delete()

        response = self.client.get(reverse("orders:order_list"))

        self.assertContains(response, "No orders yet")
        self.assertContains(response, "Start shopping")

    def test_order_list_is_paginated(self):
        for _ in range(11):
            make_order(self.user)
        self.client.force_login(self.user)

        response = self.client.get(reverse("orders:order_list"), {"page": 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertEqual(len(response.context["orders"]), 2)

    def test_order_detail_requires_authentication(self):
        url = reverse(
            "orders:order_detail",
            kwargs={"order_number": self.order.order_number},
        )
        response = self.client.get(url)

        expected = f"{reverse('accounts:login')}?{urlencode({'next': url})}"
        self.assertRedirects(response, expected)

    def test_customer_can_open_their_own_order_details(self):
        self.client.force_login(self.user)
        url = reverse(
            "orders:order_detail",
            kwargs={"order_number": self.order.order_number},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Snapshot Tote")
        self.assertContains(response, "₹19.99")
        self.assertContains(response, "Alex Morgan")
        self.assertContains(response, "Payment pending")

    def test_order_detail_shows_progress_timeline(self):
        self.client.force_login(self.user)
        url = reverse(
            "orders:order_detail",
            kwargs={"order_number": self.order.order_number},
        )

        response = self.client.get(url)

        self.assertContains(response, "Order progress")
        self.assertEqual(len(response.context["status_steps"]), 5)
        self.assertTrue(response.context["status_steps"][0]["current"])
        self.assertTrue(response.context["status_steps"][0]["done"])

    def test_cancelled_order_hides_progress_timeline(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save(update_fields=["status"])
        self.client.force_login(self.user)
        url = reverse(
            "orders:order_detail",
            kwargs={"order_number": self.order.order_number},
        )

        response = self.client.get(url)

        self.assertEqual(response.context["status_steps"], [])
        self.assertContains(response, "no longer in progress")

    def test_customer_cannot_open_another_customers_order(self):
        self.client.force_login(self.user)
        url = reverse(
            "orders:order_detail",
            kwargs={"order_number": self.other_order.order_number},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_customer_cannot_open_another_customers_confirmation(self):
        self.client.force_login(self.user)
        url = reverse(
            "orders:confirmation",
            kwargs={"order_number": self.other_order.order_number},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_invalid_order_reference_returns_404(self):
        self.client.force_login(self.user)

        for url_name in ("orders:order_detail", "orders:confirmation"):
            with self.subTest(url_name=url_name):
                response = self.client.get(
                    reverse(url_name, kwargs={"order_number": "SHP-NOT-REAL"})
                )
                self.assertEqual(response.status_code, 404)

    def test_historical_snapshot_remains_after_product_change(self):
        self.client.force_login(self.user)
        self.product.name = "Changed Product"
        self.product.price = Decimal("500.00")
        self.product.save(update_fields=["name", "price"])

        response = self.client.get(
            reverse(
                "orders:order_detail",
                kwargs={"order_number": self.order.order_number},
            )
        )

        self.assertContains(response, "Snapshot Tote")
        self.assertContains(response, "₹19.99")
        self.assertNotContains(response, "Changed Product")
        self.assertNotContains(response, "₹500.00")

    def test_navbar_shows_my_orders_only_for_signed_in_users(self):
        guest = self.client.get(reverse("home"))
        self.assertNotContains(guest, "My orders")

        self.client.force_login(self.user)
        signed_in = self.client.get(reverse("home"))
        self.assertContains(signed_in, "My orders")


class OrderAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password=PASSWORD,
        )
        self.customer = User.objects.create_user(
            username="customer",
            email="customer@example.com",
            password=PASSWORD,
        )
        self.category = Category.objects.create(name="Admin Order Tests")
        self.product = make_product(self.category, "Admin Tote", "19.99", 10)
        self.order = make_order(self.customer)
        self.item = OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name="Admin Snapshot Tote",
            product_price=Decimal("19.99"),
            quantity=2,
        )
        self.client.force_login(self.admin_user)

    def test_order_and_order_item_are_registered(self):
        self.assertTrue(admin.site.is_registered(Order))
        self.assertTrue(admin.site.is_registered(OrderItem))

    def test_order_changelist_search_finds_order_number_and_customer(self):
        url = reverse("admin:orders_order_changelist")

        by_number = self.client.get(url, {"q": self.order.order_number})
        by_customer = self.client.get(url, {"q": "customer@example.com"})

        self.assertContains(by_number, self.order.order_number)
        self.assertContains(by_customer, self.order.order_number)

    def test_order_changelist_status_and_date_filters(self):
        url = reverse("admin:orders_order_changelist")

        by_status = self.client.get(url, {"status": Order.Status.PENDING})
        by_date = self.client.get(
            url,
            {
                "created_at__year": self.order.created_at.year,
                "created_at__month": self.order.created_at.month,
            },
        )

        self.assertContains(by_status, self.order.order_number)
        self.assertContains(by_date, self.order.order_number)

    def test_order_change_page_shows_readonly_snapshot(self):
        url = reverse("admin:orders_order_change", args=[self.order.pk])

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Admin Snapshot Tote")
        self.assertContains(response, "19.99")

        order_admin = admin.site._registry[Order]
        self.assertIn("subtotal", order_admin.readonly_fields)
        self.assertIn("total_amount", order_admin.readonly_fields)
        self.assertIn("product_price", order_admin.inlines[0].readonly_fields)
        self.assertNotIn("status", order_admin.readonly_fields)

    def test_order_item_changelist_is_available_and_read_only(self):
        url = reverse("admin:orders_orderitem_changelist")

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Admin Snapshot Tote")
        order_item_admin = admin.site._registry[OrderItem]
        self.assertFalse(order_item_admin.has_add_permission(None))
        self.assertFalse(order_item_admin.has_delete_permission(None))

    def test_admin_cannot_delete_orders_or_order_items(self):
        order_delete = reverse("admin:orders_order_delete", args=[self.order.pk])
        item_delete = reverse(
            "admin:orders_orderitem_delete",
            args=[self.item.pk],
        )

        self.assertEqual(self.client.get(order_delete).status_code, 403)
        self.assertEqual(self.client.get(item_delete).status_code, 403)
        self.assertTrue(Order.objects.filter(pk=self.order.pk).exists())
        self.assertTrue(OrderItem.objects.filter(pk=self.item.pk).exists())

    def test_admin_cannot_add_orders(self):
        response = self.client.get(reverse("admin:orders_order_add"))
        self.assertEqual(response.status_code, 403)
