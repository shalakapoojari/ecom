"""Global template context processors for Shivani Arts."""

from urllib.parse import quote
from apps.core.models import SiteSettings


def site_context(request):
    """Provide site settings, top-level navigation categories, and WhatsApp link."""
    site_settings = SiteSettings.get_solo()
    whatsapp_number = "".join(ch for ch in (site_settings.whatsapp_number or "") if ch.isdigit())
    whatsapp_url = ""
    if whatsapp_number:
        msg = quote(site_settings.whatsapp_default_message or "")
        whatsapp_url = f"https://wa.me/{whatsapp_number}?text={msg}"

    # Lazy import to avoid circularity during migrations
    nav_categories = []
    try:
        from apps.catalog.models import Category

        nav_categories = list(
            Category.objects.filter(is_active=True, parent__isnull=True)
            .prefetch_related("children")
            .order_by("display_order", "name")[:8]
        )
    except Exception:
        nav_categories = []

    return {
        "site_settings": site_settings,
        "whatsapp_url": whatsapp_url,
        "nav_categories": nav_categories,
    }
