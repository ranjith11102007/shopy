"""Views for SHOPY checkout, order confirmation and order history."""

import hashlib
import json
import logging
import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from cart import cart as cart_service

from . import gateway
from .forms import CheckoutForm
from .models import (
    Order,
    PaymentAttempt,
    PaymentWebhookEvent,
)
from .services import (
    CheckoutError,
    DuplicateOrderError,
    create_order_from_cart,
)

logger = logging.getLogger(__name__)

CHECKOUT_SHIPPING_KEY = "checkout_shipping"
CHECKOUT_TOKEN_KEY = "checkout_token"
LAST_ORDER_KEY = "last_order_number"

ORDER_PAGE_SIZE = 10


def _build_checkout_cart(request):
    """Build the live cart and explain any lines changed by the database."""
    cart_data = cart_service.build_cart(request.session)

    if cart_data["removed"]:
        messages.warning(
            request,
            "Items removed because they are no longer available: "
            + ", ".join(cart_data["removed"])
            + ".",
        )
    if cart_data["adjusted"]:
        messages.warning(
            request,
            "Quantity adjusted to the available stock for: "
            + ", ".join(cart_data["adjusted"])
            + ".",
        )
    return cart_data


def _ensure_checkout_token(request):
    """Return the session's checkout token, creating one when needed."""
    token = request.session.get(CHECKOUT_TOKEN_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        request.session[CHECKOUT_TOKEN_KEY] = token
        request.session.modified = True
    return token


def _finish_checkout_session(request, order):
    """Consume the checkout draft and remember the completed order."""
    request.session.pop(CHECKOUT_TOKEN_KEY, None)
    request.session.pop(CHECKOUT_SHIPPING_KEY, None)
    request.session[LAST_ORDER_KEY] = order.order_number
    request.session.modified = True


def _last_completed_order(request):
    """Return the last order completed in this session, if still owned."""
    order_number = request.session.get(LAST_ORDER_KEY)
    if not order_number:
        return None
    return Order.objects.filter(
        order_number=order_number,
        user=request.user,
    ).first()


@login_required
@require_http_methods(["GET", "POST"])
def checkout(request):
    """Show shipping details, then move to an explicit order review."""
    cart_data = _build_checkout_cart(request)
    if not cart_data["items"]:
        messages.info(
            request,
            "Your cart is empty. Add a product before checking out.",
        )
        return redirect("cart:detail")

    token = _ensure_checkout_token(request)

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            request.session[CHECKOUT_SHIPPING_KEY] = form.cleaned_data
            request.session.modified = True
            return redirect("orders:checkout_review")
    else:
        initial = request.session.get(CHECKOUT_SHIPPING_KEY) or {
            "full_name": request.user.get_full_name() or request.user.username,
            "email": request.user.email,
        }
        form = CheckoutForm(initial=initial)

    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "items": cart_data["items"],
            "cart_total": cart_data["total"],
            "cart_quantity": cart_data["quantity"],
            "checkout_token": token,
        },
    )


@login_required
@require_GET
def checkout_review(request):
    """Display the full order review before the customer places the order."""
    cart_data = _build_checkout_cart(request)
    if not cart_data["items"]:
        messages.info(
            request,
            "Your cart is empty. Add a product before checking out.",
        )
        return redirect("cart:detail")

    shipping = request.session.get(CHECKOUT_SHIPPING_KEY)
    if not shipping:
        messages.info(request, "Enter your shipping details to continue.")
        return redirect("orders:checkout")

    shipping_form = CheckoutForm(data=shipping)
    if not shipping_form.is_valid():
        request.session.pop(CHECKOUT_SHIPPING_KEY, None)
        messages.error(
            request,
            "Please check your shipping details and try again.",
        )
        return redirect("orders:checkout")

    return render(
        request,
        "orders/checkout_review.html",
        {
            "items": cart_data["items"],
            "cart_total": cart_data["total"],
            "cart_quantity": cart_data["quantity"],
            "shipping": shipping_form.cleaned_data,
            "checkout_token": _ensure_checkout_token(request),
        },
    )


