from apps.cart.services import get_or_create_cart


def cart_context(request):
    """Expose cart item count to all templates."""
    try:
        cart = get_or_create_cart(request, create=False)
        count = cart.item_count if cart else 0
    except Exception:
        count = 0
    return {"cart_item_count": count}
