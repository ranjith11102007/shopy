"""Views for SHOPY checkout, order confirmation and order history."""

import hashlib
import json
import logging
import secrets
from urllib.parse import urlsplit, urlunsplit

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


def _status_steps(order):
    """Build a progress timeline from the saved order status.

    Cancelled orders do not follow the normal pending → delivered path, so an
    empty timeline is returned and the template renders a cancellation note.
    """
    steps = list(Order.Status.values)[:5]
    if order.status == Order.Status.CANCELLED or order.status not in steps:
        return []
    current_index = steps.index(order.status)
    return [
        {
            "label": Order.Status(value).label,
            "done": index <= current_index,
            "current": index == current_index,
        }
        for index, value in enumerate(steps)
    ]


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
            "status_steps": _status_steps(order),
        },
    )


# Payment integration -------------------------------------------------------


def _json_error(message, status):
    """Return a safe JSON error without gateway or configuration details."""
    return JsonResponse({"error": message}, status=status)


# Hosts that are legitimately served over plain HTTP during local development
# and production-mode smoke tests. Stripe Checkout requires HTTPS everywhere else.
LOCAL_PAYMENT_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}


def _stripe_redirect_url(request, view_name: str, order_number: str) -> str:
    """Build a Stripe-safe absolute URL for a payment callback.

    Render terminates TLS and forwards requests over plain HTTP. When the proxy
    header is not trusted, ``request.build_absolute_uri`` would hand Stripe an
    ``http://`` return URL and session creation would fail. Public production
    hosts are therefore normalised to HTTPS.
    """
    url = request.build_absolute_uri(
        reverse(view_name, kwargs={"order_number": order_number})
    )
    if settings.DEBUG:
        return url

    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "http" and host not in LOCAL_PAYMENT_HOSTS:
        return urlunsplit(parts._replace(scheme="https"))
    return url


def _mark_attempt_captured(attempt, gateway_payment_id=""):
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
        locked.mark_captured(gateway_payment_id or locked.gateway_order_id)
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
        return locked


def _mark_attempt_failed(attempt, failure_code, failure_description, *, mark_order):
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
    return {
        "initiateUrl": reverse(
            "orders:payment_initiate",
            kwargs={"order_number": order.order_number},
        ),
        "confirmationUrl": order.get_confirmation_url(),
        "orderUrl": order.get_absolute_url(),
        "orderNumber": order.order_number,
        "currency": gateway.PAYMENT_CURRENCY,
        "testMode": gateway.test_mode_enabled(),
    }


@login_required
@require_GET
def payment_page(request, order_number):
    """Show the Stripe Test Mode checkout page for one owned, unpaid order."""
    order = get_object_or_404(
        Order.objects.prefetch_related("items"),
        order_number=order_number,
        user=request.user,
    )
    if order.payment_status == Order.PaymentStatus.SUCCESSFUL:
        messages.info(request, "This order has already been paid.")
        return redirect("orders:confirmation", order_number=order.order_number)
    if order.status == Order.Status.CANCELLED:
        messages.error(request, "This order was cancelled and cannot be paid.")
        return redirect("orders:order_detail", order_number=order.order_number)
    if order.is_cod:
        messages.info(request, "This order uses cash on delivery. No online payment is required.")
        return redirect("orders:order_detail", order_number=order.order_number)

    try:
        gateway_ready = gateway.gateway_configured()
    except gateway.PaymentConfigurationError:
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
    """Create a server-side Stripe Checkout Session for an owned, payable order."""
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    if order.payment_status == Order.PaymentStatus.SUCCESSFUL:
        return _json_error("This order has already been paid.", 409)
    if order.status == Order.Status.CANCELLED:
        return _json_error("This order was cancelled and cannot be paid.", 409)
    if order.is_cod:
        return _json_error("This order uses cash on delivery.", 409)

    success_url = (
        _stripe_redirect_url(request, "orders:payment_success", order.order_number)
        + "?session_id={CHECKOUT_SESSION_ID}"
    )
    cancel_url = (
        _stripe_redirect_url(request, "orders:payment_cancel", order.order_number)
        + "?session_id={CHECKOUT_SESSION_ID}"
    )

    try:
        result = gateway.create_checkout_session(
            order,
            success_url=success_url,
            cancel_url=cancel_url,
        )
    except gateway.PaymentConfigurationError:
        return _json_error("Online payment is not configured right now.", 503)
    except gateway.PaymentGatewayError as exc:
        # Messages raised by the gateway layer contain only safe, generic details.
        return _json_error(str(exc), 502)

    try:
        attempt = PaymentAttempt.objects.create(
            order=order,
            provider=PaymentAttempt.Provider.STRIPE,
            gateway_order_id=result["id"],
            amount=order.total_amount,
            currency=result["currency"],
            status=PaymentAttempt.Status.CREATED,
            is_test_mode=gateway.test_mode_enabled(),
        )
    except IntegrityError:
        logger.warning("Duplicate gateway session id returned for order %s.", order.order_number)
        return _json_error("The payment could not be started right now. Please try again.", 502)

    return JsonResponse({"checkout_url": result["url"], "session_id": attempt.gateway_order_id})


