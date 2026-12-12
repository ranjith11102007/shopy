"""Automated tests for the SHOPY Razorpay Test Mode payment integration."""

import hashlib
import hmac
import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from products.models import Category, Product

from . import gateway
from .models import (
    Order,
    OrderItem,
    PaymentAttempt,
    PaymentWebhookEvent,
)

User = get_user_model()

PASSWORD = "Sh0pyPass!2026"

PAYMENT_SETTINGS = {
    "RAZORPAY_KEY_ID": "rzp_test_shopy",
    "RAZORPAY_KEY_SECRET": "test_key_secret_value",
    "RAZORPAY_WEBHOOK_SECRET": "test_webhook_secret_value",
    "RAZORPAY_TEST_MODE": True,
}

SHIPPING = {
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


def make_user(username, email=None):
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password=PASSWORD,
    )


def make_order(user, **overrides):
    data = {
        "user": user,
        "full_name": SHIPPING["full_name"],
        "email": SHIPPING["email"],
        "phone_number": SHIPPING["phone_number"],
        "address_line_1": SHIPPING["address_line_1"],
        "address_line_2": SHIPPING["address_line_2"],
        "city": SHIPPING["city"],
        "state": SHIPPING["state"],
        "postal_code": SHIPPING["postal_code"],
        "country": SHIPPING["country"],
        "subtotal": Decimal("39.98"),
        "total_amount": Decimal("39.98"),
    }
    data.update(overrides)
    return Order.objects.create(**data)


def make_item(order, category):
    product = Product.objects.create(
        name="Payment Tote",
        category=category,
        description="A payment test product.",
        price=Decimal("19.99"),
        stock_quantity=10,
        is_active=True,
    )
    return OrderItem.objects.create(
        order=order,
        product=product,
        product_name=product.name,
        product_price=product.price,
        quantity=2,
    )


def make_attempt(order, gateway_order_id="order_test_001", **overrides):
    data = {
        "order": order,
        "provider": PaymentAttempt.Provider.RAZORPAY,
        "gateway_order_id": gateway_order_id,
        "amount": order.total_amount,
        "currency": "INR",
        "status": PaymentAttempt.Status.CREATED,
        "is_test_mode": True,
    }
    data.update(overrides)
    return PaymentAttempt.objects.create(**data)


