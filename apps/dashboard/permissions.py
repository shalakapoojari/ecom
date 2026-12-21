"""Provision dashboard groups and their least-privilege Django permissions."""

from django.apps import apps
from django.contrib.auth.management import create_permissions
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

GROUP_NAMES = ("Catalog Manager", "Fulfillment", "Support", "Owner")

ROLE_PERMISSIONS = {
    "Catalog Manager": (
        "core.access_dashboard",
        "catalog.view_category", "catalog.add_category", "catalog.change_category",
        "catalog.view_collection", "catalog.add_collection", "catalog.change_collection",
        "catalog.view_product", "catalog.add_product", "catalog.change_product",
        "catalog.view_productvariant", "catalog.add_productvariant", "catalog.change_productvariant",
        "catalog.view_productimage", "catalog.add_productimage", "catalog.change_productimage", "catalog.delete_productimage",
        "catalog.view_attributedefinition", "catalog.add_attributedefinition", "catalog.change_attributedefinition",
        "catalog.view_attributeoption", "catalog.add_attributeoption", "catalog.change_attributeoption",
        "catalog.view_categoryattribute", "catalog.add_categoryattribute", "catalog.change_categoryattribute",
        "storefront.view_searchquery",
    ),
    "Fulfillment": (
        "core.access_dashboard", "orders.view_order", "orders.change_order",
        "shipping.view_shipment", "shipping.add_shipment", "shipping.change_shipment",
        "shipping.view_shipmentevent", "shipping.add_shipmentevent", "shipping.change_shipmentevent",
        "catalog.view_product", "catalog.view_productvariant", "catalog.change_productvariant",
        "inventory.view_stockmovement", "inventory.view_stockreservation",
    ),
    "Support": (
        "core.access_dashboard", "orders.view_order", "notifications.view_notificationlog",
        "storefront.view_contactinquiry", "storefront.change_contactinquiry",
    ),
}


def _get_or_create_permission(app_label: str, qualified_codename: str) -> Permission:
    existing = Permission.objects.filter(content_type__app_label=app_label, codename=qualified_codename).first()
    if existing:
        return existing
    model_name = qualified_codename.split("_", 1)[-1]
    app_config = apps.get_app_config(app_label)
    for model in app_config.get_models():
        if any(codename == qualified_codename for codename, _ in model._meta.permissions):
            model_name = model._meta.model_name
            break
    action = qualified_codename
    content_type = ContentType.objects.get(app_label=app_label, model=model_name)
    permission, _ = Permission.objects.get_or_create(
        content_type=content_type,
        codename=action,
        defaults={"name": action.replace("_", " ").title()},
    )
    return permission


def ensure_dashboard_groups(sender=None, **kwargs) -> None:
    """Create/update role groups after Django has generated model permissions."""
    database = kwargs.get("using", "default")
    for app_config in apps.get_app_configs():
        create_permissions(app_config, verbosity=0, interactive=False, using=database)
    for name in GROUP_NAMES:
        Group.objects.get_or_create(name=name)
    for name, codenames in ROLE_PERMISSIONS.items():
        group = Group.objects.get(name=name)
        permissions = []
        for qualified in codenames:
            app_label, codename = qualified.split(".", 1)
            try:
                permissions.append(_get_or_create_permission(app_label, codename))
            except ContentType.DoesNotExist:
                continue
        group.permissions.set(permissions)
    Group.objects.get(name="Owner").permissions.set(Permission.objects.all())