@login_required
@require_GET
def payment_success(request, order_number):
    """Verify a Stripe Checkout Session on return and mark order paid if captured."""
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    session_id = (request.GET.get("session_id") or "").strip()
    if not session_id:
        messages.warning(request, "Payment session is missing. Please check your order status.")
        return redirect("orders:order_detail", order_number=order.order_number)

    attempt = (
        PaymentAttempt.objects.select_related("order")
        .filter(gateway_order_id=session_id, order__user=request.user)
        .first()
    )
    if attempt is None:
        messages.error(request, "The payment attempt was not found for this order.")
        return redirect("orders:order_detail", order_number=order.order_number)

    if (
        attempt.status == PaymentAttempt.Status.CAPTURED
        or attempt.order.payment_status == Order.PaymentStatus.SUCCESSFUL
    ):
        messages.success(request, "Payment received and verified.")
        return redirect("orders:confirmation", order_number=order.order_number)

    try:
        session = gateway.retrieve_checkout_session(session_id)
    except (gateway.PaymentConfigurationError, gateway.PaymentGatewayError):
        messages.warning(request, "We could not verify the payment yet. Please refresh in a moment.")
        return redirect("orders:order_detail", order_number=order.order_number)

    matched, failure_code = gateway.session_matches_attempt(session, attempt)
    if not matched:
        _mark_attempt_failed(attempt, failure_code, "The gateway payment did not match the stored order.", mark_order=False)
        messages.error(request, "The payment details did not match this order.")
        return redirect("orders:order_detail", order_number=order.order_number)

    if gateway.session_is_paid(session):
        _mark_attempt_captured(attempt, gateway.session_payment_id(session))
        messages.success(request, "Payment received and verified.")
        return redirect("orders:confirmation", order_number=order.order_number)

    messages.warning(request, "Payment is not completed yet. If you paid, it will update shortly.")
    return redirect("orders:order_detail", order_number=order.order_number)


@login_required
@require_GET
def payment_cancel(request, order_number):
    """Handle user-cancelled Stripe Checkout return."""
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    session_id = (request.GET.get("session_id") or "").strip()
    if session_id:
        attempt = (
            PaymentAttempt.objects.select_related("order")
            .filter(gateway_order_id=session_id, order__user=request.user)
            .first()
        )
        if attempt and attempt.status == PaymentAttempt.Status.CREATED and not attempt.order.is_paid:
            with transaction.atomic():
                locked = PaymentAttempt.objects.select_for_update().select_related("order").get(pk=attempt.pk)
                if locked.status == PaymentAttempt.Status.CREATED and locked.order.payment_status != Order.PaymentStatus.SUCCESSFUL:
                    locked.status = PaymentAttempt.Status.CANCELLED
                    locked.save(update_fields=["status", "updated_at"])
                    locked.order.payment_status = Order.PaymentStatus.CANCELLED
                    locked.order.save(update_fields=["payment_status", "updated_at"])
    messages.info(request, "Payment was cancelled. You can try again when ready.")
    return redirect("orders:order_detail", order_number=order.order_number)


