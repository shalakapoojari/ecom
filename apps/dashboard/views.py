"""Owner dashboard views at /dashboard/."""

from decimal import Decimal, InvalidOperation
import csv
import uuid
import json
import logging
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponse
from django.views.decorators.http import require_POST
from apps.catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Category,
    CategoryAttribute,
    Collection,
    Product,
    ProductAttributeValue,
    ProductImage,
    ProductVariant,
)
from apps.catalog.querysets import product_card_queryset
from apps.core.decorators import dashboard_permission_required
from apps.core.models import SiteSettings
from apps.core.validators import validate_and_sanitize_image
from apps.dashboard.forms import (
    AttributeDefinitionForm,
    CategoryForm,
    CouponForm,
    CollectionForm,
    ContentPageForm,
    HeroBannerForm,
    InstagramTileForm,
    HomepageSectionForm,
    ProductForm,
    ProductVariantForm,
    ShipmentEventForm,
    ShipmentForm,
    SiteSettingsForm,
)
from apps.inventory.services import adjust_variant_stock
from apps.notifications.models import NotificationLog
from apps.notifications.services import (
    notify_subscribers_new_product,
    retry_failed_notifications,
    send_abandoned_cart_reminders,
    send_order_notification,
)
from apps.orders.models import Order
from apps.orders.models import Coupon
from apps.orders.services import InvalidOrderTransitionError, cancel_order, transition_order_status
from apps.payments.services import refund_payment
from apps.shipping.models import Shipment
from apps.shipping.services import add_shipment_event, create_or_update_shipment
from apps.storefront.models import ContactInquiry, ContentPage, HeroBanner, HomepageSection, InstagramTile
from apps.storefront.models import SearchQuery

logger = logging.getLogger(__name__)


@dashboard_permission_required("core.access_dashboard")
def overview(request):
    paid_orders = Order.objects.filter(payment_status=Order.PaymentStatus.PAID)
    revenue = paid_orders.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    stats = {
        "total_orders": Order.objects.count(),
        "pending_fulfillment": Order.objects.filter(
            payment_status=Order.PaymentStatus.PAID,
            fulfillment_status__in=[Order.FulfillmentStatus.UNFULFILLED, Order.FulfillmentStatus.PROCESSING],
        ).count(),
        "total_revenue": revenue,
        "active_products": Product.objects.filter(is_archived=False, is_active=True).count(),
        "low_stock_variants": ProductVariant.objects.filter(
            is_archived=False,
            is_active=True,
            stock_quantity__lte=F("low_stock_threshold"),
        ).select_related("product")[:8],
        "recent_orders": Order.objects.prefetch_related("items").order_by("-created_at")[:8],
        "unread_inquiries": ContactInquiry.objects.filter(is_resolved=False).count(),
        "failed_notifications": NotificationLog.objects.filter(status=NotificationLog.Status.FAILED).count(),
    }
    return render(request, "dashboard/overview.html", stats)


# --- Products & Variants ---

