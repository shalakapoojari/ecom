"""Authentication and profile forms."""

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm
from apps.accounts.models import User


INPUT_CLASS = (
    "w-full rounded-md border border-stone-300 bg-white px-3.5 py-2.5 text-sm "
    "text-stone-900 focus:border-[#6B1D2F] focus:outline-none focus:ring-1 focus:ring-[#6B1D2F]"
)


class LoginForm(forms.Form):
    username_or_email = forms.CharField(
        label="Email or Username",
        widget=forms.TextInput(attrs={"class": INPUT_CLASS, "placeholder": "you@example.com"}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": INPUT_CLASS, "placeholder": "••••••••"}),
    )

    def clean(self):
        cleaned = super().clean()
        identifier = (cleaned.get("username_or_email") or "").strip()
        password = cleaned.get("password")
        if identifier and password:
            user = authenticate(username=identifier, password=password)
            if user is None and "@" in identifier:
                matched = User.objects.filter(email__iexact=identifier).first()
                if matched:
                    user = authenticate(username=matched.username, password=password)
            if user is None:
                raise forms.ValidationError("Invalid email/username or password.")
            if not user.is_active:
                raise forms.ValidationError("This account is inactive.")
            cleaned["user"] = user
        return cleaned


class RegisterForm(UserCreationForm):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": INPUT_CLASS}))
    first_name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    last_name = forms.CharField(max_length=100, required=False, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    phone = forms.CharField(max_length=20, required=False, widget=forms.TextInput(attrs={"class": INPUT_CLASS}))
    email_opt_in = forms.BooleanField(
        required=False,
        label="Email me about new arrivals and shopping updates",
        widget=forms.CheckboxInput(attrs={"class": "h-4 w-4 rounded border-stone-300 text-[#6B1D2F]"}),
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "phone", "email_opt_in", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ("username", "password1", "password2"):
            self.fields[field_name].widget.attrs.update({"class": INPUT_CLASS})

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class OTPVerifyForm(forms.Form):
    otp_code = forms.CharField(
        label="6-Digit Verification Code",
        max_length=6,
        min_length=6,
        widget=forms.TextInput(
            attrs={
                "class": INPUT_CLASS + " text-center tracking-[0.5em] text-lg font-semibold",
                "placeholder": "••••••",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
            }
        ),
    )

    def clean_otp_code(self):
        code = (self.cleaned_data.get("otp_code") or "").strip()
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError("Please enter the 6-digit numeric code sent to your email.")
        return code