@csrf_exempt
@require_POST
def payment_webhook(request):
    """Receive Stripe webhooks after strict signature verification."""
    raw_body = request.body
    signature = request.headers.get("Stripe-Signature", "").strip()
    if not signature:
        return _json_error("The webhook signature is missing.", 400)

    try:
        event = gateway.verify_webhook_signature(raw_body, signature)
    except gateway.PaymentConfigurationError:
        return _json_error("Webhook verification is not configured.", 503)
    except gateway.PaymentVerificationError:
        logger.warning("Rejected a Stripe webhook with an invalid signature.")
        return _json_error("The webhook signature is invalid.", 400)

    event_type = str(event.get("type") or "").strip() if isinstance(event, dict) else str(getattr(event, "type", "") or "")
    event_id = str(event.get("id") or "").strip() if isinstance(event, dict) else str(getattr(event, "id", "") or "")
    if not event_id:
        event_id = hashlib.sha256(raw_body).hexdigest()

    data_object = {}
    if isinstance(event, dict):
        data_object = ((event.get("data") or {}).get("object") or {})
    else:
        data = getattr(event, "data", None)
        data_object = getattr(data, "object", None) or {}

    session_id = str((data_object.get("id") if isinstance(data_object, dict) else getattr(data_object, "id", "")) or "")
    payment_id = ""
    if isinstance(data_object, dict):
        payment_id = str(data_object.get("payment_intent") or "")
    else:
        payment_id = str(getattr(data_object, "payment_intent", "") or "")

    try:
        with transaction.atomic():
            evt, created = PaymentWebhookEvent.objects.get_or_create(
                event_id=event_id,
                defaults={
                    "event_type": event_type,
                    "gateway_order_id": session_id,
                    "gateway_payment_id": payment_id,
                },
            )
            if not created:
                return JsonResponse({"status": "duplicate"})

            if event_type not in {"checkout.session.completed", "checkout.session.async_payment_failed", "checkout.session.expired"}:
                evt.processed = True
                evt.note = "ignored_event"
                evt.save(update_fields=["processed", "note"])
                return JsonResponse({"status": "ignored"})

            attempt = (
                PaymentAttempt.objects.select_for_update()
                .select_related("order")
                .filter(gateway_order_id=session_id)
                .first()
            )
            if attempt is None:
                evt.processed = True
                evt.note = "unknown_order"
                evt.save(update_fields=["processed", "note"])
                return JsonResponse({"status": "ignored", "reason": "unknown_order"})

            if attempt.status == PaymentAttempt.Status.CAPTURED or attempt.order.payment_status == Order.PaymentStatus.SUCCESSFUL:
                evt.processed = True
                evt.note = "already_captured"
                evt.save(update_fields=["processed", "note"])
                return JsonResponse({"status": "ignored", "reason": "already_captured"})

            if event_type == "checkout.session.completed":
                matched, failure_code = gateway.session_matches_attempt(data_object, attempt)
                paid = gateway.session_is_paid(data_object)
                if matched and paid:
                    attempt.mark_captured(payment_id or session_id)
                    attempt.save(update_fields=["gateway_payment_id", "status", "signature_verified", "failure_code", "failure_description", "verified_at", "updated_at"])
                    attempt.order.payment_status = Order.PaymentStatus.SUCCESSFUL
                    attempt.order.save(update_fields=["payment_status", "updated_at"])
                    evt.processed = True
                    evt.note = "captured"
                    evt.save(update_fields=["processed", "note"])
                    return JsonResponse({"status": "captured"})
                attempt.status = PaymentAttempt.Status.FAILED
                attempt.failure_code = failure_code or "not_paid"
                attempt.signature_verified = True
                attempt.save(update_fields=["status", "failure_code", "signature_verified", "updated_at"])
                attempt.order.payment_status = Order.PaymentStatus.FAILED
                attempt.order.save(update_fields=["payment_status", "updated_at"])
                evt.processed = True
                evt.note = "failed"
                evt.save(update_fields=["processed", "note"])
                return JsonResponse({"status": "failed"})

            # expired / async_payment_failed
            attempt.status = PaymentAttempt.Status.FAILED
            attempt.failure_code = event_type[:80]
            attempt.signature_verified = True
            attempt.save(update_fields=["status", "failure_code", "signature_verified", "updated_at"])
            attempt.order.payment_status = Order.PaymentStatus.FAILED
            attempt.order.save(update_fields=["payment_status", "updated_at"])
            evt.processed = True
            evt.note = "failed"
            evt.save(update_fields=["processed", "note"])
            return JsonResponse({"status": "failed"})
    except IntegrityError:
        return JsonResponse({"status": "duplicate"})
