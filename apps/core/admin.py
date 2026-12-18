from django.contrib import admin
from apps.core.models import SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    list_display = ("brand_name", "support_email", "support_phone", "free_shipping_threshold")