def payment_signature(order_id, payment_id, secret="test_key_secret_value"):
    message = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def webhook_signature(body, secret="test_webhook_secret_value"):
    return hmac.new(
        secret.encode("utf-8"),
        body.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def payment_entity(attempt, payment_id="pay_test_001", **overrides):
    entity = {
        "id": payment_id,
        "order_id": attempt.gateway_order_id,
        "amount": int(attempt.amount * Decimal("100")),
        "currency": "INR",
        "status": "captured",
        "error_code": "",
        "error_description": "",
    }
    entity.update(overrides)
    return entity


def webhook_payload(event_type, entity):
    return json.dumps(
        {
            "event": event_type,
            "payload": {"payment": {"entity": entity}},
        }
    )


class PaymentGatewayConfigTests(TestCase):
    @override_settings(**PAYMENT_SETTINGS)
    def test_test_mode_configuration_is_ready(self):
        self.assertTrue(gateway.gateway_configured())
        self.assertTrue(gateway.webhook_configured())
        self.assertTrue(gateway.test_mode_enabled())

    @override_settings(**{**PAYMENT_SETTINGS, "RAZORPAY_KEY_ID": ""})
    def test_missing_key_id_disables_gateway_safely(self):
        self.assertFalse(gateway.gateway_configured())
        with self.assertRaises(gateway.PaymentConfigurationError):
            gateway.create_gateway_order(make_order(make_user("nokey")))

    @override_settings(**{**PAYMENT_SETTINGS, "RAZORPAY_KEY_SECRET": ""})
    def test_missing_key_secret_disables_gateway_safely(self):
        self.assertFalse(gateway.gateway_configured())

    @override_settings(**{**PAYMENT_SETTINGS, "RAZORPAY_WEBHOOK_SECRET": ""})
    def test_missing_webhook_secret_disables_webhook_only(self):
        self.assertTrue(gateway.gateway_configured())
        self.assertFalse(gateway.webhook_configured())

    @override_settings(**{**PAYMENT_SETTINGS, "RAZORPAY_TEST_MODE": False})
    def test_live_mode_is_rejected(self):
        self.assertFalse(gateway.test_mode_enabled())
        with self.assertRaises(gateway.PaymentConfigurationError):
            gateway.gateway_configured()

    @override_settings(
        **{**PAYMENT_SETTINGS, "RAZORPAY_KEY_ID": "rzp_live_unsafe"}
    )
    def test_live_mode_key_is_rejected(self):
        with self.assertRaises(gateway.PaymentConfigurationError):
            gateway.gateway_configured()
        with self.assertRaises(gateway.PaymentConfigurationError):
            gateway.create_gateway_order(make_order(make_user("livekey")))

    def test_inr_to_paise_uses_decimal_without_floats(self):
        self.assertEqual(gateway.inr_to_paise(Decimal("19.99")), 1999)
        self.assertEqual(gateway.inr_to_paise(Decimal("39.98")), 3998)
        self.assertEqual(gateway.inr_to_paise(Decimal("0.01")), 1)
        self.assertEqual(gateway.inr_to_paise("100.00"), 10000)

    def test_inr_to_paise_rejects_invalid_amounts(self):
        for amount in (Decimal("0.00"), Decimal("-1.00"), "not-a-number", None):
            with self.subTest(amount=amount):
                with self.assertRaises(gateway.PaymentGatewayError):
                    gateway.inr_to_paise(amount)


@override_settings(**PAYMENT_SETTINGS)
class PaymentPageTests(TestCase):
    def setUp(self):
        self.user = make_user("pageowner")
        self.other_user = make_user("pageother")
        self.category = Category.objects.create(name="Payment Page Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)

    def test_payment_page_requires_authentication(self):
        url = reverse(
            "orders:payment",
            kwargs={"order_number": self.order.order_number},
        )
        response = self.client.get(url)
        expected = (
            f"{reverse('accounts:login')}?next={url}"
        )
        self.assertRedirects(response, expected)

    def test_owner_sees_test_mode_order_summary_and_official_script(self):
        self.client.force_login(self.user)
        url = reverse(
            "orders:payment",
            kwargs={"order_number": self.order.order_number},
        )
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.order.order_number)
        self.assertContains(response, "Payment Tote")
        self.assertContains(response, "₹39.98")
        self.assertContains(response, "TEST MODE")
        self.assertContains(
            response,
            "https://checkout.razorpay.com/v1/checkout.js",
        )
        self.assertContains(response, "Pay securely")

    def test_payment_page_has_no_custom_payment_fields(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )
        self.assertNotContains(response, 'name="card_number"')
        self.assertNotContains(response, 'name="cvv"')
        self.assertNotContains(response, 'autocomplete="cc-number"')
        self.assertNotContains(response, 'name="upi_id"')

    def test_payment_page_never_contains_secrets(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )
        content = response.content.decode()
        self.assertNotIn(PAYMENT_SETTINGS["RAZORPAY_KEY_SECRET"], content)
        self.assertNotIn(PAYMENT_SETTINGS["RAZORPAY_WEBHOOK_SECRET"], content)

    def test_other_customer_gets_404(self):
        self.client.force_login(self.other_user)
        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_already_paid_order_redirects_to_confirmation(self):
        self.order.payment_status = Order.PaymentStatus.SUCCESSFUL
        self.order.save(update_fields=["payment_status"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:confirmation",
                kwargs={"order_number": self.order.order_number},
            ),
        )

    def test_cancelled_order_cannot_open_payment_page(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save(update_fields=["status"])
        self.client.force_login(self.user)

        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )

        self.assertRedirects(
            response,
            reverse(
                "orders:order_detail",
                kwargs={"order_number": self.order.order_number},
            ),
        )

    @override_settings(
        RAZORPAY_KEY_ID="",
        RAZORPAY_KEY_SECRET="",
        RAZORPAY_WEBHOOK_SECRET="",
    )
    def test_unconfigured_page_disables_payment_without_secrets(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "orders:payment",
                kwargs={"order_number": self.order.order_number},
            )
        )
        self.assertContains(response, "Payment unavailable")
        self.assertContains(response, "not configured")


