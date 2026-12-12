"""Template helpers for product prices."""

from decimal import Decimal, InvalidOperation

from django import template
from django.conf import settings

register = template.Library()


@register.filter
def currency(value):
    """Format a decimal price with the configured SHOPY currency symbol."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return value
    return f"{settings.SHOPY_CURRENCY_SYMBOL}{amount:,.2f}"
