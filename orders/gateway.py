"""Server-side Razorpay Test Mode integration for SHOPY payments.

Only the public key ID ever leaves the server. The key secret and webhook
secret stay in the environment and are never placed in templates, JSON
responses or log messages.

The Razorpay SDK is used for order creation, payment-signature verification,
webhook-signature verification and trusted payment lookups. Every function
reads configuration dynamically so Django's ``override_settings`` and safe
runtime checks behave correctly.
"""

import logging
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings

import razorpay
from razorpay.errors import SignatureVerificationError

logger = logging.getLogger(__name__)

PROVIDER_RAZORPAY = "razorpay"
PAYMENT_CURRENCY = "INR"
PAISE_PER_RUPEE = Decimal("100")
TEST_KEY_PREFIX = "rzp_test_"
LIVE_KEY_PREFIX = "rzp_live_"


class PaymentConfigurationError(Exception):
    """Raised when online payment cannot be used safely."""


class PaymentGatewayError(Exception):
    """Raised when the gateway rejects or cannot complete a request."""


class PaymentVerificationError(Exception):
    """Raised when a signature or gateway payment cannot be trusted."""


def test_mode_enabled() -> bool:
    """Return whether Test Mode is active, refusing anything else."""
    return bool(getattr(settings, "RAZORPAY_TEST_MODE", True))


