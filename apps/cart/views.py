"""Shopping cart and guest/authenticated checkout views."""

from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from apps.cart.forms import CheckoutForm
from apps.cart.services import add_to_cart, get_or_create_cart, update_cart_item
from apps.inventory.services import InsufficientStockError
from apps.orders.services import create_order_from_cart, preview_coupon
from apps.core.ratelimit import rate_limit
from apps.catalog.models import ProductImage
from apps.accounts.models import Address


def cart_detail(request):
    cart = get_or_create_cart(request, create=False)
    items = (
        cart.items.select_related("variant__product").prefetch_related(
            Prefetch(
                "variant__product__images",
                queryset=ProductImage.objects.order_by("-is_primary", "display_order", "id"),
                to_attr="prefetched_images",
            )
        )
        if cart
        else []
    )
    return render(request, "cart/cart_detail.html", {"cart": cart, "items": items})


@require_POST
@rate_limit("cart-add", 30, 60)
def cart_add(request):
    cart = get_or_create_cart(request, create=True)
    try:
        variant_id = int(request.POST.get("variant_id", 0))
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        messages.error(request, "Invalid product selection.")
        return redirect(request.META.get("HTTP_REFERER") or "storefront:shop")

    ok, msg = add_to_cart(cart, variant_id, quantity)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)

    candidate = request.POST.get("next") or request.META.get("HTTP_REFERER") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate, {request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(candidate)
    return redirect("cart:detail")


@require_POST
def cart_update(request, item_id: int):
    cart = get_or_create_cart(request, create=False)
    if not cart:
        return redirect("cart:detail")
    try:
        quantity = int(request.POST.get("quantity", 1))
    except (TypeError, ValueError):
        quantity = 1
    ok, msg = update_cart_item(cart, item_id, quantity)
    (messages.success if ok else messages.error)(request, msg)
    return redirect("cart:detail")


@require_POST
def cart_remove(request, item_id: int):
    cart = get_or_create_cart(request, create=False)
    if cart:
        update_cart_item(cart, item_id, 0)
        messages.info(request, "Item removed from your bag.")
    return redirect("cart:detail")


def checkout(request):
    if request.user.is_authenticated and not request.user.email_verified:
        messages.info(request, "Verify your email address before checking out from your account.")
        return redirect("accounts:profile")
    cart = get_or_create_cart(request, create=False)
    if not cart or not cart.items.exists():
        messages.info(request, "Your shopping bag is empty.")
        return redirect("storefront:shop")

    coupon_preview_discount = None

    initial = {}
    if request.user.is_authenticated:
        initial = {
            "customer_name": request.user.get_full_name() or request.user.username,
            "customer_email": request.user.email,
            "customer_phone": request.user.phone,
        }
        default_addr = request.user.addresses.filter(is_default=True).first() or request.user.addresses.first()
        if default_addr:
            initial.update(
                {
                    "customer_name": default_addr.full_name,
                    "customer_phone": default_addr.phone,
                    "shipping_address_line_1": default_addr.address_line_1,
                    "shipping_address_line_2": default_addr.address_line_2,
                    "shipping_city": default_addr.city,
                    "shipping_state": default_addr.state,
                    "shipping_postal_code": default_addr.postal_code,
                    "shipping_country": default_addr.country,
                }
            )

    if request.method == "POST" and "apply_coupon" in request.POST:
        code = (request.POST.get("coupon_code") or "").strip()
        try:
            subtotal = sum((item.variant.price * item.quantity for item in cart.items.select_related("variant")), start=0)
            discount = preview_coupon(code, subtotal, request.POST.get("customer_email", ""), request.user)
            coupon_preview_discount = discount
            request.session["checkout_coupon"] = code
            request.session["checkout_coupon_email"] = request.POST.get("customer_email", "").strip()
            messages.success(request, f"Coupon applied. You save ₹{discount}.")
        except ValueError as exc:
            request.session.pop("checkout_coupon", None)
            request.session.pop("checkout_coupon_email", None)
            messages.error(request, str(exc))
        initial["coupon_code"] = code
    else:
        initial["coupon_code"] = request.session.get("checkout_coupon", "")
        if initial["coupon_code"]:
            try:
                subtotal = sum((item.variant.price * item.quantity for item in cart.items.select_related("variant")), start=0)
                coupon_preview_discount = preview_coupon(initial["coupon_code"], subtotal, request.session.get("checkout_coupon_email", initial.get("customer_email", request.user.email if request.user.is_authenticated else "")), request.user)
            except ValueError:
                request.session.pop("checkout_coupon", None)
                request.session.pop("checkout_coupon_email", None)
                initial["coupon_code"] = ""
    form = CheckoutForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            checkout_data = dict(form.cleaned_data)
            checkout_data["coupon_code"] = request.session.get("checkout_coupon", "") or checkout_data.get("coupon_code", "")
            order = create_order_from_cart(cart, checkout_data, user=request.user)
            request.session.pop("checkout_coupon", None)
            request.session.pop("checkout_coupon_email", None)
            if request.user.is_authenticated and form.cleaned_data.get("save_address"):
                Address.objects.create(
                    user=request.user,
                    full_name=form.cleaned_data["customer_name"],
                    phone=form.cleaned_data["customer_phone"],
                    address_line_1=form.cleaned_data["shipping_address_line_1"],
                    address_line_2=form.cleaned_data.get("shipping_address_line_2", ""),
                    city=form.cleaned_data["shipping_city"], state=form.cleaned_data["shipping_state"],
                    postal_code=form.cleaned_data["shipping_postal_code"],
                    country=form.cleaned_data.get("shipping_country", "India"),
                )
            # Clear guest session cart once order is created; user cart cleared on payment capture
            if not request.user.is_authenticated:
                cart.is_active = False
                cart.save(update_fields=["is_active", "updated_at"])
            # Store access token in session for seamless confirmation/retry
            allowed = set(request.session.get("order_tokens", []))
            allowed.add(str(order.access_token))
            request.session["order_tokens"] = list(allowed)
            return redirect("orders:pay", order_number=order.order_number)
        except InsufficientStockError as exc:
            messages.error(request, str(exc))
        except ValueError as exc:
            messages.error(request, str(exc))

    items = cart.items.select_related("variant__product")
    checkout_total = cart.total - (coupon_preview_discount or 0)
    return render(request, "cart/checkout.html", {"form": form, "cart": cart, "items": items, "coupon_preview_discount": coupon_preview_discount, "checkout_total": checkout_total})
