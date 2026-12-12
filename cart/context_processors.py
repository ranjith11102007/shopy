"""Template context for the SHOPY cart."""

from .cart import cart_count


def cart(request):
    """Expose the total cart quantity to every template."""
    return {"cart_item_count": cart_count(request.session)}
