"""Views for the SHOPY shopping cart."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from products.models import Product

from . import cart as cart_service


def _safe_next_url(request):
    """Return a validated local redirect target from the POST data."""
    next_url = request.POST.get("next", "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return None


def _submitted_quantity(request, default=None):
    """Parse the submitted quantity, using ``default`` when it is absent."""
    raw_quantity = request.POST.get("quantity")
    if raw_quantity is None or raw_quantity == "":
        return default
    try:
        return int(raw_quantity)
    except (TypeError, ValueError):
        return None


def cart_detail(request):
    """Display the cart using current database prices and stock."""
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

    return render(
        request,
        "cart/cart_detail.html",
        {
            "items": cart_data["items"],
            "cart_total": cart_data["total"],
            "cart_quantity": cart_data["quantity"],
        },
    )


@require_POST
def cart_add(request, product_id):
    """Add a product to the session cart after validating stock."""
    product = Product.objects.filter(pk=product_id).first()
    if product is None or not product.is_active:
        messages.error(request, "That product is not available.")
        return redirect(_safe_next_url(request) or "products:product_list")

    quantity = _submitted_quantity(request, default=1)
    if quantity is None:
        messages.error(request, "Enter a whole-number quantity of at least 1.")
        return redirect(_safe_next_url(request) or product.get_absolute_url())

    status = cart_service.add_product(request.session, product, quantity)
    if status == "added":
        messages.success(request, f"Added {product.name} to your cart.")
    elif status == "limited":
        messages.warning(
            request,
            f"Only {product.stock_quantity} of {product.name} available. "
            "Your cart was updated to the maximum quantity.",
        )
    elif status == "at_limit":
        messages.warning(
            request,
            f"You already have the maximum available quantity of "
            f"{product.name} in your cart ({product.stock_quantity}).",
        )
    elif status == "out_of_stock":
        messages.error(request, f"{product.name} is currently out of stock.")
    elif status == "invalid":
        messages.error(request, "Enter a whole-number quantity of at least 1.")
    else:
        messages.error(request, "That product is not available.")

    return redirect(_safe_next_url(request) or product.get_absolute_url())


@require_POST
def cart_update(request, product_id):
    """Update one cart line to a validated quantity."""
    quantity = _submitted_quantity(request)
    if quantity is None or quantity < 1:
        messages.error(request, "Quantity must be a whole number of at least 1.")
        return redirect("cart:detail")

    product = Product.objects.filter(pk=product_id).first()
    if product is None or not product.is_active:
        removed = cart_service.remove_product(request.session, product_id)
        if removed:
            label = product.name if product else "That item"
            messages.warning(
                request,
                f"{label} is no longer available and was removed from your cart.",
            )
        else:
            messages.info(request, "That product is not in your cart.")
        return redirect("cart:detail")

    status = cart_service.update_product(request.session, product, quantity)
    if status == "updated":
        messages.success(
            request,
            f"Updated {product.name} quantity to {quantity}.",
        )
    elif status == "limited":
        messages.warning(
            request,
            f"Only {product.stock_quantity} of {product.name} available. "
            f"Quantity set to {product.stock_quantity}.",
        )
    elif status == "out_of_stock":
        cart_service.remove_product(request.session, product_id)
        messages.warning(
            request,
            f"{product.name} is out of stock and was removed from your cart.",
        )
    elif status == "missing":
        messages.info(request, "That product is not in your cart.")
    elif status == "invalid":
        messages.error(request, "Quantity must be a whole number of at least 1.")
    else:
        messages.warning(
            request,
            f"{product.name} is no longer available and was removed from your cart.",
        )
        cart_service.remove_product(request.session, product_id)

    return redirect("cart:detail")


@require_POST
def cart_remove(request, product_id):
    """Remove one product from the session cart."""
    product = Product.objects.filter(pk=product_id).first()
    removed = cart_service.remove_product(request.session, product_id)

    if removed:
        label = product.name if product else "The item"
        messages.success(request, f"Removed {label} from your cart.")
    else:
        messages.info(request, "That product is not in your cart.")

    return redirect("cart:detail")
