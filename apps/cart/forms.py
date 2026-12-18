"""Guest and authenticated checkout form."""

from django import forms

INPUT_CLS = (
    "w-full rounded-md border border-stone-300 bg-white px-3.5 py-2.5 text-sm text-stone-900 "
    "focus:border-[#6B1D2F] focus:outline-none focus:ring-1 focus:ring-[#6B1D2F]"
)


class CheckoutForm(forms.Form):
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
        widget=forms.TextInput(attrs={"class": INPUT_CLS, "placeholder": "+91 98765 43210"}),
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
        widget=forms.TextInput(attrs={"class": INPUT_CLS}),
    )
    shipping_postal_code = forms.CharField(
        max_length=20,
        label="PIN Code",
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