@login_required
@require_POST
def place_order(request):
    """Create the order atomically after revalidating the cart and token."""
    submitted_token = request.POST.get("checkout_token", "").strip()
    expected_token = request.session.get(CHECKOUT_TOKEN_KEY)

    if (
        not expected_token
        or not submitted_token
        or not secrets.compare_digest(
            str(expected_token).encode("utf-8"),
            submitted_token.encode("utf-8"),
        )
    ):
        last_order = _last_completed_order(request)
        if last_order is not None:
            messages.info(request, "This order has already been placed.")
            return redirect(
                "orders:confirmation",
                order_number=last_order.order_number,
            )
        messages.error(
            request,
            "Your checkout session expired. Please review your details and "
            "try again.",
        )
        return redirect("orders:checkout")

    shipping = request.session.get(CHECKOUT_SHIPPING_KEY)
    if not shipping:
        messages.error(
            request,
            "Your shipping details were not found. Please enter them again.",
        )
        return redirect("orders:checkout")

    try:
        order = create_order_from_cart(
            user=request.user,
            session=request.session,
            shipping=shipping,
            submission_token=expected_token,
        )
    except DuplicateOrderError as exc:
        if exc.order.user_id != request.user.pk:
            messages.error(
                request,
                "We could not place that order. Please review your cart and "
                "try again.",
            )
            return redirect("orders:checkout")
        _finish_checkout_session(request, exc.order)
        messages.info(request, "This order has already been placed.")
        return redirect(
            "orders:confirmation",
            order_number=exc.order.order_number,
        )
    except CheckoutError as exc:
        messages.error(request, str(exc))
        return redirect("orders:checkout_review")
    except IntegrityError:
        existing = Order.objects.filter(
            submission_token=expected_token,
            user=request.user,
        ).first()
        if existing is not None:
            _finish_checkout_session(request, existing)
            messages.info(request, "This order has already been placed.")
            return redirect(
                "orders:confirmation",
                order_number=existing.order_number,
            )
        logger.exception("Integrity error while placing an order")
        messages.error(
            request,
            "We could not place your order right now. Your cart has been kept. "
            "Please try again.",
        )
        return redirect("orders:checkout_review")
    except DatabaseError:
        logger.exception("Database error while placing an order")
        messages.error(
            request,
            "We could not place your order right now. Your cart has been kept. "
            "Please try again.",
        )
        return redirect("orders:checkout_review")

    _finish_checkout_session(request, order)
    if order.is_cod:
        messages.success(
            request,
            f"Order {order.order_number} was placed successfully. Cash on delivery selected.",
        )
    else:
        messages.success(
            request,
            f"Order {order.order_number} was placed successfully. "
            "Payment remains pending.",
        )
    return redirect(
        "orders:confirmation",
        order_number=order.order_number,
    )


@login_required
@require_GET
def order_confirmation(request, order_number):
    """Show the confirmation for one order owned by the signed-in customer."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items", "payment_attempts"),
        order_number=order_number,
        user=request.user,
    )
    return render(
        request,
        "orders/confirmation.html",
        {
            "order": order,
            "last_payment_attempt": order.payment_attempts.first(),
        },
    )


@login_required
@require_GET
def order_list(request):
    """Show the signed-in customer's orders, newest first, with pagination."""
    orders = (
        Order.objects.filter(user=request.user)
        .prefetch_related("items")
        .order_by("-created_at", "-pk")
    )
    paginator = Paginator(orders, ORDER_PAGE_SIZE)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_range = paginator.get_elided_page_range(page_obj.number)

    return render(
        request,
        "orders/order_list.html",
        {
            "orders": page_obj.object_list,
            "page_obj": page_obj,
            "page_range": page_range,
            "ellipsis": Paginator.ELLIPSIS,
            "order_count": paginator.count,
        },
    )


