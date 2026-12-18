"""Cart resolution and mutation services."""

from django.db import transaction
from apps.cart.models import Cart, CartItem
from apps.catalog.models import ProductVariant


def get_or_create_cart(request, create: bool = True) -> Cart | None:
    """Resolve active cart for authenticated user or session."""
    if request.user.is_authenticated:
        cart = Cart.objects.filter(user=request.user, is_active=True).first()
        if cart:
            return cart
        if request.session.session_key:
            guest_cart = Cart.objects.filter(
                session_key=request.session.session_key,
                user__isnull=True,
                is_active=True,
            ).first()
            if guest_cart:
                guest_cart.user = request.user
                guest_cart.save(update_fields=["user", "updated_at"])
                return guest_cart
        if create:
            return Cart.objects.create(user=request.user, is_active=True)
        return None

    if not request.session.session_key:
        if not create:
            return None
        request.session.create()

    session_key = request.session.session_key
    cart = Cart.objects.filter(session_key=session_key, user__isnull=True, is_active=True).first()
    if cart or not create:
        return cart
    return Cart.objects.create(session_key=session_key, is_active=True)


@transaction.atomic
def add_to_cart(cart: Cart, variant_id: int, quantity: int = 1) -> tuple[bool, str]:
    """Add or increment a variant in the cart while enforcing stock limits."""
    if quantity <= 0:
        return False, "Quantity must be at least 1."

    variant = ProductVariant.objects.select_related("product").filter(
        pk=variant_id,
        is_active=True,
        is_archived=False,
        product__is_active=True,
        product__is_archived=False,
    ).first()
    if not variant:
        return False, "This product variant is unavailable."

    item, created = CartItem.objects.get_or_create(
        cart=cart,
        variant=variant,
        defaults={"quantity": 0},
    )
    desired_qty = item.quantity + quantity
    if desired_qty > variant.stock_quantity:
        if created:
            item.delete()
        return False, f"Only {variant.stock_quantity} unit(s) available for {variant.product.name} ({variant.name})."

    item.quantity = desired_qty
    item.save(update_fields=["quantity", "updated_at"])
    return True, f"Added {variant.product.name} ({variant.name}) to your bag."


@transaction.atomic
def update_cart_item(cart: Cart, item_id: int, quantity: int) -> tuple[bool, str]:
    """Update cart item quantity or remove if quantity <= 0."""
    item = CartItem.objects.select_related("variant__product").filter(pk=item_id, cart=cart).first()
    if not item:
        return False, "Item not found in cart."
    if quantity <= 0:
        item.delete()
        return True, "Item removed from your bag."
    if quantity > item.variant.stock_quantity:
        return False, f"Only {item.variant.stock_quantity} unit(s) available."
    item.quantity = quantity
    item.save(update_fields=["quantity", "updated_at"])
    return True, "Bag updated."
