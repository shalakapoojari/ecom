"""Forms for the Shivani Arts owner dashboard."""

from django import forms
from apps.catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Category,
    CategoryAttribute,
    Collection,
    Product,
    ProductVariant,
)
from apps.core.models import SiteSettings
from apps.orders.models import Order
from apps.shipping.models import Shipment, ShipmentEvent
from apps.storefront.models import ContentPage, HeroBanner, HomepageSection

INPUT_CLS = (
    "w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900 "
    "focus:border-[#6B1D2F] focus:outline-none focus:ring-1 focus:ring-[#6B1D2F]"
)
CHECK_CLS = "h-4 w-4 rounded border-stone-300 text-[#6B1D2F] focus:ring-[#6B1D2F]"


class StyledModelForm(forms.ModelForm):
    """Automatically applies consistent Tailwind styling to form widgets."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", CHECK_CLS)
            elif isinstance(widget, forms.CheckboxSelectMultiple):
                pass
            else:
                widget.attrs.setdefault("class", INPUT_CLS)


class CategoryForm(StyledModelForm):
    class Meta:
        model = Category
        fields = [
            "name",
            "slug",
            "parent",
            "description",
            "image",
            "display_order",
            "is_active",
            "meta_title",
            "meta_description",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 3}), "meta_description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False
        if self.instance and self.instance.pk:
            self.fields["parent"].queryset = Category.objects.exclude(pk=self.instance.pk)


class CollectionForm(StyledModelForm):
    class Meta:
        model = Collection
        fields = ["name", "slug", "description", "image", "display_order", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False


class AttributeDefinitionForm(StyledModelForm):
    options_csv = forms.CharField(
        required=False,
        label="Select Options (comma-separated)",
        help_text="Used when Data Type is Single Select (e.g., Brass, Silver, Cotton, Silk).",
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Cotton, Silk, Velvet"}),
    )

    class Meta:
        model = AttributeDefinition
        fields = ["name", "code", "data_type", "unit", "is_filterable", "is_variant_axis"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].required = False
        if self.instance and self.instance.pk:
            self.fields["options_csv"].initial = ", ".join(
                self.instance.options.values_list("value", flat=True)
            )


class ProductForm(StyledModelForm):
    class Meta:
        model = Product
        fields = [
            "name",
            "slug",
            "category",
            "collections",
            "short_description",
            "description",
            "base_price",
            "is_featured",
            "is_new_arrival",
            "is_best_seller",
            "is_active",
            "meta_title",
            "meta_description",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "meta_description": forms.Textarea(attrs={"rows": 2}),
            "collections": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False


class ProductVariantForm(StyledModelForm):
    class Meta:
        model = ProductVariant
        fields = [
            "sku",
            "name",
            "color_name",
            "color_hex",
            "price",
            "compare_at_price",
            "stock_quantity",
            "low_stock_threshold",
            "is_active",
        ]


class HeroBannerForm(StyledModelForm):
    class Meta:
        model = HeroBanner
        fields = ["title", "subtitle", "cta_text", "cta_url", "image", "mobile_image", "display_order", "is_active"]


class HomepageSectionForm(StyledModelForm):
    class Meta:
        model = HomepageSection
        fields = [
            "title",
            "subtitle",
            "section_type",
            "category",
            "collection",
            "promo_image",
            "cta_text",
            "cta_url",
            "content",
            "max_items",
            "display_order",
            "is_active",
        ]
        widgets = {"content": forms.Textarea(attrs={"rows": 3})}


class ShipmentForm(StyledModelForm):
    location = forms.CharField(required=False, max_length=150, widget=forms.TextInput(attrs={"class": INPUT_CLS}))
    description = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Dispatched from Mumbai studio"}),
    )

    class Meta:
        model = Shipment
        fields = ["courier_name", "tracking_number", "tracking_url", "status"]


class ShipmentEventForm(StyledModelForm):
    class Meta:
        model = ShipmentEvent
        fields = ["status", "location", "description"]


class OrderStatusForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ["status", "fulfillment_status", "payment_status"]
        widgets = {
            "status": forms.Select(attrs={"class": INPUT_CLS}),
            "fulfillment_status": forms.Select(attrs={"class": INPUT_CLS}),
            "payment_status": forms.Select(attrs={"class": INPUT_CLS}),
        }


class SiteSettingsForm(StyledModelForm):
    class Meta:
        model = SiteSettings
        fields = [
            "brand_name",
            "tagline",
            "support_email",
            "support_phone",
            "whatsapp_number",
            "whatsapp_default_message",
            "instagram_url",
            "facebook_url",
            "address",
            "gst_number",
            "free_shipping_threshold",
            "flat_shipping_fee",
            "meta_title",
            "meta_description",
        ]
        widgets = {"address": forms.Textarea(attrs={"rows": 2}), "meta_description": forms.Textarea(attrs={"rows": 2})}


class ContentPageForm(StyledModelForm):
    class Meta:
        model = ContentPage
        fields = ["slug", "title", "body", "meta_title", "meta_description", "is_published"]
        widgets = {"body": forms.Textarea(attrs={"rows": 8}), "meta_description": forms.Textarea(attrs={"rows": 2})}
