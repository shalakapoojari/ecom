"""Custom template filters for currency formatting and URL helpers."""

from decimal import Decimal, InvalidOperation
from django import template

register = template.Library()


@register.filter
def inr(value):
    """Format a numeric value as Indian Rupees (e.g., ₹1,999.00 or ₹1,999)."""
    if value is None or value == "":
        return "₹0"
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return f"₹{value}"
    if amount == amount.to_integral_value():
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


@register.simple_tag(takes_context=True)
def query_transform(context, **kwargs):
    """Update current GET query parameters cleanly for pagination and filters."""
    query = context["request"].GET.copy()
    for key, val in kwargs.items():
        if val is None or val == "":
            query.pop(key, None)
        else:
            query[key] = str(val)
    encoded = query.urlencode()
    return f"?{encoded}" if encoded else "?"
