"""Customer-facing storefront views."""

from django import forms
from django.core.cache import cache
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from apps.catalog.models import (
    AttributeDefinition,
    Category,
    Collection,
    Product,
    ProductAttributeValue,
)
from apps.catalog.querysets import product_card_queryset
from apps.core.cache_keys import HOMEPAGE_DATA_KEY
from apps.storefront.search import search_products
from apps.storefront.models import ContactInquiry, ContentPage, HeroBanner, HomepageSection, InstagramTile
from apps.core.ratelimit import rate_limit
from apps.notifications.services import send_owner_alert


class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactInquiry
        fields = ["name", "email", "phone", "subject", "message"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "w-full rounded-md border border-stone-300 px-3.5 py-2.5 text-sm focus:border-[#6B1D2F] focus:outline-none"}),
            "email": forms.EmailInput(attrs={"class": "w-full rounded-md border border-stone-300 px-3.5 py-2.5 text-sm focus:border-[#6B1D2F] focus:outline-none"}),
            "phone": forms.TextInput(attrs={"class": "w-full rounded-md border border-stone-300 px-3.5 py-2.5 text-sm focus:border-[#6B1D2F] focus:outline-none"}),
            "subject": forms.TextInput(attrs={"class": "w-full rounded-md border border-stone-300 px-3.5 py-2.5 text-sm focus:border-[#6B1D2F] focus:outline-none"}),
            "message": forms.Textarea(attrs={"rows": 4, "class": "w-full rounded-md border border-stone-300 px-3.5 py-2.5 text-sm focus:border-[#6B1D2F] focus:outline-none"}),
        }


def _active_products_qs():
    return product_card_queryset(Product.objects.filter(is_active=True, is_archived=False))


def home(request):
    context = cache.get(HOMEPAGE_DATA_KEY)
    if context is None:
        context = _build_home_context()
        cache.set(HOMEPAGE_DATA_KEY, context, timeout=300)
    return render(request, "storefront/home.html", context)


def _build_home_context():
    hero_banner = HeroBanner.objects.filter(is_active=True).order_by("display_order", "-created_at").first()
    sections = HomepageSection.objects.filter(is_active=True).select_related("category", "collection").order_by("display_order", "id")

    resolved_sections = []
    for sec in sections:
        data = {"section": sec, "products": [], "categories": []}
        limit = sec.max_items or 8
        if sec.section_type == HomepageSection.SectionType.FEATURED_CATEGORIES:
            data["categories"] = list(
                Category.objects.filter(is_active=True, parent__isnull=True).order_by("display_order", "name")[:limit]
            )
        elif sec.section_type == HomepageSection.SectionType.NEW_ARRIVALS:
            data["products"] = list(_active_products_qs().filter(is_new_arrival=True).order_by("-created_at")[:limit])
        elif sec.section_type == HomepageSection.SectionType.BEST_SELLERS:
            data["products"] = list(_active_products_qs().filter(is_best_seller=True).order_by("-created_at")[:limit])
        elif sec.section_type == HomepageSection.SectionType.COLLECTION_SPOTLIGHT and sec.collection:
            data["products"] = list(
                _active_products_qs().filter(collections=sec.collection).order_by("-created_at")[:limit]
            )
        resolved_sections.append(data)

    showcase_products = list(_active_products_qs().filter(is_featured=True).order_by("-created_at")[:4])
    if len(showcase_products) < 4:
        existing_ids = [p.id for p in showcase_products]
        extra = list(_active_products_qs().exclude(id__in=existing_ids).order_by("-created_at")[: 4 - len(showcase_products)])
        showcase_products.extend(extra)

    return {
        "hero_banner": hero_banner,
        "resolved_sections": resolved_sections,
        "showcase_products": showcase_products,
        "instagram_tiles": list(InstagramTile.objects.filter(is_active=True).order_by("display_order", "id")[:5]),
    }