@login_required
@require_GET
def order_detail(request, order_number):
    """Show one order only when it belongs to the signed-in customer."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items", "payment_attempts"),
        order_number=order_number,
        user=request.user,
    )
    return render(
        request,
        "orders/order_detail.html",
        {
            "order": order,
            "last_payment_attempt": order.payment_attempts.first(),
        },
    )


# Payment integration -------------------------------------------------------


def _json_error(message, status):
    """Return a safe JSON error without gateway or configuration details."""
    return JsonResponse({"error": message}, status=status)


def _record_authorized_attempt(attempt, gateway_payment_id):
    """Record an authenticated but not-yet-captured payment."""
    with transaction.atomic():
        locked = (
            PaymentAttempt.objects.select_for_update()
            .select_related("order")
            .get(pk=attempt.pk)
        )
        if (
            locked.status == PaymentAttempt.Status.CAPTURED
            or locked.order.payment_status == Order.PaymentStatus.SUCCESSFUL
        ):
            return locked
        locked.status = PaymentAttempt.Status.AUTHORIZED
        locked.gateway_payment_id = str(gateway_payment_id)
        locked.signature_verified = True
        locked.verified_at = timezone.now()
        locked.save(
            update_fields=[
                "status",
                "gateway_payment_id",
                "signature_verified",
                "verified_at",
                "updated_at",
            ]
        )
    return locked


def _record_failed_attempt(attempt, failure_code, failure_description, *, mark_order):
    """Record a safe failure without ever downgrading a verified capture."""
    with transaction.atomic():
        locked = (
            PaymentAttempt.objects.select_for_update()
            .select_related("order")
            .get(pk=attempt.pk)
        )
        if (
            locked.status == PaymentAttempt.Status.CAPTURED
            or locked.order.payment_status == Order.PaymentStatus.SUCCESSFUL
        ):
            return locked
        locked.status = PaymentAttempt.Status.FAILED
        locked.signature_verified = True
        locked.failure_code = str(failure_code or "")[:80]
        locked.failure_description = str(failure_description or "")[:2000]
        locked.save(
            update_fields=[
                "status",
                "signature_verified",
                "failure_code",
                "failure_description",
                "updated_at",
            ]
        )
        if mark_order:
            locked.order.payment_status = Order.PaymentStatus.FAILED
            locked.order.save(update_fields=["payment_status", "updated_at"])
    return locked


def _payment_config(order):
    """Build the browser-safe configuration for the payment page."""
    return {
        "initiateUrl": reverse(
            "orders:payment_initiate",
            kwargs={"order_number": order.order_number},
        ),
        "callbackUrl": reverse("orders:payment_callback"),
        "cancelUrl": reverse("orders:payment_cancel"),
        "confirmationUrl": order.get_confirmation_url(),
        "orderUrl": order.get_absolute_url(),
        "orderNumber": order.order_number,
        "currency": gateway.PAYMENT_CURRENCY,
        "testMode": gateway.test_mode_enabled(),
    }


@login_required
@require_GET
def payment_page(request, order_number):
    """Show the TEST MODE checkout page for one owned, unpaid order."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items"),
        order_number=order_number,
        user=request.user,
    )
    if order.payment_status == Order.PaymentStatus.SUCCESSFUL:
        messages.info(request, "This order has already been paid.")
        return redirect(
            "orders:confirmation",
            order_number=order.order_number,
        )
    if order.status == Order.Status.CANCELLED:
        messages.error(request, "This order was cancelled and cannot be paid.")
        return redirect(
            "orders:order_detail",
            order_number=order.order_number,
        )
    if order.is_cod:
        messages.info(request, "This order uses cash on delivery. No online payment is required.")
        return redirect(
            "orders:order_detail",
            order_number=order.order_number,
        )

    try:
        gateway_ready = gateway.gateway_configured()
    except gateway.PaymentConfigurationError:
        logger.error("Razorpay configuration rejected: Test Mode only.")
        gateway_ready = False

    return render(
        request,
        "orders/payment.html",
        {
            "order": order,
            "payment_config": _payment_config(order),
            "gateway_ready": gateway_ready,
        },
    )


@login_required
@require_POST
def payment_initiate(request, order_number):
    """Create a server-side gateway order for an owned, payable order.

    The browser never supplies the amount: it is always recalculated from the
    stored order total. The response contains only the public key ID, gateway
    order ID, currency and paise amount.
    """
    order = get_object_or_404(
        Order,
        order_number=order_number,
        user=request.user,
    )
    if order.payment_status == Order.PaymentStatus.SUCCESSFUL:
        return _json_error("This order has already been paid.", 409)
    if order.status == Order.Status.CANCELLED:
        return _json_error("This order was cancelled and cannot be paid.", 409)

    try:
        result = gateway.create_gateway_order(order)
    except gateway.PaymentConfigurationError:
        return _json_error("Online payment is not configured right now.", 503)
    except gateway.PaymentGatewayError:
        return _json_error(
            "The payment could not be started right now. Please try again.",
            502,
        )

    try:
        attempt = PaymentAttempt.objects.create(
            order=order,
            provider=PaymentAttempt.Provider.RAZORPAY,
            gateway_order_id=result["id"],
            amount=order.total_amount,
            currency=result["currency"],
            status=PaymentAttempt.Status.CREATED,
            is_test_mode=gateway.test_mode_enabled(),
        )
    except IntegrityError:
        logger.warning(
            "Duplicate gateway order id returned for order %s.",
            order.order_number,
        )
        return _json_error(
            "The payment could not be started right now. Please try again.",
            502,
        )

    return JsonResponse(
        {
            "key_id": settings.RAZORPAY_KEY_ID,
            "gateway_order_id": attempt.gateway_order_id,
            "currency": attempt.currency,
            "amount": result["amount"],
        }
    )


