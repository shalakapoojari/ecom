"""Guest and authenticated checkout form."""

from django import forms
from django.core.validators import RegexValidator

INPUT_CLS = (
    "w-full rounded-md border border-stone-300 bg-white px-3.5 py-2.5 text-sm text-stone-900 "
    "focus:border-[#6B1D2F] focus:outline-none focus:ring-1 focus:ring-[#6B1D2F]"
)

INDIAN_STATES = [
    ("Andhra Pradesh", "Andhra Pradesh"), ("Arunachal Pradesh", "Arunachal Pradesh"),
    ("Assam", "Assam"), ("Bihar", "Bihar"), ("Chhattisgarh", "Chhattisgarh"),
    ("Goa", "Goa"), ("Gujarat", "Gujarat"), ("Haryana", "Haryana"),
    ("Himachal Pradesh", "Himachal Pradesh"), ("Jharkhand", "Jharkhand"),
    ("Karnataka", "Karnataka"), ("Kerala", "Kerala"), ("Madhya Pradesh", "Madhya Pradesh"),
    ("Maharashtra", "Maharashtra"), ("Manipur", "Manipur"), ("Meghalaya", "Meghalaya"),
    ("Mizoram", "Mizoram"), ("Nagaland", "Nagaland"), ("Odisha", "Odisha"),
    ("Punjab", "Punjab"), ("Rajasthan", "Rajasthan"), ("Sikkim", "Sikkim"),
    ("Tamil Nadu", "Tamil Nadu"), ("Telangana", "Telangana"), ("Tripura", "Tripura"),
    ("Uttar Pradesh", "Uttar Pradesh"), ("Uttarakhand", "Uttarakhand"),
    ("West Bengal", "West Bengal"), ("Andaman and Nicobar Islands", "Andaman and Nicobar Islands"),
    ("Chandigarh", "Chandigarh"), ("Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli and Daman and Diu"),
    ("Delhi", "Delhi"), ("Jammu and Kashmir", "Jammu and Kashmir"), ("Ladakh", "Ladakh"),
    ("Lakshadweep", "Lakshadweep"), ("Puducherry", "Puducherry"),
]


class CheckoutForm(forms.Form):
    coupon_code = forms.CharField(required=False, max_length=40, label="Coupon code")
    save_address = forms.BooleanField(required=False, label="Save this address")
    accept_terms = forms.BooleanField(label="I agree to the Terms and Privacy Policy")
    customer_name = forms.CharField(
        max_length=150,
        label="Full Name",
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Ananya Sharma"}),
    )
    customer_email = forms.EmailField(
        label="Email Address",
        widget=forms.EmailInput(attrs={"class": INPUT_CLS, "placeholder": "ananya@example.com"}),
    )
    customer_phone = forms.CharField(
        max_length=20,
        label="Phone Number",
        validators=[RegexValidator(r"^(?:\+?91[\s-]?)?[6-9]\d{9}$", "Enter a valid Indian mobile number.")],
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "+91 98765 43210", "autocomplete": "tel"}),
    )
    shipping_address_line_1 = forms.CharField(
        max_length=255,
        label="Address Line 1",
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Flat / House No., Building, Street"}),
    )
    shipping_address_line_2 = forms.CharField(
        max_length=255,
        required=False,
        label="Address Line 2 (Optional)",
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "Landmark, Area"}),
    )
    shipping_city = forms.CharField(
        max_length=100,
        label="City",
        widget=forms.TextInput(attrs={"class": INPUT_CLS}),
    )
    shipping_state = forms.CharField(
        max_length=100,
        label="State",
        widget=forms.Select(attrs={"class": INPUT_CLS}, choices=INDIAN_STATES),
    )
    shipping_postal_code = forms.CharField(
        max_length=6,
        label="PIN Code",
        validators=[RegexValidator(r"^[1-9]\d{5}$", "Enter a valid 6-digit Indian PIN code.")],
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "400001"}),
    )
    shipping_country = forms.CharField(
        max_length=100,
        initial="India",
        widget=forms.TextInput(attrs={"class": INPUT_CLS}),
    )
    customer_notes = forms.CharField(
        required=False,
        label="Order / Gift Notes (Optional)",
        widget=forms.Textarea(attrs={"rows": 2, "class": INPUT_CLS}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields([
            "customer_name", "customer_email", "customer_phone", "shipping_address_line_1",
            "shipping_address_line_2", "shipping_city", "shipping_state", "shipping_postal_code",
            "shipping_country", "customer_notes", "coupon_code", "save_address", "accept_terms",
        ])
