"""Forms for the Shivani Arts owner dashboard."""

from django import forms
import re
from apps.core.validators import validate_and_sanitize_image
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
from apps.orders.models import Coupon
from apps.shipping.models import Shipment, ShipmentEvent
from apps.storefront.models import ContentPage, HeroBanner, HomepageSection, InstagramTile

INPUT_CLS = (
    "w-full rounded-md border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900 "
    "focus:border-[#6B1D2F] focus:outline-none focus:ring-1 focus:ring-[#6B1D2F]"
)
CHECK_CLS = "h-4 w-4 rounded border-stone-300 text-[#6B1D2F] focus:ring-[#6B1D2F]"


class StyledModelForm(forms.ModelForm):
    """Applies consistent widget classes to dashboard form fields."""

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

    def clean_image(self):
        image = self.cleaned_data.get("image")
        return validate_and_sanitize_image(image) if image else image

    def clean_mobile_image(self):
        image = self.cleaned_data.get("mobile_image")
        return validate_and_sanitize_image(image) if image else image


class CategoryForm(StyledModelForm):
    class Meta:
        model = Category
        fields = [
            "name",
            "slug",
            "parent",
            "description",
            "gst_rate", "hsn_code",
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

    def clean_gst_rate(self):
        rate = self.cleaned_data["gst_rate"]
        if rate is not None and rate not in [0, 3, 5, 12, 18, 28]:
            raise forms.ValidationError("GST rate must be one of 0, 3, 5, 12, 18, or 28%.")
        return rate

    def clean_hsn_code(self):
        code = self.cleaned_data["hsn_code"]
        if code and not re.fullmatch(r"\d{4,8}", code):
            raise forms.ValidationError("HSN code must contain 4 to 8 digits.")
        return code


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
            "gst_rate", "hsn_code",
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

    def clean_gst_rate(self):
        rate = self.cleaned_data["gst_rate"]
        if rate not in [0, 3, 5, 12, 18, 28]:
            raise forms.ValidationError("GST rate must be one of 0, 3, 5, 12, 18, or 28%.")
        return rate

    def clean_hsn_code(self):
        code = self.cleaned_data["hsn_code"]
        if code and not re.fullmatch(r"\d{4,8}", code):
            raise forms.ValidationError("HSN code must contain 4 to 8 digits.")
        return code


class ProductVariantForm(StyledModelForm):
    option_values_json = forms.CharField(required=False, label="Option values (JSON)", widget=forms.Textarea(attrs={"rows": 3}))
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            import json
            self.fields["option_values_json"].initial = json.dumps(self.instance.option_values, ensure_ascii=False)


class CouponForm(StyledModelForm):
    class Meta:
        model = Coupon
        fields = ["code", "percent", "fixed_amount", "minimum_order", "maximum_discount", "starts_at", "ends_at", "usage_limit", "per_user_limit", "first_order_only", "is_active"]
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}), "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}

    def clean(self):
        data = super().clean()
        if (data.get("percent") is None) == (data.get("fixed_amount") is None):
            raise forms.ValidationError("Set either a percentage or a fixed amount.")
        if data.get("starts_at") and data.get("ends_at") and data["starts_at"] >= data["ends_at"]:
            self.add_error("ends_at", "End time must be after start time.")
        return data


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
            "pinterest_url",
            "seller_state",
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


class InstagramTileForm(StyledModelForm):
    class Meta:
        model = InstagramTile
        fields = ["image", "link", "alt_text", "display_order", "is_active"]

    def clean(self):
        data = super().clean()
        if data.get("is_active") and InstagramTile.objects.filter(is_active=True).exclude(pk=self.instance.pk).count() >= 5:
            raise forms.ValidationError("Only five active Instagram tiles are allowed.")
        return data