@override_settings(**PAYMENT_SETTINGS)
class PaymentInitiationTests(TestCase):
    def setUp(self):
        self.user = make_user("payowner")
        self.other_user = make_user("payother")
        self.category = Category.objects.create(name="Payment Initiation Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)

    def initiate(self, order=None):
        order = order or self.order
        return self.client.post(
            reverse(
                "orders:payment_initiate",
                kwargs={"order_number": order.order_number},
            )
        )

    def fake_create(self, order):
        return {
            "id": f"order_test_{order.pk}",
            "amount": gateway.inr_to_paise(order.total_amount),
            "currency": "INR",
        }

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.initiate()
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_other_customer_cannot_initiate(self):
        self.client.force_login(self.other_user)
        response = self.initiate()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_owner_receives_only_public_payment_data(self):
        self.client.force_login(self.user)
        with patch(
            "orders.views.gateway.create_gateway_order",
            side_effect=self.fake_create,
        ):
            response = self.initiate()

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(
            set(data),
            {"key_id", "gateway_order_id", "currency", "amount"},
        )
        self.assertEqual(data["key_id"], PAYMENT_SETTINGS["RAZORPAY_KEY_ID"])
        self.assertEqual(data["gateway_order_id"], f"order_test_{self.order.pk}")
        self.assertEqual(data["currency"], "INR")
        self.assertEqual(data["amount"], 3998)

        attempt = PaymentAttempt.objects.get()
        self.assertEqual(attempt.order, self.order)
        self.assertEqual(attempt.amount, Decimal("39.98"))
        self.assertEqual(attempt.currency, "INR")
        self.assertEqual(attempt.status, PaymentAttempt.Status.CREATED)
        self.assertTrue(attempt.is_test_mode)
        self.assertFalse(attempt.signature_verified)

    def test_amount_is_calculated_from_stored_order_not_browser(self):
        self.client.force_login(self.user)
        with patch(
            "orders.views.gateway.create_gateway_order",
            side_effect=self.fake_create,
        ) as create:
            response = self.client.post(
                reverse(
                    "orders:payment_initiate",
                    kwargs={"order_number": self.order.order_number},
                ),
                {"amount": "1", "currency": "USD"},
            )

        self.assertEqual(response.json()["amount"], 3998)
        self.assertEqual(response.json()["currency"], "INR")
        create.assert_called_once()
        self.assertEqual(create.call_args.args[0].total_amount, Decimal("39.98"))

    def test_already_paid_order_rejects_new_attempt(self):
        self.order.payment_status = Order.PaymentStatus.SUCCESSFUL
        self.order.save(update_fields=["payment_status"])
        self.client.force_login(self.user)

        with patch(
            "orders.views.gateway.create_gateway_order"
        ) as create:
            response = self.initiate()

        self.assertEqual(response.status_code, 409)
        create.assert_not_called()
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_cancelled_order_rejects_new_attempt(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save(update_fields=["status"])
        self.client.force_login(self.user)

        response = self.initiate()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_missing_configuration_returns_safe_503(self):
        self.client.force_login(self.user)
        with override_settings(
            RAZORPAY_KEY_ID="",
            RAZORPAY_KEY_SECRET="",
        ):
            response = self.initiate()

        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.json()["error"])
        self.assertNotIn(
            PAYMENT_SETTINGS["RAZORPAY_KEY_SECRET"],
            response.content.decode(),
        )
        self.assertEqual(PaymentAttempt.objects.count(), 0)

    def test_gateway_failure_returns_safe_502(self):
        self.client.force_login(self.user)
        with patch(
            "orders.views.gateway.create_gateway_order",
            side_effect=gateway.PaymentGatewayError("gateway down"),
        ):
            response = self.initiate()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(PaymentAttempt.objects.count(), 0)
        self.assertNotIn("gateway down", response.json()["error"])

    def test_get_is_not_allowed(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "orders:payment_initiate",
                kwargs={"order_number": self.order.order_number},
            )
        )
        self.assertEqual(response.status_code, 405)


