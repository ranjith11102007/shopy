"""Mocked Stripe Checkout, callback and webhook tests for SHOPY payments."""

import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from . import gateway
from .models import Order, PaymentAttempt, PaymentWebhookEvent

User = get_user_model()

PASSWORD = "Sh0pyPass!2026"

SESSION_ID = "cs_test_payment_123"
# A realistic Stripe Checkout Session ID is far longer than the old varchar(64).
LONG_SESSION_ID = "cs_test_" + "a" * 120
PAYMENT_ID = "pi_test_payment_123"
CHECKOUT_URL = "https://checkout.stripe.com/c/pay/cs_test_payment_123"


def make_order(user, **overrides):
    data = {
        "user": user,
        "full_name": "Alex Morgan",
        "email": "alex.morgan@example.com",
        "phone_number": "+91 98765 43210",
        "address_line_1": "12 Market Street",
        "address_line_2": "Apt 4B",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560001",
        "country": "India",
        "subtotal": Decimal("19.99"),
        "total_amount": Decimal("19.99"),
    }
    data.update(overrides)
    return Order.objects.create(**data)


def make_attempt(order, **overrides):
    data = {
        "order": order,
        "provider": PaymentAttempt.Provider.STRIPE,
        "gateway_order_id": SESSION_ID,
        "amount": order.total_amount,
        "currency": gateway.PAYMENT_CURRENCY,
        "status": PaymentAttempt.Status.CREATED,
        "is_test_mode": True,
    }
    data.update(overrides)
    return PaymentAttempt.objects.create(**data)


def checkout_session(order, **overrides):
    data = {
        "id": SESSION_ID,
        "currency": gateway.PAYMENT_CURRENCY,
        "amount_total": int(order.total_amount * Decimal("100")),
        "metadata": {"shopy_order_number": order.order_number},
        "payment_status": "paid",
        "status": "complete",
        "payment_intent": PAYMENT_ID,
    }
    data.update(overrides)
    return data


def initiate_url(order):
    return reverse(
        "orders:payment_initiate",
        kwargs={"order_number": order.order_number},
    )


@override_settings(
    ALLOWED_HOSTS=["testserver", "localhost", "shopy-fmr2.onrender.com"],
    SECURE_SSL_REDIRECT=False,
)
class PaymentInitiationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="paymentowner",
            email="payment-owner@example.com",
            password=PASSWORD,
        )
        self.order = make_order(self.user)
        self.client.force_login(self.user)
        self.result = {
            "id": SESSION_ID,
            "url": CHECKOUT_URL,
            "amount": 1999,
            "currency": gateway.PAYMENT_CURRENCY,
        }

    @override_settings(DEBUG=False)
    def test_production_host_gets_https_callback_urls_without_proxy_header(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            return_value=self.result,
        ) as create:
            response = self.client.post(
                initiate_url(self.order),
                HTTP_HOST="shopy-fmr2.onrender.com",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checkout_url"], CHECKOUT_URL)
        kwargs = create.call_args.kwargs
        self.assertTrue(
            kwargs["success_url"].startswith(
                "https://shopy-fmr2.onrender.com/orders/payment/"
            )
        )
        self.assertTrue(
            kwargs["cancel_url"].startswith(
                "https://shopy-fmr2.onrender.com/orders/payment/"
            )
        )
        self.assertTrue(
            kwargs["success_url"].endswith("?session_id={CHECKOUT_SESSION_ID}")
        )
        self.assertTrue(
            kwargs["cancel_url"].endswith("?session_id={CHECKOUT_SESSION_ID}")
        )
        self.assertTrue(PaymentAttempt.objects.filter(gateway_order_id=SESSION_ID).exists())

    @override_settings(DEBUG=False)
    def test_secure_production_request_keeps_https_callback_urls(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            return_value=self.result,
        ) as create:
            response = self.client.post(
                initiate_url(self.order),
                secure=True,
                HTTP_HOST="shopy-fmr2.onrender.com",
            )

        self.assertEqual(response.status_code, 200)
        kwargs = create.call_args.kwargs
        self.assertTrue(kwargs["success_url"].startswith("https://"))
        self.assertTrue(kwargs["cancel_url"].startswith("https://"))

    @override_settings(DEBUG=False)
    def test_local_host_in_production_mode_keeps_http_callback_urls(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            return_value=self.result,
        ) as create:
            response = self.client.post(initiate_url(self.order), HTTP_HOST="localhost")

        self.assertEqual(response.status_code, 200)
        kwargs = create.call_args.kwargs
        self.assertTrue(kwargs["success_url"].startswith("http://localhost/"))
        self.assertTrue(kwargs["cancel_url"].startswith("http://localhost/"))

    @override_settings(DEBUG=True)
    def test_debug_mode_keeps_http_callback_urls(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            return_value=self.result,
        ) as create:
            response = self.client.post(
                initiate_url(self.order),
                HTTP_HOST="shopy-fmr2.onrender.com",
            )

        self.assertEqual(response.status_code, 200)
        kwargs = create.call_args.kwargs
        self.assertTrue(kwargs["success_url"].startswith("http://"))
        self.assertTrue(kwargs["cancel_url"].startswith("http://"))

    @override_settings(DEBUG=False)
    def test_gateway_failure_returns_a_safe_error_without_an_attempt(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            side_effect=gateway.PaymentGatewayError("gateway rejected the request"),
        ):
            response = self.client.post(initiate_url(self.order))

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["error"],
            "gateway rejected the request",
        )
        self.assertFalse(PaymentAttempt.objects.exists())

    @override_settings(DEBUG=False)
    def test_safe_gateway_error_type_is_returned_to_the_browser(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            side_effect=gateway.PaymentGatewayError(
                "The payment gateway could not start this payment "
                "(InvalidRequestError). Please try again."
            ),
        ):
            response = self.client.post(initiate_url(self.order))

        self.assertEqual(response.status_code, 502)
        self.assertIn("InvalidRequestError", response.json()["error"])
        self.assertNotIn("sk_test_", response.json()["error"])

    @override_settings(DEBUG=False)
    def test_missing_configuration_returns_a_safe_error(self):
        with patch(
            "orders.views.gateway.create_checkout_session",
            side_effect=gateway.PaymentConfigurationError("missing key"),
        ):
            response = self.client.post(initiate_url(self.order))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"],
            "Online payment is not configured right now.",
        )

    @override_settings(DEBUG=False)
    def test_realistic_length_stripe_session_id_is_stored(self):
        result = dict(self.result, id=LONG_SESSION_ID)
        with patch(
            "orders.views.gateway.create_checkout_session",
            return_value=result,
        ):
            response = self.client.post(initiate_url(self.order))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            PaymentAttempt.objects.get().gateway_order_id,
            LONG_SESSION_ID,
        )
        for model in (PaymentAttempt, PaymentWebhookEvent):
            self.assertGreaterEqual(
                model._meta.get_field("gateway_order_id").max_length,
                len(LONG_SESSION_ID),
            )

    def test_cod_order_cannot_start_a_stripe_session(self):
        cod_order = make_order(
            self.user,
            payment_method=Order.PaymentMethod.COD,
            total_amount=Decimal("25.00"),
        )
        with patch("orders.views.gateway.create_checkout_session") as create:
            response = self.client.post(initiate_url(cod_order))

        self.assertEqual(response.status_code, 409)
        create.assert_not_called()


