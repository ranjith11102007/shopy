"""Session-backed shopping cart helpers for SHOPY.

The cart lives entirely in the Django session as a mapping of product IDs to
quantities. Product prices are never stored in the cart: every cart response
reads current prices, stock levels and availability from the database.
"""

from decimal import Decimal

from products.models import Product

SESSION_CART_KEY = "cart"
CENTS = Decimal("0.01")


def _clean_quantity(value):
    """Return a positive whole-number quantity, or ``None`` when invalid."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        quantity = value
    elif isinstance(value, str) and value.strip().isdigit():
        quantity = int(value.strip())
    else:
        return None
    if quantity < 1:
        return None
    return quantity


def get_cart(session):
    """Return a sanitised ``{product_id: quantity}`` cart from the session."""
    raw_cart = session.get(SESSION_CART_KEY, {})
    if not isinstance(raw_cart, dict):
        return {}

    cart = {}
    for product_id, quantity in raw_cart.items():
        try:
            product_id = int(product_id)
        except (TypeError, ValueError):
            continue
        if product_id < 1:
            continue
        quantity = _clean_quantity(quantity)
        if quantity is None:
            continue
        cart[product_id] = quantity
    return cart


def save_cart(session, cart):
    """Persist a sanitised cart in the session."""
    cleaned = {}
    for product_id, quantity in cart.items():
        try:
            product_id = int(product_id)
        except (TypeError, ValueError):
            continue
        quantity = _clean_quantity(quantity)
        if product_id < 1 or quantity is None:
            continue
        cleaned[str(product_id)] = quantity

    if cleaned:
        session[SESSION_CART_KEY] = cleaned
    else:
        session.pop(SESSION_CART_KEY, None)
    session.modified = True


def cart_count(session):
    """Return the total number of units in the cart."""
    return sum(get_cart(session).values())


def add_product(session, product, quantity):
    """Add ``quantity`` units of ``product`` and return a result status."""
    quantity = _clean_quantity(quantity)
    if quantity is None:
        return "invalid"
    if not product.is_active:
        return "unavailable"
    if product.stock_quantity < 1:
        return "out_of_stock"

    cart = get_cart(session)
    current_quantity = cart.get(product.pk, 0)
    maximum = product.stock_quantity
    target_quantity = current_quantity + quantity

    if target_quantity > maximum:
        cart[product.pk] = maximum
        save_cart(session, cart)
        if current_quantity == maximum:
            return "at_limit"
        return "limited"

    cart[product.pk] = target_quantity
    save_cart(session, cart)
    return "added"


def update_product(session, product, quantity):
    """Set a cart line to ``quantity`` and return a result status."""
    quantity = _clean_quantity(quantity)
    if quantity is None:
        return "invalid"

    cart = get_cart(session)
    if product.pk not in cart:
        return "missing"
    if not product.is_active:
        return "unavailable"
    if product.stock_quantity < 1:
        return "out_of_stock"

    maximum = product.stock_quantity
    if quantity > maximum:
        cart[product.pk] = maximum
        save_cart(session, cart)
        return "limited"

    cart[product.pk] = quantity
    save_cart(session, cart)
    return "updated"


def remove_product(session, product_id):
    """Remove one product from the cart; return whether it existed."""
    cart = get_cart(session)
    try:
        product_id = int(product_id)
    except (TypeError, ValueError):
        return False
    if product_id not in cart:
        return False

    del cart[product_id]
    save_cart(session, cart)
    return True


def build_cart(session):
    """Build current cart lines and totals from live database values.

    Missing, inactive and out-of-stock products are removed from the session.
    Quantities above current stock are reduced to the available amount. The
    caller receives the affected product names so it can explain the changes.
    """
    cart = get_cart(session)
    if not cart:
        return {
            "items": [],
            "total": Decimal("0.00"),
            "quantity": 0,
            "removed": [],
            "adjusted": [],
        }

    products = {
        product.pk: product
        for product in Product.objects.filter(pk__in=cart.keys()).select_related(
            "category"
        )
    }
    items = []
    removed = []
    adjusted = []
    changed = False
    total = Decimal("0.00")

    for product_id, quantity in list(cart.items()):
        product = products.get(product_id)

        if product is None or not product.is_active or product.stock_quantity < 1:
            removed.append(product.name if product else "An unavailable item")
            del cart[product_id]
            changed = True
            continue

        if quantity > product.stock_quantity:
            adjusted.append(product.name)
            quantity = product.stock_quantity
            cart[product_id] = quantity
            changed = True

        subtotal = (product.price * quantity).quantize(CENTS)
        total += subtotal
        items.append(
            {
                "product": product,
                "quantity": quantity,
                "subtotal": subtotal,
            }
        )

    if changed:
        save_cart(session, cart)

    return {
        "items": items,
        "total": total.quantize(CENTS),
        "quantity": sum(item["quantity"] for item in items),
        "removed": removed,
        "adjusted": adjusted,
    }