@override_settings(**PAYMENT_SETTINGS)
class PaymentCancellationTests(TestCase):
    def setUp(self):
        self.user = make_user("cancelowner")
        self.other_user = make_user("cancelother")
        self.category = Category.objects.create(name="Payment Cancel Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)
        self.attempt = make_attempt(self.order, gateway_order_id="order_cancel_001")

    def cancel(self, gateway_order_id="order_cancel_001"):
        return self.client.post(
            reverse("orders:payment_cancel"),
            {"gateway_order_id": gateway_order_id},
        )

    def test_anonymous_user_is_redirected(self):
        response = self.cancel()
        self.assertEqual(response.status_code, 302)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)

    def test_owner_cancellation_marks_unpaid_attempt_and_order(self):
        self.client.force_login(self.user)
        response = self.cancel()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CANCELLED)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.CANCELLED,
        )
        self.assertNotEqual(self.order.status, Order.Status.CANCELLED)
        self.assertTrue(self.order.can_start_payment)

    def test_other_customer_cannot_cancel_attempt(self):
        self.client.force_login(self.other_user)
        response = self.cancel()

        self.assertEqual(response.status_code, 404)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)

    def test_missing_gateway_order_id_is_rejected(self):
        self.client.force_login(self.user)
        response = self.cancel(gateway_order_id="")

        self.assertEqual(response.status_code, 400)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)

    def test_already_paid_attempt_is_not_downgraded(self):
        self.attempt.status = PaymentAttempt.Status.CAPTURED
        self.attempt.save(update_fields=["status"])
        self.order.payment_status = Order.PaymentStatus.SUCCESSFUL
        self.order.save(update_fields=["payment_status"])
        self.client.force_login(self.user)

        response = self.cancel()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "already_processed")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.SUCCESSFUL,
        )

    def test_get_is_not_allowed(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("orders:payment_cancel"))
        self.assertEqual(response.status_code, 405)