@login_required
@require_POST
def payment_cancel(request):
    """Record an owner's checkout cancellation without touching paid orders.

    Razorpay Checkout reports dismissal only to the browser, so the page tells
    the server. Only an unpaid, still-created attempt can be cancelled, and a
    later verified capture may always upgrade the attempt safely.
    """
    gateway_order_id = request.POST.get("gateway_order_id", "").strip()
    if not gateway_order_id:
        return _json_error("The payment attempt is missing.", 400)

    attempt = (
        PaymentAttempt.objects.select_related("order")
        .filter(
            gateway_order_id=gateway_order_id,
            order__user=request.user,
        )
        .first()
    )
    if attempt is None:
        return _json_error("The payment attempt was not found.", 404)

    with transaction.atomic():
        locked = (
            PaymentAttempt.objects.select_for_update()
            .select_related("order")
            .get(pk=attempt.pk)
        )
        if (
            locked.status == PaymentAttempt.Status.CAPTURED
            or locked.order.payment_status == Order.PaymentStatus.SUCCESSFUL
        ):
            return JsonResponse(
                {
                    "status": "already_processed",
                    "redirect_url": locked.order.get_confirmation_url(),
                }
            )
        if locked.status == PaymentAttempt.Status.CREATED:
            locked.status = PaymentAttempt.Status.CANCELLED
            locked.save(update_fields=["status", "updated_at"])
            locked.order.payment_status = Order.PaymentStatus.CANCELLED
            locked.order.save(update_fields=["payment_status", "updated_at"])

    return JsonResponse({"status": "cancelled"})


@login_required
@require_POST
def payment_callback(request):
    """Verify the checkout callback before marking an order paid.

    The signature is checked with the official SDK method, then the payment is
    fetched from Razorpay so the captured state, order, amount and currency are
    trusted server-side. Browser-reported success alone is never enough.
    """
    gateway_order_id = request.POST.get("razorpay_order_id", "").strip()
    gateway_payment_id = request.POST.get("razorpay_payment_id", "").strip()
    signature = request.POST.get("razorpay_signature", "").strip()

    if not (gateway_order_id and gateway_payment_id and signature):
        return _json_error("The payment callback is incomplete.", 400)

    try:
        gateway.verify_payment_signature(
            gateway_order_id,
            gateway_payment_id,
            signature,
        )
    except gateway.PaymentConfigurationError:
        return _json_error("Online payment is not configured right now.", 503)
    except gateway.PaymentVerificationError:
        logger.warning("Rejected a payment callback with an invalid signature.")
        return _json_error("The payment could not be verified.", 400)

    attempt = (
        PaymentAttempt.objects.select_related("order")
        .filter(
            gateway_order_id=gateway_order_id,
            order__user=request.user,
        )
        .first()
    )
    if attempt is None:
        return _json_error("The payment attempt was not found.", 400)

    if (
        attempt.status == PaymentAttempt.Status.CAPTURED
        or attempt.order.payment_status == Order.PaymentStatus.SUCCESSFUL
    ):
        return JsonResponse(
            {
                "status": "already_processed",
                "redirect_url": attempt.order.get_confirmation_url(),
            }
        )

    try:
        payment = gateway.fetch_payment(gateway_payment_id)
    except gateway.PaymentConfigurationError:
        return _json_error("Online payment is not configured right now.", 503)
    except gateway.PaymentGatewayError:
        return _json_error(
            "The payment could not be checked right now. Please try again.",
            502,
        )

    state = gateway.payment_status(payment)
    if state == "failed":
        order = _record_failed_attempt(
            attempt,
            (payment or {}).get("error_code") or "payment_failed",
            (payment or {}).get("error_description") or "",
            mark_order=True,
        ).order
        return JsonResponse(
            {
                "status": "failed",
                "redirect_url": order.get_absolute_url(),
            },
            status=409,
        )
    if state != "captured":
        order = _record_authorized_attempt(
            attempt,
            gateway_payment_id,
        ).order
        return JsonResponse(
            {
                "status": "not_captured",
                "redirect_url": order.get_absolute_url(),
            },
            status=409,
        )

    matched, failure_code = gateway.payment_matches_attempt(payment, attempt)
    if not matched:
        _record_failed_attempt(
            attempt,
            failure_code,
            "The gateway payment did not match the stored order.",
            mark_order=False,
        )
        return _json_error(
            "The payment details did not match this order.",
            400,
        )

    with transaction.atomic():
        locked = (
            PaymentAttempt.objects.select_for_update()
            .select_related("order")
            .get(pk=attempt.pk)
        )
        if (
            locked.status == PaymentAttempt.Status.CAPTURED
            or locked.order.payment_status == Order.PaymentStatus.SUCCESSFUL
        ):
            return JsonResponse(
                {
                    "status": "already_processed",
                    "redirect_url": locked.order.get_confirmation_url(),
                }
            )

        locked.mark_captured(gateway_payment_id)
        locked.signature_verified = True
        locked.save(
            update_fields=[
                "gateway_payment_id",
                "status",
                "signature_verified",
                "failure_code",
                "failure_description",
                "verified_at",
                "updated_at",
            ]
        )
        locked.order.payment_status = Order.PaymentStatus.SUCCESSFUL
        locked.order.save(update_fields=["payment_status", "updated_at"])

    messages.success(request, "Payment received and verified.")
    return JsonResponse(
        {
            "status": "captured",
            "redirect_url": locked.order.get_confirmation_url(),
        }
    )


