"""Shared cache keys and invalidation helpers for public storefront data."""

from django.core.cache import cache
import time

SITE_SETTINGS_KEY = "core:site_settings:v1"
NAV_CATEGORIES_KEY = "storefront:nav_categories:v1"
HOMEPAGE_DATA_KEY = "storefront:homepage_data:v1"
PUBLIC_CONTENT_VERSION_KEY = "storefront:public_content_version"


def invalidate_public_site_cache(**kwargs) -> None:
    """Clear cached shared content after a public or site-setting model changes."""
    cache.delete_many([SITE_SETTINGS_KEY, NAV_CATEGORIES_KEY, HOMEPAGE_DATA_KEY])
    cache.set(PUBLIC_CONTENT_VERSION_KEY, time.time_ns(), timeout=None)
