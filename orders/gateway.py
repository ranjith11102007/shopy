"""Server-side Stripe Test Mode integration for SHOPY payments.

Only the publishable key ever leaves the server. The secret key and webhook
secret stay in the environment and are never placed in templates, JSON
responses or log messages.
"""

import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings

import stripe

logger = logging.getLogger(__name__)

PROVIDER_STRIPE = "stripe"
PAYMENT_CURRENCY = "INR"
PAISE_PER_RUPEE = Decimal("100")

# Only the exception class name is ever exposed to the browser. Stripe messages
# can contain key fragments, so they are never returned or logged.
SAFE_STRIPE_ERROR_TYPES = {
    "APIConnectionError",
    "AuthenticationError",
    "InvalidRequestError",
    "PermissionError",
    "RateLimitError",
    "StripeError",
}


class PaymentConfigurationError(Exception):
    """Raised when online payment cannot be used safely."""


class PaymentGatewayError(Exception):
    """Raised when the gateway rejects or cannot complete a request."""


class PaymentVerificationError(Exception):
    """Raised when a signature or gateway payment cannot be trusted."""


def test_mode_enabled() -> bool:
    return bool(getattr(settings, "STRIPE_TEST_MODE", True))


def _secret_key() -> str:
    return str(getattr(settings, "STRIPE_SECRET_KEY", "") or "").strip()


def _publishable_key() -> str:
    return str(getattr(settings, "STRIPE_PUBLISHABLE_KEY", "") or "").strip()


def gateway_configured() -> bool:
    key = _secret_key()
    pub = _publishable_key()
    if not key or not pub:
        return False
    if test_mode_enabled() and key.startswith("sk_live_"):
        return False
    if (not test_mode_enabled()) and key.startswith("sk_test_"):
        return False
    return True


def webhook_configured() -> bool:
    return bool(str(getattr(settings, "STRIPE_WEBHOOK_SECRET", "") or "").strip())


def inr_to_paise(amount) -> int:
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise PaymentGatewayError("The order amount is invalid.") from exc
    if not value.is_finite() or value <= Decimal("0.00"):
        raise PaymentGatewayError("The order amount is invalid.")
    paise = (value * PAISE_PER_RUPEE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if paise <= 0:
        raise PaymentGatewayError("The order amount is invalid.")
    return int(paise)


def _configure():
    key = _secret_key()
    if not key:
        raise PaymentConfigurationError("Online payment is not configured. Add Stripe Test Mode keys.")
    if test_mode_enabled() and key.startswith("sk_live_"):
        raise PaymentConfigurationError("A Stripe live key was supplied. Use Test Mode keys only.")
    if (not test_mode_enabled()) and key.startswith("sk_test_"):
        raise PaymentConfigurationError("A Stripe test key was supplied while live mode is configured.")
    stripe.api_key = key


def create_checkout_session(order, *, success_url: str, cancel_url: str):
    """Create a Stripe Checkout Session for a stored SHOPY order.

    Amount always comes from the stored order total, never from the browser.
    """
    _configure()
    amount_paise = inr_to_paise(order.total_amount)
    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            client_reference_id=order.order_number,
            line_items=[
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": PAYMENT_CURRENCY.lower(),
                        "unit_amount": amount_paise,
                        "product_data": {"name": f"SHOPY Order {order.order_number}"},
                    },
                }
            ],
            metadata={
                "shopy_order_number": order.order_number,
                "order_id": str(order.pk),
            },
            success_url=success_url,
            cancel_url=cancel_url,
        )
    except Exception as exc:
        error_type = type(exc).__name__
        safe_type = error_type if error_type in SAFE_STRIPE_ERROR_TYPES else "GatewayError"
        logger.warning(
            "Stripe session creation failed for order %s (%s).",
            order.order_number,
            safe_type,
        )
        raise PaymentGatewayError(
            f"The payment gateway could not start this payment ({safe_type}). Please try again."
        ) from exc

    session_id = str(getattr(session, "id", "") or (session.get("id") if isinstance(session, dict) else "") or "").strip()
    session_url = str(getattr(session, "url", "") or (session.get("url") if isinstance(session, dict) else "") or "").strip()
    if not session_id or not session_url:
        raise PaymentGatewayError("The payment gateway returned an unusable response. Please try again.")
    return {"id": session_id, "url": session_url, "amount": amount_paise, "currency": PAYMENT_CURRENCY}


def retrieve_checkout_session(session_id: str):
    _configure()
    try:
        return stripe.checkout.Session.retrieve(str(session_id), expand=["payment_intent"])
    except Exception as exc:
        logger.warning("Stripe session lookup failed (%s).", type(exc).__name__)
        raise PaymentGatewayError("The payment could not be checked with the gateway. Please try again.") from exc


def verify_webhook_signature(raw_body: bytes, signature: str):
    secret = str(getattr(settings, "STRIPE_WEBHOOK_SECRET", "") or "").strip()
    if not secret:
        raise PaymentConfigurationError("Webhook verification is not configured.")
    if not signature:
        raise PaymentVerificationError("The webhook signature is missing.")
    try:
        return stripe.Webhook.construct_event(payload=raw_body, sig_header=signature, secret=secret)
    except Exception as exc:
        logger.warning("Stripe webhook signature verification failed (%s).", type(exc).__name__)
        raise PaymentVerificationError("The webhook signature could not be verified.") from exc


def session_matches_attempt(session, attempt) -> tuple[bool, str]:
    expected_session_id = str(attempt.gateway_order_id)
    session_id = str(getattr(session, "id", "") or (session.get("id") if isinstance(session, dict) else "") or "")
    if session_id != expected_session_id:
        return False, "gateway_order_mismatch"

    currency = str(getattr(session, "currency", "") or (session.get("currency") if isinstance(session, dict) else "") or "").upper()
    if currency != str(attempt.currency).upper():
        return False, "currency_mismatch"

    try:
        expected_paise = inr_to_paise(attempt.amount)
        actual_paise = int(getattr(session, "amount_total", None) if not isinstance(session, dict) else session.get("amount_total"))
    except (PaymentGatewayError, TypeError, ValueError):
        return False, "amount_mismatch"
    if actual_paise != expected_paise:
        return False, "amount_mismatch"

    metadata = getattr(session, "metadata", None) if not isinstance(session, dict) else session.get("metadata")
    order_number = ""
    if metadata:
        order_number = str((metadata.get("shopy_order_number") if isinstance(metadata, dict) else getattr(metadata, "shopy_order_number", "")) or "")
    if order_number and order_number != attempt.order.order_number:
        return False, "order_mismatch"
    return True, ""


def session_payment_id(session) -> str:
    payment_intent = getattr(session, "payment_intent", None) if not isinstance(session, dict) else session.get("payment_intent")
    if isinstance(payment_intent, str):
        return payment_intent
    if isinstance(payment_intent, dict):
        return str(payment_intent.get("id") or "")
    return str(getattr(payment_intent, "id", "") or "")


def session_is_paid(session) -> bool:
    payment_status = str(getattr(session, "payment_status", "") or (session.get("payment_status") if isinstance(session, dict) else "") or "").lower()
    status = str(getattr(session, "status", "") or (session.get("status") if isinstance(session, dict) else "") or "").lower()
    return payment_status == "paid" and status in {"complete", "paid"}