def _webhook_event_id(request, raw_body):
    """Return a stable deduplication key for a webhook delivery."""
    header = (request.headers.get("X-Razorpay-Event-Id") or "").strip()
    if header:
        return header[:128]
    return hashlib.sha256(raw_body).hexdigest()


def _webhook_entity(payload):
    """Return the payment entity from a Razorpay webhook payload."""
    data = payload.get("payload") or {}
    payment = data.get("payment") or {}
    return payment.get("entity") or {}


def _handle_captured_webhook(
    event_id,
    event_type,
    gateway_order_id,
    gateway_payment_id,
    entity,
):
    """Apply a signature-verified captured-payment event idempotently."""
    try:
        with transaction.atomic():
            event, created = PaymentWebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={
                    "event_type": event_type,
                    "gateway_order_id": gateway_order_id,
                    "gateway_payment_id": gateway_payment_id,
                },
            )
            if not created:
                return JsonResponse({"status": "duplicate"})

            attempt = (
                PaymentAttempt.objects.select_for_update()
                .select_related("order")
                .filter(gateway_order_id=gateway_order_id)
                .first()
            )
            if attempt is None:
                event.processed = True
                event.note = "unknown_order"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "ignored", "reason": "unknown_order"}
                )

            if (
                attempt.status == PaymentAttempt.Status.CAPTURED
                or attempt.order.payment_status
                == Order.PaymentStatus.SUCCESSFUL
            ):
                event.processed = True
                event.note = "already_captured"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "ignored", "reason": "already_captured"}
                )

            if str(entity.get("status") or "").strip().lower() != "captured":
                event.processed = True
                event.note = "not_captured"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "ignored", "reason": "not_captured"}
                )

            try:
                expected_paise = gateway.inr_to_paise(attempt.amount)
                actual_paise = int(entity.get("amount"))
            except (gateway.PaymentGatewayError, TypeError, ValueError):
                actual_paise = None
                expected_paise = None

            if (
                actual_paise is None
                or actual_paise != expected_paise
                or str(entity.get("currency") or "").upper()
                != attempt.currency.upper()
                or str(entity.get("order_id") or "") != attempt.gateway_order_id
            ):
                event.processed = True
                event.note = "amount_or_order_mismatch"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "rejected", "reason": "mismatch"},
                    status=400,
                )

            attempt.mark_captured(gateway_payment_id)
            attempt.signature_verified = True
            attempt.save(
                update_fields=[
                    "gateway_payment_id",
                    "status",
                    "signature_verified",
                    "failure_code",
                    "failure_description",
                    "verified_at",
                    "updated_at",
                ]
            )
            attempt.order.payment_status = Order.PaymentStatus.SUCCESSFUL
            attempt.order.save(update_fields=["payment_status", "updated_at"])

            event.processed = True
            event.note = "captured"
            event.save(update_fields=["processed", "note"])
            return JsonResponse({"status": "captured"})
    except IntegrityError:
        return JsonResponse({"status": "duplicate"})