@override_settings(**PAYMENT_SETTINGS)
class PaymentCallbackTests(TestCase):
    def setUp(self):
        self.user = make_user("callbackowner")
        self.other_user = make_user("callbackother")
        self.category = Category.objects.create(name="Payment Callback Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)
        self.attempt = make_attempt(self.order)
        self.client.force_login(self.user)

    def post_callback(self, **overrides):
        data = {
            "razorpay_order_id": self.attempt.gateway_order_id,
            "razorpay_payment_id": "pay_test_001",
            "razorpay_signature": payment_signature(
                self.attempt.gateway_order_id,
                "pay_test_001",
            ),
        }
        data.update(overrides)
        return self.client.post(reverse("orders:payment_callback"), data)

    def test_anonymous_callback_is_redirected(self):
        self.client.logout()
        response = self.post_callback()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            Order.objects.get(pk=self.order.pk).payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_missing_callback_fields_are_rejected(self):
        for field in (
            "razorpay_order_id",
            "razorpay_payment_id",
            "razorpay_signature",
        ):
            with self.subTest(field=field):
                response = self.post_callback(**{field: ""})
                self.assertEqual(response.status_code, 400)

    def test_invalid_signature_is_rejected_without_changes(self):
        response = self.post_callback(razorpay_signature="0" * 64)

        self.assertEqual(response.status_code, 400)
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)
        self.assertFalse(self.attempt.signature_verified)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_wrong_secret_signature_is_rejected(self):
        response = self.post_callback(
            razorpay_signature=payment_signature(
                self.attempt.gateway_order_id,
                "pay_test_001",
                secret="wrong-secret",
            )
        )
        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_valid_captured_payment_marks_order_paid(self):
        payment = payment_entity(self.attempt)
        with patch(
            "orders.views.gateway.fetch_payment",
            return_value=payment,
        ) as fetch:
            response = self.post_callback()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "captured")
        fetch.assert_called_once_with("pay_test_001")

        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertTrue(self.attempt.signature_verified)
        self.assertEqual(self.attempt.gateway_payment_id, "pay_test_001")
        self.assertIsNotNone(self.attempt.verified_at)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)
        self.assertEqual(self.order.status, Order.Status.PENDING)

    def test_duplicate_callback_is_idempotent(self):
        payment = payment_entity(self.attempt)
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            first = self.post_callback()
            second = self.post_callback()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "already_processed")
        self.assertEqual(
            PaymentAttempt.objects.filter(order=self.order).count(),
            1,
        )
        self.assertEqual(
            Order.objects.get(pk=self.order.pk).payment_status,
            Order.PaymentStatus.SUCCESSFUL,
        )

    def test_failed_payment_records_failure_and_does_not_mark_paid(self):
        payment = payment_entity(
            self.attempt,
            status="failed",
            error_code="BAD_PAYMENT",
            error_description="The payment was declined.",
        )
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["status"], "failed")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(self.attempt.failure_code, "BAD_PAYMENT")
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.FAILED,
        )

    def test_authorized_payment_is_not_marked_paid(self):
        payment = payment_entity(self.attempt, status="authorized")
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["status"], "not_captured")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.AUTHORIZED)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_wrong_gateway_order_id_is_rejected(self):
        payment = payment_entity(self.attempt, order_id="order_other")
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_amount_mismatch_is_rejected(self):
        payment = payment_entity(self.attempt, amount=1)
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 400)
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.failure_code, "amount_mismatch")
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_currency_mismatch_is_rejected(self):
        payment = payment_entity(self.attempt, currency="USD")
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 400)
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.failure_code, "currency_mismatch")
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_unknown_attempt_is_rejected(self):
        gateway_order_id = "order_does_not_exist"
        response = self.client.post(
            reverse("orders:payment_callback"),
            {
                "razorpay_order_id": gateway_order_id,
                "razorpay_payment_id": "pay_unknown",
                "razorpay_signature": payment_signature(
                    gateway_order_id,
                    "pay_unknown",
                ),
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_other_customer_cannot_verify_an_attempt(self):
        self.client.force_login(self.other_user)
        payment = payment_entity(self.attempt)
        with patch("orders.views.gateway.fetch_payment", return_value=payment):
            response = self.post_callback()

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_gateway_lookup_failure_is_safe(self):
        with patch(
            "orders.views.gateway.fetch_payment",
            side_effect=gateway.PaymentGatewayError("network secret"),
        ):
            response = self.post_callback()

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("network secret", response.content.decode())
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_callback_requires_csrf_protection(self):
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.force_login(self.user)

        response = strict_client.post(
            reverse("orders:payment_callback"),
            {
                "razorpay_order_id": self.attempt.gateway_order_id,
                "razorpay_payment_id": "pay_test_001",
                "razorpay_signature": payment_signature(
                    self.attempt.gateway_order_id,
                    "pay_test_001",
                ),
            },
        )

        self.assertEqual(response.status_code, 403)


@override_settings(**PAYMENT_SETTINGS)
class PaymentWebhookTests(TestCase):
    def setUp(self):
        self.user = make_user("webhookowner")
        self.category = Category.objects.create(name="Payment Webhook Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)
        self.attempt = make_attempt(self.order, gateway_order_id="order_wh_001")

    def send(self, body, signature=None, event_id="evt_test_001"):
        headers = {}
        if signature is not None:
            headers["HTTP_X_RAZORPAY_SIGNATURE"] = signature
        if event_id is not None:
            headers["HTTP_X_RAZORPAY_EVENT_ID"] = event_id
        return self.client.post(
            reverse("orders:payment_webhook"),
            data=body,
            content_type="application/json",
            **headers,
        )

    def test_webhook_is_csrf_exempt_but_signature_checked(self):
        strict_client = Client(enforce_csrf_checks=True)
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        response = strict_client.post(
            reverse("orders:payment_webhook"),
            data=body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE="invalid",
            HTTP_X_RAZORPAY_EVENT_ID="evt_csrf",
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_signature_header_is_rejected(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        response = self.send(body, signature=None)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)

    def test_invalid_signature_makes_no_changes(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        response = self.send(body, signature="0" * 64)
        self.assertEqual(response.status_code, 400)

        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)

    def test_modified_body_with_old_signature_is_rejected(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        signature = webhook_signature(body)
        tampered = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt, amount=1),
        )

        response = self.send(tampered, signature=signature)

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)

    def test_valid_captured_webhook_marks_order_paid(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        response = self.send(body, signature=webhook_signature(body))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "captured")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(self.attempt.gateway_payment_id, "pay_test_001")
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)
        event = PaymentWebhookEvent.objects.get()
        self.assertTrue(event.processed)
        self.assertEqual(event.note, "captured")

    def test_duplicate_event_id_is_processed_only_once(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        signature = webhook_signature(body)

        first = self.send(body, signature=signature, event_id="evt_duplicate")
        second = self.send(body, signature=signature, event_id="evt_duplicate")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["status"], "captured")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)
        self.assertEqual(
            PaymentAttempt.objects.filter(
                order=self.order,
                status=PaymentAttempt.Status.CAPTURED,
            ).count(),
            1,
        )

    def test_missing_event_id_uses_body_hash_for_deduplication(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        signature = webhook_signature(body)

        first = self.send(body, signature=signature, event_id=None)
        second = self.send(body, signature=signature, event_id=None)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["status"], "captured")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)

    def test_valid_failed_webhook_marks_payment_failed(self):
        body = webhook_payload(
            "payment.failed",
            payment_entity(
                self.attempt,
                status="failed",
                error_code="BAD_PAYMENT",
                error_description="Declined.",
            ),
        )
        response = self.send(body, signature=webhook_signature(body))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "failed")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(self.attempt.failure_code, "BAD_PAYMENT")
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.FAILED)

    def test_out_of_order_failure_does_not_downgrade_captured_payment(self):
        captured = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        failed = webhook_payload(
            "payment.failed",
            payment_entity(self.attempt, status="failed"),
        )
        self.send(
            captured,
            signature=webhook_signature(captured),
            event_id="evt_cap_first",
        )
        response = self.send(
            failed,
            signature=webhook_signature(failed),
            event_id="evt_fail_late",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reason"], "already_captured")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)

    def test_captured_event_after_failure_upgrades_to_paid(self):
        failed = webhook_payload(
            "payment.failed",
            payment_entity(self.attempt, status="failed"),
        )
        captured = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        self.send(
            failed,
            signature=webhook_signature(failed),
            event_id="evt_fail_first",
        )
        response = self.send(
            captured,
            signature=webhook_signature(captured),
            event_id="evt_cap_late",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "captured")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)

    def test_captured_event_with_amount_mismatch_is_rejected(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt, amount=1),
        )
        response = self.send(body, signature=webhook_signature(body))

        self.assertEqual(response.status_code, 400)
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CREATED)
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_captured_event_with_uncaptured_entity_is_ignored(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt, status="authorized"),
        )
        response = self.send(body, signature=webhook_signature(body))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reason"], "not_captured")
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_unknown_order_is_acknowledged_without_changes(self):
        body = webhook_payload(
            "payment.captured",
            {
                "id": "pay_unknown",
                "order_id": "order_unknown",
                "amount": 100,
                "currency": "INR",
                "status": "captured",
            },
        )
        response = self.send(body, signature=webhook_signature(body))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reason"], "unknown_order")
        self.order.refresh_from_db()
        self.assertEqual(
            self.order.payment_status,
            Order.PaymentStatus.PENDING,
        )

    def test_unsupported_event_is_ignored(self):
        body = webhook_payload(
            "payment.authorized",
            payment_entity(self.attempt, status="authorized"),
        )
        response = self.send(body, signature=webhook_signature(body))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reason"], "unsupported_event")

    @override_settings(RAZORPAY_WEBHOOK_SECRET="")
    def test_missing_webhook_secret_fails_safely(self):
        body = webhook_payload(
            "payment.captured",
            payment_entity(self.attempt),
        )
        response = self.send(body, signature="whatever")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)


