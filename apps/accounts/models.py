"""Custom user model with role-based access and customer addresses."""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from apps.core.models import TimeStampedModel


class User(AbstractUser):
    """Custom user supporting Owner, Staff, and Customer roles."""

    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        STAFF = "STAFF", "Staff"
        CUSTOMER = "CUSTOMER", "Customer"

    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )
    email_opt_in = models.BooleanField(
        default=False,
        help_text="Explicitly opt in to new arrival and cart reminder emails.",
    )
    email_verified = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True once the user verifies their email address via OTP.",
    )
    email_delivery_blocked = models.BooleanField(
        default=False,
        help_text="Set after a hard bounce or spam complaint from the configured email provider.",
    )

    class Meta:
        indexes = [
            models.Index(fields=["email"]),
            models.Index(fields=["role"]),
        ]

    @property
    def is_dashboard_authorized(self) -> bool:
        return self.is_superuser or self.has_perm("core.access_dashboard")

    def __str__(self) -> str:
        return self.email or self.username


class Address(TimeStampedModel):
    """Saved shipping address for registered customers."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="addresses",
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    address_line_1 = models.CharField(max_length=255)
    address_line_2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100, default="India")
    is_default = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "Addresses"
        ordering = ["-is_default", "-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} — {self.city}, {self.postal_code}"


class LoginOTP(TimeStampedModel):
    """Hashed 6-digit email OTP for 2-step account login verification."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="login_otps",
    )
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    is_used = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_expired(self) -> bool:
        return timezone.now() > self.expires_at

    @property
    def is_usable(self) -> bool:
        return not self.is_used and not self.is_expired and self.attempts < self.max_attempts

    def __str__(self) -> str:
        return f"OTP for {self.user.email} (used={self.is_used})"