def _handle_failed_webhook(
    event_id,
    event_type,
    gateway_order_id,
    gateway_payment_id,
    entity,
):
    """Apply a signature-verified failed-payment event without downgrading."""
    try:
        with transaction.atomic():
            event, created = PaymentWebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={
                    "event_type": event_type,
                    "gateway_order_id": gateway_order_id,
                    "gateway_payment_id": gateway_payment_id,
                },
            )
            if not created:
                return JsonResponse({"status": "duplicate"})

            attempt = (
                PaymentAttempt.objects.select_for_update()
                .select_related("order")
                .filter(gateway_order_id=gateway_order_id)
                .first()
            )
            if attempt is None:
                event.processed = True
                event.note = "unknown_order"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "ignored", "reason": "unknown_order"}
                )

            if (
                attempt.status == PaymentAttempt.Status.CAPTURED
                or attempt.order.payment_status
                == Order.PaymentStatus.SUCCESSFUL
            ):
                event.processed = True
                event.note = "ignored_after_capture"
                event.save(update_fields=["processed", "note"])
                return JsonResponse(
                    {"status": "ignored", "reason": "already_captured"}
                )

            attempt.status = PaymentAttempt.Status.FAILED
            attempt.signature_verified = True
            attempt.failure_code = str(
                entity.get("error_code") or "payment_failed"
            )[:80]
            attempt.failure_description = str(
                entity.get("error_description") or ""
            )[:2000]
            attempt.save(
                update_fields=[
                    "status",
                    "signature_verified",
                    "failure_code",
                    "failure_description",
                    "updated_at",
                ]
            )
            attempt.order.payment_status = Order.PaymentStatus.FAILED
            attempt.order.save(update_fields=["payment_status", "updated_at"])

            event.processed = True
            event.note = "failed"
            event.save(update_fields=["processed", "note"])
            return JsonResponse({"status": "failed"})
    except IntegrityError:
        return JsonResponse({"status": "duplicate"})


@csrf_exempt
@require_POST
def payment_webhook(request):
    """Receive Razorpay webhooks after strict raw-body signature checks.

    No payload field is parsed and no database change is made before the
    signature is verified. Callback and webhook verification stay separate:
    this endpoint uses the webhook secret, never the payment key secret.
    """
    raw_body = request.body
    signature = request.headers.get("X-Razorpay-Signature", "").strip()
    if not signature:
        return _json_error("The webhook signature is missing.", 400)

    try:
        body_text = raw_body.decode("utf-8")
    except UnicodeDecodeError:
        return _json_error("The webhook payload is invalid.", 400)

    try:
        gateway.verify_webhook_signature(body_text, signature)
    except gateway.PaymentConfigurationError:
        return _json_error("Webhook verification is not configured.", 503)
    except gateway.PaymentVerificationError:
        logger.warning("Rejected a Razorpay webhook with an invalid signature.")
        return _json_error("The webhook signature is invalid.", 400)

    try:
        payload = json.loads(body_text)
    except (TypeError, ValueError):
        return _json_error("The webhook payload is invalid.", 400)
    if not isinstance(payload, dict):
        return _json_error("The webhook payload is invalid.", 400)

    event_type = str(payload.get("event") or "").strip()
    entity = _webhook_entity(payload)
    gateway_order_id = str(entity.get("order_id") or "").strip()
    gateway_payment_id = str(entity.get("id") or "").strip()
    event_id = _webhook_event_id(request, raw_body)

    if event_type == "payment.captured":
        return _handle_captured_webhook(
            event_id,
            event_type,
            gateway_order_id,
            gateway_payment_id,
            entity,
        )
    if event_type == "payment.failed":
        return _handle_failed_webhook(
            event_id,
            event_type,
            gateway_order_id,
            gateway_payment_id,
            entity,
        )

    return JsonResponse({"status": "ignored", "reason": "unsupported_event"})