def _filtered_shop_context(request, category: Category | None = None, collection: Collection | None = None):
    qs = Product.objects.filter(is_active=True, is_archived=False)
    q = (request.GET.get("q") or "").strip()
    sort = request.GET.get("sort") or "newest"
    cat_slug = request.GET.get("category") or ""
    col_slug = request.GET.get("collection") or ""

    if category:
        qs = qs.filter(category_id__in=category.get_descendant_ids())
    elif cat_slug:
        selected_cat = Category.objects.filter(slug=cat_slug, is_active=True).first()
        if selected_cat:
            qs = qs.filter(category_id__in=selected_cat.get_descendant_ids())

    if collection:
        qs = qs.filter(collections=collection)
    elif col_slug:
        qs = qs.filter(collections__slug=col_slug, collections__is_active=True)

    # Dynamic filterable attributes (attr_<code)
    filter_attrs = list(
        AttributeDefinition.objects.filter(is_filterable=True, data_type=AttributeDefinition.DataType.SELECT)
        .prefetch_related("options")
        .order_by("name")
    )
    active_attr_filters = {}
    for attr in filter_attrs:
        opt_id = request.GET.get(f"attr_{attr.code}")
        if opt_id and opt_id.isdigit():
            active_attr_filters[attr.code] = int(opt_id)
            qs = qs.filter(attribute_values__attribute=attr, attribute_values__selected_option_id=int(opt_id))

    qs = qs.distinct()
    if q:
        qs = search_products(q, queryset=qs, request=request)
    else:
        qs = product_card_queryset(qs)
    if sort == "price_asc":
        qs = qs.order_by("min_price", "base_price")
    elif sort == "price_desc":
        qs = qs.order_by("-min_price", "-base_price")
    elif not q:
        qs = qs.order_by("-created_at")

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return {
        "page_obj": page_obj,
        "categories": Category.objects.filter(is_active=True).order_by("display_order", "name"),
        "collections": Collection.objects.filter(is_active=True).order_by("display_order", "name"),
        "filter_attrs": filter_attrs,
        "active_attr_filters": active_attr_filters,
        "active_attr_option_ids": set(active_attr_filters.values()),
        "q": q,
        "sort": sort,
        "current_category": category,
        "current_collection": collection,
    }


def shop(request):
    return render(request, "storefront/shop.html", _filtered_shop_context(request))


def category_detail(request, slug: str):
    category = get_object_or_404(
        Category.objects.select_related("parent", "parent__parent", "parent__parent__parent", "parent__parent__parent__parent"),
        slug=slug,
        is_active=True,
    )
    return render(request, "storefront/shop.html", _filtered_shop_context(request, category=category))


def collection_detail(request, slug: str):
    collection = get_object_or_404(Collection, slug=slug, is_active=True)
    return render(request, "storefront/shop.html", _filtered_shop_context(request, collection=collection))


def product_detail(request, slug: str):
    product = get_object_or_404(
        product_card_queryset(Product.objects.filter(is_active=True, is_archived=False)).prefetch_related(
            "collections", "attribute_values__attribute", "attribute_values__selected_option"
        ),
        slug=slug,
        is_active=True,
        is_archived=False,
    )
    variants = list(product.active_variants)
    variant_payload = [
        {
            "id": v.id,
            "name": v.name,
            "sku": v.sku,
            "color_name": v.color_name,
            "color_hex": v.color_hex,
            "price": str(v.price),
            "compare_at_price": str(v.compare_at_price) if v.compare_at_price else None,
            "stock": v.stock_quantity,
            "in_stock": v.is_in_stock,
            "option_values": v.option_values,
        }
        for v in variants
    ]
    attributes = [
        {"name": pav.attribute.name, "value": pav.display_value}
        for pav in product.attribute_values.all()
        if pav.display_value
    ]
    related_products = list(
        _active_products_qs()
        .filter(category=product.category)
        .exclude(pk=product.pk)
        .order_by("-created_at")[:4]
    )

    return render(
        request,
        "storefront/product_detail.html",
        {
            "product": product,
            "variants": variants,
            "variants_json": variant_payload,
            "variant_axes": [
                {"code": link.attribute.code, "name": link.attribute.name}
                for link in product.category.category_attributes.all()
                if link.attribute.is_variant_axis
            ],
            "attributes": attributes,
            "related_products": related_products,
        },
    )


def about_us(request):
    page = ContentPage.objects.filter(slug="about-us", is_published=True).first()
    return render(request, "storefront/about.html", {"page": page})


@rate_limit("contact", 5, 3600)
def contact_us(request):
    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        inquiry = form.save()
        transaction.on_commit(
            lambda: send_owner_alert(
                f"New contact inquiry: {inquiry.subject}",
                f"{inquiry.name} ({inquiry.email}) submitted a contact inquiry: {inquiry.message[:1000]}",
                idempotency_key=f"CONTACT_INQUIRY:{inquiry.pk}",
            )
        )
        messages.success(request, "Thank you for reaching out. Our team will respond shortly.")
        return redirect("storefront:contact")
    return render(request, "storefront/contact.html", {"form": form})


def content_page(request, slug: str):
    page = get_object_or_404(ContentPage, slug=slug, is_published=True)
    return render(request, "storefront/content_page.html", {"page": page})