@override_settings(**PAYMENT_SETTINGS)
class PaymentDisplayTests(TestCase):
    def setUp(self):
        self.user = make_user("displayowner")
        self.category = Category.objects.create(name="Payment Display Tests")
        self.order = make_order(self.user)
        make_item(self.order, self.category)
        self.client.force_login(self.user)

    def test_pending_order_shows_pending_and_pay_action(self):
        detail = self.client.get(
            reverse(
                "orders:order_detail",
                kwargs={"order_number": self.order.order_number},
            )
        )
        self.assertContains(detail, "Payment pending")
        self.assertContains(detail, "Pay now")
        self.assertNotContains(detail, "Payment successful")

    def test_successful_order_shows_verified_payment_and_no_pay_action(self):
        self.order.payment_status = Order.PaymentStatus.SUCCESSFUL
        self.order.save(update_fields=["payment_status"])

        detail = self.client.get(
            reverse(
                "orders:order_detail",
                kwargs={"order_number": self.order.order_number},
            )
        )
        confirmation = self.client.get(
            reverse(
                "orders:confirmation",
                kwargs={"order_number": self.order.order_number},
            )
        )

        self.assertContains(detail, "Payment successful")
        self.assertNotContains(detail, "Pay now")
        self.assertContains(confirmation, "Payment successful")
        self.assertContains(confirmation, "verified by the payment gateway")
        self.assertNotContains(confirmation, "Payment pending")

    def test_failed_order_shows_retry_action(self):
        self.order.payment_status = Order.PaymentStatus.FAILED
        self.order.save(update_fields=["payment_status"])

        response = self.client.get(
            reverse(
                "orders:order_detail",
                kwargs={"order_number": self.order.order_number},
            )
        )

        self.assertContains(response, "Payment failed")
        self.assertContains(response, "Retry payment")

    def test_cancelled_order_payment_label(self):
        self.order.payment_status = Order.PaymentStatus.CANCELLED
        self.order.save(update_fields=["payment_status"])

        response = self.client.get(
            reverse(
                "orders:order_list",
            )
        )

        self.assertContains(response, "Payment cancelled")

    def test_order_history_shows_payment_badge(self):
        response = self.client.get(reverse("orders:order_list"))
        self.assertContains(response, "Payment pending")