@dashboard_permission_required("catalog.view_product")
def product_list(request):
    q = (request.GET.get("q") or "").strip()
    show_archived = request.GET.get("archived") == "1"
    category_id = request.GET.get("category")

    qs = product_card_queryset(Product.objects.all())
    qs = qs.filter(is_archived=show_archived)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(variants__sku__icontains=q)).distinct()
    if category_id:
        qs = qs.filter(category_id=category_id)

    paginator = Paginator(qs.order_by("-created_at"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    categories = Category.objects.order_by("name")
    return render(
        request,
        "dashboard/product_list.html",
        {
            "page_obj": page_obj,
            "categories": categories,
            "q": q,
            "show_archived": show_archived,
            "selected_category": category_id,
        },
    )


@dashboard_permission_required("catalog.add_product")
def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        for idx, file_obj in enumerate(request.FILES.getlist("images")):
            try:
                clean_file = validate_and_sanitize_image(file_obj)
            except Exception as exc:
                messages.error(request, f"Skipped '{file_obj.name}': {exc}")
                continue
            ProductImage.objects.create(
                product=product,
                image=clean_file,
                alt_text=product.name,
                is_primary=(idx == 0),
                display_order=idx,
            )
        messages.success(request, f"Product '{product.name}' created. Now add variants and attributes.")
        return redirect("dashboard:product_edit", pk=product.pk)
    return render(request, "dashboard/product_form.html", {"form": form, "is_create": True})


@dashboard_permission_required("catalog.change_product")
def product_edit(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, instance=product)

    # Dynamic attributes linked to product's category (plus any existing values)
    cat_attrs = list(
        CategoryAttribute.objects.filter(category=product.category)
        .select_related("attribute")
        .prefetch_related("attribute__options")
    )
    existing_values = {
        pav.attribute_id: pav
        for pav in product.attribute_values.select_related("attribute", "selected_option")
    }

    if request.method == "POST" and form.is_valid():
        product = form.save()
        # Save dynamic attributes submitted via attr_<id>
        for cat_attr in cat_attrs:
            attr = cat_attr.attribute
            raw_val = request.POST.get(f"attr_{attr.id}")
            pav, _ = ProductAttributeValue.objects.get_or_create(product=product, attribute=attr)
            if attr.data_type == AttributeDefinition.DataType.SELECT:
                pav.selected_option_id = int(raw_val) if raw_val else None
                pav.value_text = ""
            elif attr.data_type == AttributeDefinition.DataType.NUMBER:
                try:
                    pav.value_number = Decimal(raw_val) if raw_val else None
                except InvalidOperation:
                    pav.value_number = None
            elif attr.data_type == AttributeDefinition.DataType.BOOLEAN:
                pav.value_boolean = raw_val == "true" if raw_val in {"true", "false"} else None
            else:
                pav.value_text = (raw_val or "").strip()
            pav.save()

        messages.success(request, f"Updated '{product.name}'.")
        return redirect("dashboard:product_edit", pk=product.pk)

    variant_form = ProductVariantForm(initial={"price": product.base_price})
    variants = product.variants.order_by("is_archived", "price", "id")
    images = product.images.all()

    attr_rows = []
    for ca in cat_attrs:
        attr_rows.append({"definition": ca.attribute, "required": ca.is_required, "current": existing_values.get(ca.attribute_id)})

    return render(
        request,
        "dashboard/product_form.html",
        {
            "form": form,
            "product": product,
            "is_create": False,
            "variant_form": variant_form,
            "variants": variants,
            "images": images,
            "attr_rows": attr_rows,
        },
    )


@dashboard_permission_required("catalog.change_product")
@require_POST
def product_archive_toggle(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    product.is_archived = not product.is_archived
    if product.is_archived:
        product.is_active = False
    product.save(update_fields=["is_archived", "is_active", "updated_at"])
    state = "archived" if product.is_archived else "restored"
    messages.info(request, f"Product '{product.name}' has been {state}.")
    return redirect("dashboard:product_list")


@dashboard_permission_required("catalog.add_productvariant")
@require_POST
def variant_add(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    form = ProductVariantForm(request.POST)
    if form.is_valid():
        variant = form.save(commit=False)
        variant.product = product
        variant.save()
        messages.success(request, f"Variant '{variant.name}' ({variant.sku}) added.")
    else:
        for err in form.errors.values():
            messages.error(request, err.as_text())
    return redirect("dashboard:product_edit", pk=product.pk)


@dashboard_permission_required("orders.view_coupon")
def coupon_list(request):
    coupons = Coupon.objects.annotate(usage_count=Count("redemptions")).order_by("code")
    return render(request, "dashboard/coupon_list.html", {"coupons": coupons})


@dashboard_permission_required("orders.add_coupon", "orders.change_coupon")
def coupon_edit(request, pk: int | None = None):
    coupon = get_object_or_404(Coupon, pk=pk) if pk else None
    form = CouponForm(request.POST or None, instance=coupon)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Coupon saved.")
        return redirect("dashboard:coupon_list")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Edit Coupon" if coupon else "Create Coupon", "back_url": "dashboard:coupon_list"})


@dashboard_permission_required("orders.change_coupon")
@require_POST
def coupon_deactivate(request, pk: int):
    coupon = get_object_or_404(Coupon, pk=pk)
    coupon.is_active = False
    coupon.save(update_fields=["is_active", "updated_at"])
    messages.success(request, "Coupon deactivated.")
    return redirect("dashboard:coupon_list")


@dashboard_permission_required("catalog.change_productvariant")
@require_POST
def variant_stock_update(request, pk: int):
    variant = get_object_or_404(ProductVariant, pk=pk)
    try:
        new_qty = int(request.POST.get("stock_quantity", 0))
        adjust_variant_stock(variant.pk, new_qty, user=request.user, note="Dashboard stock update")
        messages.success(request, f"Stock for {variant.sku} updated to {new_qty}.")
    except (ValueError, TypeError) as exc:
        messages.error(request, f"Invalid stock value: {exc}")
    return redirect("dashboard:product_edit", pk=variant.product_id)


@dashboard_permission_required("catalog.change_productvariant")
def variant_edit(request, pk: int):
    variant = get_object_or_404(ProductVariant, pk=pk)
    form = ProductVariantForm(request.POST or None, instance=variant)
    if request.method == "POST" and form.is_valid():
        old_price = variant.price
        variant = form.save(commit=False)
        raw_options = request.POST.get("option_values_json", "{}")
        try:
            values = json.loads(raw_options)
            if not isinstance(values, dict) or not all(isinstance(k, str) and isinstance(v, (str, int, float, bool, type(None))) for k, v in values.items()):
                raise ValueError
        except (ValueError, TypeError):
            form.add_error(None, "Option values must be a JSON object with simple values.")
        else:
            variant.option_values = values
            variant.save()
            if old_price != variant.price:
                logger.info("Variant price changed variant_id=%s old=%s new=%s", variant.pk, old_price, variant.price)
            messages.success(request, "Variant updated.")
            return redirect("dashboard:product_edit", pk=variant.product_id)
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Edit Variant", "back_url": "dashboard:product_list"})


@dashboard_permission_required("catalog.change_productvariant")
@require_POST
def variant_archive_toggle(request, pk: int):
    variant = get_object_or_404(ProductVariant, pk=pk)
    variant.is_archived = not variant.is_archived
    if variant.is_archived:
        variant.is_active = False
    variant.save(update_fields=["is_archived", "is_active", "updated_at"])
    messages.info(request, f"Variant {variant.sku} updated.")
    return redirect("dashboard:product_edit", pk=variant.product_id)


@dashboard_permission_required("catalog.change_productimage")
@require_POST
def product_images_upload(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    files = request.FILES.getlist("images")
    has_primary = product.images.filter(is_primary=True).exists()
    uploaded = 0
    for idx, f in enumerate(files):
        try:
            clean_file = validate_and_sanitize_image(f)
        except Exception as exc:
            messages.error(request, f"Skipped '{f.name}': {exc}")
            continue
        ProductImage.objects.create(
            product=product,
            image=clean_file,
            alt_text=product.name,
            is_primary=(not has_primary and uploaded == 0),
            display_order=product.images.count() + uploaded,
        )
        uploaded += 1
    if uploaded:
        messages.success(request, f"Uploaded {uploaded} image(s).")
    return redirect("dashboard:product_edit", pk=product.pk)


@dashboard_permission_required("catalog.change_productimage")
@require_POST
def product_image_set_primary(request, pk: int):
    img = get_object_or_404(ProductImage, pk=pk)
    ProductImage.objects.filter(product=img.product).update(is_primary=False)
    img.is_primary = True
    img.save(update_fields=["is_primary", "updated_at"])
    messages.success(request, "Primary image updated.")
    return redirect("dashboard:product_edit", pk=img.product_id)


@dashboard_permission_required("catalog.delete_productimage")
@require_POST
def product_image_delete(request, pk: int):
    img = get_object_or_404(ProductImage, pk=pk)
    product_id = img.product_id
    img.delete()
    messages.info(request, "Image removed.")
    return redirect("dashboard:product_edit", pk=product_id)


# --- Categories, Collections & Dynamic Attributes ---

@dashboard_permission_required("catalog.view_category")
def category_list(request):
    categories = Category.objects.select_related("parent").annotate(product_count=Count("products")).order_by("display_order", "name")
    return render(request, "dashboard/category_list.html", {"categories": categories})


@dashboard_permission_required("catalog.change_category")
def category_edit(request, pk: int | None = None):
    category = get_object_or_404(Category, pk=pk) if pk else None
    form = CategoryForm(request.POST or None, request.FILES or None, instance=category)
    all_attributes = AttributeDefinition.objects.order_by("name")
    selected_attr_ids = (
        list(category.category_attributes.values_list("attribute_id", flat=True)) if category else []
    )

    if request.method == "POST" and form.is_valid():
        cat = form.save()
        chosen_ids = [int(x) for x in request.POST.getlist("attributes") if x.isdigit()]
        CategoryAttribute.objects.filter(category=cat).exclude(attribute_id__in=chosen_ids).delete()
        for order, attr_id in enumerate(chosen_ids):
            CategoryAttribute.objects.update_or_create(
                category=cat,
                attribute_id=attr_id,
                defaults={"display_order": order},
            )
        messages.success(request, f"Category '{cat.name}' saved.")
        return redirect("dashboard:category_list")

    return render(
        request,
        "dashboard/category_form.html",
        {
            "form": form,
            "category": category,
            "all_attributes": all_attributes,
            "selected_attr_ids": selected_attr_ids,
        },
    )


@dashboard_permission_required("catalog.view_collection")
def collection_list(request):
    collections = Collection.objects.annotate(product_count=Count("products")).order_by("display_order", "name")
    return render(request, "dashboard/collection_list.html", {"collections": collections})


@dashboard_permission_required("catalog.change_collection")
def collection_edit(request, pk: int | None = None):
    collection = get_object_or_404(Collection, pk=pk) if pk else None
    form = CollectionForm(request.POST or None, request.FILES or None, instance=collection)
    if request.method == "POST" and form.is_valid():
        col = form.save()
        messages.success(request, f"Collection '{col.name}' saved.")
        return redirect("dashboard:collection_list")
    return render(request, "dashboard/collection_form.html", {"form": form, "collection": collection})


@dashboard_permission_required("catalog.view_attributedefinition")
def attribute_list(request):
    attributes = AttributeDefinition.objects.prefetch_related("options").order_by("name")
    return render(request, "dashboard/attribute_list.html", {"attributes": attributes})


@dashboard_permission_required("catalog.change_attributedefinition")
def attribute_edit(request, pk: int | None = None):
    attr = get_object_or_404(AttributeDefinition, pk=pk) if pk else None
    form = AttributeDefinitionForm(request.POST or None, instance=attr)
    if request.method == "POST" and form.is_valid():
        attr_obj = form.save()
        if attr_obj.data_type == AttributeDefinition.DataType.SELECT:
            raw_opts = form.cleaned_data.get("options_csv", "")
            values = [v.strip() for v in raw_opts.split(",") if v.strip()]
            attr_obj.options.exclude(value__in=values).delete()
            for idx, val in enumerate(values):
                AttributeOption.objects.update_or_create(
                    attribute=attr_obj,
                    value=val,
                    defaults={"display_order": idx},
                )
        messages.success(request, f"Attribute '{attr_obj.name}' saved.")
        return redirect("dashboard:attribute_list")
    return render(request, "dashboard/attribute_form.html", {"form": form, "attribute": attr})


# --- Orders & Shipping ---

@dashboard_permission_required("orders.view_order")
def order_list(request):
    q = (request.GET.get("q") or "").strip()
    status_filter = request.GET.get("status") or ""
    payment_filter = request.GET.get("payment_status") or ""

    qs = Order.objects.select_related("user").prefetch_related("items", "shipments").order_by("-created_at")
    if q:
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_email__icontains=q)
            | Q(customer_phone__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if payment_filter:
        qs = qs.filter(payment_status=payment_filter)
    start_date, end_date = request.GET.get("from", ""), request.GET.get("to", "")
    if start_date:
        qs = qs.filter(created_at__date__gte=start_date)
    if end_date:
        qs = qs.filter(created_at__date__lte=end_date)
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="paid-orders-gst.csv"'
        writer = csv.writer(response)
        writer.writerow(["Order", "Date", "Customer", "Email", "Subtotal", "Discount", "Shipping", "Total", "HSN", "Taxable", "GST Rate", "CGST", "SGST", "IGST"])
        for order in qs.filter(payment_status=Order.PaymentStatus.PAID).iterator():
            for item in order.items.all():
                writer.writerow([order.order_number, order.created_at.isoformat(), order.customer_name, order.customer_email, order.subtotal, order.discount_amount, order.shipping_cost, order.total_amount, item.hsn_code_snapshot, item.taxable_value, item.gst_rate_snapshot, item.cgst_amount, item.sgst_amount, item.igst_amount])
        return response

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/order_list.html",
        {
            "page_obj": page_obj,
            "q": q,
            "status_filter": status_filter,
            "payment_filter": payment_filter,
            "status_choices": Order.Status.choices,
            "payment_choices": Order.PaymentStatus.choices,
            "start_date": start_date, "end_date": end_date,
        },
    )


@dashboard_permission_required("orders.view_order")
def order_detail(request, order_number: str):
    order = get_object_or_404(
        Order.objects.prefetch_related("items", "payments", "refunds", "events__actor", "shipments__events", "notifications"),
        order_number=order_number,
    )
    shipment_form = ShipmentForm()
    event_form = ShipmentEventForm()
    return render(
        request,
        "dashboard/order_detail.html",
        {
            "order": order,
            "shipment_form": shipment_form,
            "event_form": event_form,
            "refund_request_key": uuid.uuid4().hex,
        },
    )


@dashboard_permission_required("orders.change_order")
@require_POST
def order_transition(request, order_number: str):
    order = get_object_or_404(Order, order_number=order_number)
    action = (request.POST.get("action") or "").strip()
    reason = (request.POST.get("reason") or "").strip()
    try:
        transition_order_status(order, action=action, actor=request.user, reason=reason)
        messages.success(request, f"Order {order.order_number} updated ({action}).")
    except (InvalidOrderTransitionError, ValueError) as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:order_detail", order_number=order.order_number)


@dashboard_permission_required("payments.add_refund")
@require_POST
def order_refund(request, order_number: str):
    order = get_object_or_404(Order, order_number=order_number)
    raw_amount = (request.POST.get("amount") or "").strip()
    reason = (request.POST.get("reason") or "Refunded by owner").strip()
    restock = request.POST.get("restock") == "1"
    restock_items = {
        key.removeprefix("restock_qty_"): value
        for key, value in request.POST.items()
        if key.startswith("restock_qty_") and value.strip()
    }
    try:
        amount = Decimal(raw_amount) if raw_amount else None
        refund_obj = refund_payment(
            order,
            amount=amount,
            reason=reason,
            user=request.user,
            restock=restock,
            restock_items=restock_items,
            idempotency_key=request.POST.get("idempotency_key") or None,
        )
        if refund_obj.status == refund_obj.Status.PROCESSED:
            messages.success(request, f"Refund of ₹{refund_obj.amount} processed.")
        elif refund_obj.status == refund_obj.Status.PENDING:
            messages.info(request, f"Refund of ₹{refund_obj.amount} submitted and is awaiting Razorpay processing.")
        else:
            messages.error(request, "Refund failed via Razorpay. Check logs and alerts.")
    except (InvalidOperation, ValueError) as exc:
        messages.error(request, f"Refund error: {exc}")
    return redirect("dashboard:order_detail", order_number=order.order_number)


@dashboard_permission_required("orders.change_order")
@require_POST
def order_cancel(request, order_number: str):
    order = get_object_or_404(Order, order_number=order_number)
    try:
        cancel_order(order, user=request.user, reason="Cancelled via owner dashboard")
        transaction.on_commit(
            lambda: send_order_notification(
                order,
                NotificationLog.EventType.ORDER_CANCELLED,
                idempotency_key=f"ORDER_CANCELLED:{order.id}",
            )
        )
        messages.info(request, f"Order {order.order_number} cancelled and stock restored (if deducted).")
    except InvalidOrderTransitionError as exc:
        messages.error(request, str(exc))
    return redirect("dashboard:order_detail", order_number=order.order_number)


@dashboard_permission_required("shipping.add_shipment")
@require_POST
def shipment_create(request, order_number: str):
    order = get_object_or_404(Order, order_number=order_number)
    form = ShipmentForm(request.POST)
    if form.is_valid():
        create_or_update_shipment(
            order=order,
            courier_name=form.cleaned_data["courier_name"],
            tracking_number=form.cleaned_data["tracking_number"],
            tracking_url=form.cleaned_data.get("tracking_url", ""),
            status=form.cleaned_data["status"],
            location=form.cleaned_data.get("location", ""),
            description=form.cleaned_data.get("description", ""),
            user=request.user,
        )
        messages.success(request, f"Shipment recorded for {order.order_number} and customer notified.")
    else:
        messages.error(request, "Please check shipment details.")
    return redirect("dashboard:order_detail", order_number=order.order_number)


@dashboard_permission_required("shipping.change_shipment")
@require_POST
def shipment_event_add(request, pk: int):
    shipment = get_object_or_404(Shipment, pk=pk)
    form = ShipmentEventForm(request.POST)
    if form.is_valid():
        add_shipment_event(
            shipment=shipment,
            status=form.cleaned_data["status"],
            location=form.cleaned_data.get("location", ""),
            description=form.cleaned_data["description"],
            user=request.user,
        )
        messages.success(request, "Tracking event added.")
    return redirect("dashboard:order_detail", order_number=shipment.order.order_number)


# --- Homepage Builder, Settings, Pages & Notifications ---

@dashboard_permission_required("storefront.view_herobanner")
def homepage_builder(request):
    banners = HeroBanner.objects.order_by("display_order", "-created_at")
    sections = HomepageSection.objects.select_related("category", "collection").order_by("display_order", "id")
    instagram_tiles = InstagramTile.objects.order_by("display_order", "id")
    return render(request, "dashboard/homepage_builder.html", {"banners": banners, "sections": sections, "instagram_tiles": instagram_tiles})


@dashboard_permission_required("storefront.change_herobanner")
def instagram_tile_edit(request, pk: int | None = None):
    tile = get_object_or_404(InstagramTile, pk=pk) if pk else None
    form = InstagramTileForm(request.POST or None, request.FILES or None, instance=tile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Instagram tile saved.")
        return redirect("dashboard:homepage_builder")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Instagram Tile", "back_url": "dashboard:homepage_builder"})


@dashboard_permission_required("storefront.change_herobanner")
def banner_edit(request, pk: int | None = None):
    banner = get_object_or_404(HeroBanner, pk=pk) if pk else None
    form = HeroBannerForm(request.POST or None, request.FILES or None, instance=banner)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Hero banner saved.")
        return redirect("dashboard:homepage_builder")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Hero Banner", "back_url": "dashboard:homepage_builder"})


@dashboard_permission_required("storefront.change_homepagesection")
def section_edit(request, pk: int | None = None):
    section = get_object_or_404(HomepageSection, pk=pk) if pk else None
    form = HomepageSectionForm(request.POST or None, request.FILES or None, instance=section)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Homepage section saved.")
        return redirect("dashboard:homepage_builder")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Homepage Section", "back_url": "dashboard:homepage_builder"})


@dashboard_permission_required("core.change_sitesettings")
def site_settings_edit(request):
    settings_obj = SiteSettings.get_solo()
    form = SiteSettingsForm(request.POST or None, instance=settings_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Site settings updated.")
        return redirect("dashboard:site_settings")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Store Settings", "back_url": "dashboard:overview"})


@dashboard_permission_required("storefront.view_contentpage")
def page_list(request):
    pages = ContentPage.objects.order_by("title")
    inquiries = Paginator(ContactInquiry.objects.order_by("-created_at"), 25).get_page(request.GET.get("inquiry_page"))
    return render(request, "dashboard/page_list.html", {"pages": pages, "inquiries": inquiries})


@dashboard_permission_required("storefront.change_contactinquiry")
@require_POST
def inquiry_resolve(request, pk: int):
    inquiry = get_object_or_404(ContactInquiry, pk=pk)
    inquiry.is_resolved = True
    inquiry.save(update_fields=["is_resolved", "updated_at"])
    messages.success(request, "Inquiry marked resolved.")
    return redirect("dashboard:page_list")


@dashboard_permission_required("storefront.change_contentpage")
def page_edit(request, pk: int | None = None):
    page = get_object_or_404(ContentPage, pk=pk) if pk else None
    form = ContentPageForm(request.POST or None, instance=page)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Content page saved.")
        return redirect("dashboard:page_list")
    return render(request, "dashboard/generic_form.html", {"form": form, "title": "Content Page", "back_url": "dashboard:page_list"})


@dashboard_permission_required("notifications.view_notificationlog")
def notification_list(request):
    logs = NotificationLog.objects.select_related("order").order_by("-created_at")[:100]
    return render(request, "dashboard/notification_list.html", {"logs": logs})


@dashboard_permission_required("storefront.view_searchquery")
def search_insights(request):
    zero_result_searches = SearchQuery.objects.filter(result_count=0)[:100]
    popular_searches = (
        SearchQuery.objects.values("query")
        .annotate(search_count=Count("id"))
        .order_by("-search_count", "query")[:50]
    )
    return render(
        request,
        "dashboard/search_insights.html",
        {"zero_result_searches": zero_result_searches, "popular_searches": popular_searches},
    )


@dashboard_permission_required("notifications.change_notificationlog")
@require_POST
def notification_retry_all(request):
    sent, failed = retry_failed_notifications()
    messages.info(request, f"Notification retry complete: {sent} sent, {failed} failed.")
    return redirect("dashboard:notification_list")


@dashboard_permission_required("catalog.change_product")
@require_POST
def product_notify_subscribers(request, pk: int):
    product = get_object_or_404(Product, pk=pk)
    sent_count = notify_subscribers_new_product(product)
    messages.success(request, f"Sent new arrival email for '{product.name}' to {sent_count} customer(s).")
    return redirect("dashboard:product_edit", pk=product.pk)


@dashboard_permission_required("notifications.change_notificationlog")
@require_POST
def notification_send_abandoned_carts(request):
    sent_count = send_abandoned_cart_reminders(hours_threshold=2)
    messages.info(request, f"Sent {sent_count} abandoned cart reminder email(s).")
    return redirect("dashboard:notification_list")
