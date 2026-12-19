"""Cart resolution, guest-cart merging, and mutation services."""

from django.db import transaction
from apps.cart.models import Cart, CartItem
from apps.catalog.models import ProductVariant
from apps.inventory.services import get_available_stock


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
def merge_guest_cart_into_user(user, pre_login_session_key: str | None) -> None:
    """Merge any active guest cart from pre-login session into user's active cart."""
    if not user or not user.is_authenticated or not pre_login_session_key:
        return

    guest_cart = (
        Cart.objects.filter(session_key=pre_login_session_key, user__isnull=True, is_active=True)
        .prefetch_related("items__variant")
        .first()
    )
    if not guest_cart:
        return

    user_cart = Cart.objects.filter(user=user, is_active=True).first()
    if not user_cart:
        guest_cart.user = user
        guest_cart.save(update_fields=["user", "updated_at"])
        return

    for g_item in guest_cart.items.select_related("variant").all():
        available = get_available_stock(g_item.variant)
        if available <= 0:
            continue
        u_item, created = CartItem.objects.get_or_create(
            cart=user_cart,
            variant=g_item.variant,
            defaults={"quantity": 0},
        )
        u_item.quantity = min(available, u_item.quantity + g_item.quantity)
        u_item.save(update_fields=["quantity", "updated_at"])

    guest_cart.delete()


@transaction.atomic
def add_to_cart(cart: Cart, variant_id: int, quantity: int = 1) -> tuple[bool, str]:
    """Add or increment a variant in the cart while enforcing available stock limits."""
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

    available = get_available_stock(variant)
    item, created = CartItem.objects.get_or_create(
        cart=cart,
        variant=variant,
        defaults={"quantity": 0},
    )
    desired_qty = item.quantity + quantity
    if desired_qty > available:
        if created:
            item.delete()
        return False, f"Only {available} unit(s) available for {variant.product.name} ({variant.name})."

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
    available = get_available_stock(item.variant)
    if quantity > available:
        return False, f"Only {available} unit(s) available."
    item.quantity = quantity
    item.save(update_fields=["quantity", "updated_at"])
    return True, "Bag updated."