@override_settings(**PAYMENT_SETTINGS)
class PaymentAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="payadmin",
            email="payadmin@example.com",
            password=PASSWORD,
        )
        self.customer = make_user("paycustomer")
        self.category = Category.objects.create(name="Payment Admin Tests")
        self.order = make_order(self.customer)
        make_item(self.order, self.category)
        self.attempt = make_attempt(
            self.order,
            gateway_order_id="order_admin_001",
            gateway_payment_id="pay_admin_001",
            status=PaymentAttempt.Status.CAPTURED,
            signature_verified=True,
        )
        self.event = PaymentWebhookEvent.objects.create(
            event_id="evt_admin_001",
            event_type="payment.captured",
            gateway_order_id=self.attempt.gateway_order_id,
            gateway_payment_id=self.attempt.gateway_payment_id,
            processed=True,
            note="captured",
        )
        self.client.force_login(self.admin_user)

    def test_payment_models_are_registered(self):
        self.assertTrue(admin.site.is_registered(PaymentAttempt))
        self.assertTrue(admin.site.is_registered(PaymentWebhookEvent))

    def test_attempt_changelist_search_by_order_and_gateway_ids(self):
        url = reverse("admin:orders_paymentattempt_changelist")
        for query in (
            self.order.order_number,
            self.attempt.gateway_order_id,
            self.attempt.gateway_payment_id,
        ):
            with self.subTest(query=query):
                response = self.client.get(url, {"q": query})
                self.assertContains(response, self.attempt.gateway_order_id)

    def test_attempt_changelist_filter_by_status_and_provider(self):
        url = reverse("admin:orders_paymentattempt_changelist")

        by_status = self.client.get(
            url,
            {"status": PaymentAttempt.Status.CAPTURED},
        )
        by_provider = self.client.get(
            url,
            {"provider": PaymentAttempt.Provider.RAZORPAY},
        )

        self.assertContains(by_status, self.attempt.gateway_order_id)
        self.assertContains(by_provider, self.attempt.gateway_order_id)

    def test_attempt_change_page_is_read_only_and_has_no_secrets(self):
        response = self.client.get(
            reverse(
                "admin:orders_paymentattempt_change",
                args=[self.attempt.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.attempt.gateway_order_id)
        self.assertContains(response, self.attempt.gateway_payment_id)
        self.assertContains(response, "39.98")
        content = response.content.decode()
        self.assertNotIn(PAYMENT_SETTINGS["RAZORPAY_KEY_SECRET"], content)
        self.assertNotIn(PAYMENT_SETTINGS["RAZORPAY_WEBHOOK_SECRET"], content)

        attempt_admin = admin.site._registry[PaymentAttempt]
        self.assertIsNone(attempt_admin.actions)
        self.assertFalse(attempt_admin.has_add_permission(None))
        self.assertFalse(attempt_admin.has_delete_permission(None))
        for field in (
            "gateway_order_id",
            "gateway_payment_id",
            "amount",
            "currency",
            "status",
        ):
            self.assertIn(field, attempt_admin.readonly_fields)

    def test_webhook_event_changelist_search_and_read_only(self):
        url = reverse("admin:orders_paymentwebhookevent_changelist")
        response = self.client.get(url, {"q": "evt_admin_001"})

        self.assertContains(response, "evt_admin_001")
        event_admin = admin.site._registry[PaymentWebhookEvent]
        self.assertIsNone(event_admin.actions)
        self.assertFalse(event_admin.has_add_permission(None))
        self.assertFalse(event_admin.has_delete_permission(None))

    def test_order_change_page_shows_payment_attempt_inline(self):
        response = self.client.get(
            reverse("admin:orders_order_change", args=[self.order.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.attempt.gateway_order_id)