def validate_test_mode() -> None:
    """Reject Live Mode and Live-Mode keys outright."""
    if not test_mode_enabled():
        raise PaymentConfigurationError(
            "Live Mode is not supported. SHOPY only accepts Razorpay Test Mode."
        )
    key_id = str(getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip()
    if key_id.startswith(LIVE_KEY_PREFIX):
        raise PaymentConfigurationError(
            "A Razorpay Live-Mode key was supplied. Use Test Mode keys only."
        )


def gateway_configured() -> bool:
    """Return True when order creation and payment verification can run."""
    validate_test_mode()
    key_id = str(getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip()
    key_secret = str(getattr(settings, "RAZORPAY_KEY_SECRET", "") or "").strip()
    if not key_id or not key_secret:
        return False
    if key_id.startswith(LIVE_KEY_PREFIX):
        return False
    return True


def webhook_configured() -> bool:
    """Return True when webhook signatures can be verified."""
    validate_test_mode()
    secret = str(getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "").strip()
    return bool(secret)


def inr_to_paise(amount) -> int:
    """Convert a Decimal rupee amount into integer paise without floats."""
    try:
        value = Decimal(amount)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise PaymentGatewayError("The order amount is invalid.") from exc
    if not value.is_finite() or value <= Decimal("0.00"):
        raise PaymentGatewayError("The order amount is invalid.")
    paise = (value * PAISE_PER_RUPEE).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    if paise <= 0:
        raise PaymentGatewayError("The order amount is invalid.")
    return int(paise)


def _client():
    """Return a Razorpay client, or raise a safe configuration error."""
    validate_test_mode()
    key_id = str(getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip()
    key_secret = str(getattr(settings, "RAZORPAY_KEY_SECRET", "") or "").strip()
    if not key_id or not key_secret:
        raise PaymentConfigurationError(
            "Online payment is not configured. Add Razorpay Test Mode keys."
        )
    if key_id.startswith(LIVE_KEY_PREFIX):
        raise PaymentConfigurationError(
            "A Razorpay Live-Mode key was supplied. Use Test Mode keys only."
        )
    return razorpay.Client(auth=(key_id, key_secret))


def create_gateway_order(order):
    """Create a Razorpay order for a stored SHOPY order.

    The amount always comes from the stored order total, never from the
    browser. Returns only the gateway order ID, paise amount and currency.
    """
    amount_paise = inr_to_paise(order.total_amount)
    client = _client()
    payload = {
        "amount": amount_paise,
        "currency": PAYMENT_CURRENCY,
        "receipt": order.order_number,
        "payment_capture": 1,
        "notes": {"shopy_order_number": order.order_number},
    }
    try:
        response = client.order.create(payload)
    except Exception as exc:  # Gateway/network errors must not leak details.
        logger.warning(
            "Razorpay order creation failed for order %s (%s).",
            order.order_number,
            type(exc).__name__,
        )
        raise PaymentGatewayError(
            "The payment gateway could not start this payment. Please try again."
        ) from exc

    gateway_order_id = str((response or {}).get("id") or "").strip()
    if not gateway_order_id:
        logger.warning(
            "Razorpay order creation returned no order id for %s.",
            order.order_number,
        )
        raise PaymentGatewayError(
            "The payment gateway returned an unusable response. Please try again."
        )

    raw_amount = (response or {}).get("amount")
    response_currency = str((response or {}).get("currency") or "").upper()
    try:
        response_amount = int(raw_amount) if raw_amount is not None else None
    except (TypeError, ValueError):
        response_amount = None
    if raw_amount is not None and response_amount != amount_paise:
        logger.warning(
            "Razorpay order amount mismatch for order %s.",
            order.order_number,
        )
        raise PaymentGatewayError(
            "The payment gateway returned an unusable response. Please try again."
        )
    if response_currency and response_currency != PAYMENT_CURRENCY:
        logger.warning(
            "Razorpay order currency mismatch for order %s.",
            order.order_number,
        )
        raise PaymentGatewayError(
            "The payment gateway returned an unusable response. Please try again."
        )

    return {
        "id": gateway_order_id,
        "amount": amount_paise,
        "currency": PAYMENT_CURRENCY,
    }


def verify_payment_signature(gateway_order_id, gateway_payment_id, signature):
    """Verify a checkout callback signature using the official SDK method."""
    client = _client()
    try:
        client.utility.verify_payment_signature(
            {
                "razorpay_order_id": str(gateway_order_id),
                "razorpay_payment_id": str(gateway_payment_id),
                "razorpay_signature": str(signature),
            }
        )
    except SignatureVerificationError as exc:
        raise PaymentVerificationError(
            "The payment signature could not be verified."
        ) from exc
    except Exception as exc:
        logger.warning(
            "Razorpay payment signature verification failed (%s).",
            type(exc).__name__,
        )
        raise PaymentVerificationError(
            "The payment signature could not be verified."
        ) from exc
    return True


def fetch_payment(gateway_payment_id):
    """Fetch a payment from Razorpay so capture state is trusted server-side."""
    client = _client()
    try:
        return client.payment.fetch(str(gateway_payment_id))
    except Exception as exc:
        logger.warning(
            "Razorpay payment lookup failed (%s).",
            type(exc).__name__,
        )
        raise PaymentGatewayError(
            "The payment could not be checked with the gateway. Please try again."
        ) from exc


def verify_webhook_signature(raw_body, signature):
    """Verify the raw webhook body against ``X-Razorpay-Signature``.

    Verification happens before any payload parsing or database change. The
    webhook secret is separate from the payment key secret.
    """
    secret = str(getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "").strip()
    if not secret:
        raise PaymentConfigurationError(
            "Webhook verification is not configured."
        )
    validate_test_mode()
    if not signature:
        raise PaymentVerificationError("The webhook signature is missing.")

    client = razorpay.Client(
        auth=(
            str(getattr(settings, "RAZORPAY_KEY_ID", "") or ""),
            str(getattr(settings, "RAZORPAY_KEY_SECRET", "") or ""),
        )
    )
    try:
        client.utility.verify_webhook_signature(
            raw_body,
            str(signature),
            secret,
        )
    except SignatureVerificationError as exc:
        raise PaymentVerificationError(
            "The webhook signature could not be verified."
        ) from exc
    except Exception as exc:
        logger.warning(
            "Razorpay webhook signature verification failed (%s).",
            type(exc).__name__,
        )
        raise PaymentVerificationError(
            "The webhook signature could not be verified."
        ) from exc
    return True


def payment_matches_attempt(payment, attempt) -> tuple[bool, str]:
    """Check a fetched payment against the stored attempt.

    Returns ``(is_match, failure_code)``. Amount is compared in paise and the
    gateway order ID and currency must match exactly.
    """
    expected_order_id = str(attempt.gateway_order_id)
    if str((payment or {}).get("order_id") or "") != expected_order_id:
        return False, "gateway_order_mismatch"

    currency = str((payment or {}).get("currency") or "").upper()
    if currency != str(attempt.currency).upper():
        return False, "currency_mismatch"

    try:
        expected_paise = inr_to_paise(attempt.amount)
        actual_paise = int((payment or {}).get("amount"))
    except (PaymentGatewayError, TypeError, ValueError):
        return False, "amount_mismatch"
    if actual_paise != expected_paise:
        return False, "amount_mismatch"
    return True, ""


def payment_status(payment) -> str:
    """Return the lower-case gateway payment status."""
    return str((payment or {}).get("status") or "").strip().lower()