@override_settings(ALLOWED_HOSTS=["testserver"], SECURE_SSL_REDIRECT=False)
class PaymentCallbackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="callbackowner",
            email="callback-owner@example.com",
            password=PASSWORD,
        )
        self.order = make_order(self.user)
        self.attempt = make_attempt(self.order)
        self.client.force_login(self.user)

    def test_successful_session_marks_order_paid(self):
        with patch(
            "orders.views.gateway.retrieve_checkout_session",
            return_value=checkout_session(self.order),
        ):
            response = self.client.get(
                reverse(
                    "orders:payment_success",
                    kwargs={"order_number": self.order.order_number},
                ),
                {"session_id": SESSION_ID},
            )

        self.assertRedirects(response, self.order.get_confirmation_url())
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(self.attempt.gateway_payment_id, PAYMENT_ID)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)

    def test_mismatched_session_does_not_mark_order_paid(self):
        with patch(
            "orders.views.gateway.retrieve_checkout_session",
            return_value=checkout_session(self.order, amount_total=1),
        ):
            response = self.client.get(
                reverse(
                    "orders:payment_success",
                    kwargs={"order_number": self.order.order_number},
                ),
                {"session_id": SESSION_ID},
            )

        self.assertRedirects(response, self.order.get_absolute_url())
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(self.attempt.failure_code, "amount_mismatch")
        # A gateway mismatch records the failure but never downgrades the order.
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.PENDING)

    def test_cancel_marks_created_attempt_cancelled(self):
        response = self.client.get(
            reverse(
                "orders:payment_cancel",
                kwargs={"order_number": self.order.order_number},
            ),
            {"session_id": SESSION_ID},
        )

        self.assertRedirects(response, self.order.get_absolute_url())
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CANCELLED)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.CANCELLED)


@override_settings(ALLOWED_HOSTS=["testserver"], SECURE_SSL_REDIRECT=False)
class PaymentWebhookTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="webhookowner",
            email="webhook-owner@example.com",
            password=PASSWORD,
        )
        self.order = make_order(self.user)
        self.attempt = make_attempt(self.order)
        self.url = reverse("orders:payment_webhook")
        self.event = {
            "id": "evt_test_123",
            "type": "checkout.session.completed",
            "data": {"object": checkout_session(self.order)},
        }

    def post_event(self, event=None):
        return self.client.post(
            self.url,
            data=json.dumps(event or self.event),
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="test-signature",
        )

    def test_missing_signature_is_rejected(self):
        response = self.client.post(
            self.url,
            data=json.dumps(self.event),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("signature", response.json()["error"])
        self.assertFalse(PaymentWebhookEvent.objects.exists())

    @patch("orders.views.gateway.verify_webhook_signature")
    def test_verified_completed_event_captures_order(self, verify):
        verify.return_value = self.event

        response = self.post_event()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "captured")
        self.attempt.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.attempt.status, PaymentAttempt.Status.CAPTURED)
        self.assertEqual(self.order.payment_status, Order.PaymentStatus.SUCCESSFUL)

    @patch("orders.views.gateway.verify_webhook_signature")
    def test_duplicate_event_is_not_processed_twice(self, verify):
        verify.return_value = self.event

        self.assertEqual(self.post_event().json()["status"], "captured")
        second = self.post_event()

        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)
