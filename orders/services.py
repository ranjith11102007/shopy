"""Atomic order creation for the SHOPY checkout."""

from decimal import Decimal

from django.db import transaction

from cart import cart as cart_service
from products.models import Product

from .forms import CheckoutForm
from .models import CENTS, Order, OrderItem


class CheckoutError(Exception):
    """A checkout problem that can be shown safely to the customer."""


class DuplicateOrderError(CheckoutError):
    """Raised when the same checkout submission already created an order."""

    def __init__(self, order):
        self.order = order
        super().__init__("This checkout has already been submitted.")


def create_order_from_cart(user, session, shipping, submission_token=None):
    """Create an order and its items atomically from the current session cart.

    Products are reloaded and locked, then revalidated for active status and
    stock. All monetary values are calculated server-side with ``Decimal``.
    Stock is deducted and the cart is cleared only after a successful commit.
    """
    cart = cart_service.get_cart(session)
    if not cart:
        raise CheckoutError("Your cart is empty. Add a product before checking out.")

    shipping_form = CheckoutForm(data=shipping)
    if not shipping_form.is_valid():
        raise CheckoutError(
            "Your shipping details are incomplete or invalid. Please review them."
        )
    shipping_data = shipping_form.cleaned_data

    token = (submission_token or "").strip() or None

    with transaction.atomic():
        if token:
            existing = Order.objects.filter(submission_token=token).first()
            if existing is not None:
                raise DuplicateOrderError(existing)

        products = {
            product.pk: product
            for product in Product.objects.select_for_update().filter(
                pk__in=cart.keys()
            )
        }

        lines = []
        subtotal = Decimal("0.00")

        for product_id, quantity in cart.items():
            product = products.get(product_id)
            if product is None:
                raise CheckoutError(
                    "An item in your cart is no longer available. "
                    "Please review your cart."
                )
            if quantity < 1:
                raise CheckoutError(
                    "Your cart contains an invalid quantity. "
                    "Please review your cart."
                )
            if not product.is_active:
                raise CheckoutError(
                    f"{product.name} is no longer available. "
                    "Please remove it from your cart."
                )
            if product.stock_quantity < 1:
                raise CheckoutError(
                    f"{product.name} is out of stock. "
                    "Please remove it from your cart."
                )
            if quantity > product.stock_quantity:
                raise CheckoutError(
                    f"Only {product.stock_quantity} of {product.name} remain in "
                    "stock. Please update your cart and try again."
                )

            line_total = (product.price * quantity).quantize(CENTS)
            subtotal += line_total
            lines.append((product, quantity, line_total))

        subtotal = subtotal.quantize(CENTS)
        if subtotal <= Decimal("0.00"):
            raise CheckoutError(
                "Your order total is invalid. Please review your cart."
            )

        order = Order.objects.create(
            user=user,
            subtotal=subtotal,
            total_amount=subtotal,
            submission_token=token,
            **shipping_data,
        )

        OrderItem.objects.bulk_create(
            [
                OrderItem(
                    order=order,
                    product=product,
                    product_name=product.name,
                    product_price=product.price,
                    quantity=quantity,
                    line_total=line_total,
                )
                for product, quantity, line_total in lines
            ]
        )

        for product, quantity, _line_total in lines:
            new_stock = product.stock_quantity - quantity
            if new_stock < 0:
                raise CheckoutError(
                    f"{product.name} does not have enough stock. "
                    "Please update your cart and try again."
                )
            product.stock_quantity = new_stock
            product.save(update_fields=["stock_quantity", "updated_at"])

    cart_service.save_cart(session, {})
    return order
