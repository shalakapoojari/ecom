"""Assign safe default dashboard groups for users with operational roles."""

from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver
from apps.accounts.models import User

DASHBOARD_GROUPS = ("Owner", "Catalog Manager", "Fulfillment", "Support")


@receiver(post_save, sender=User, dispatch_uid="accounts_assign_dashboard_group")
def assign_dashboard_group(sender, instance: User, **kwargs):
    """Keep newly created/role-changed accounts aligned with least-privilege defaults."""
    if not instance.pk:
        return
    known_groups = Group.objects.filter(name__in=DASHBOARD_GROUPS)
    if instance.role == User.Role.OWNER:
        instance.groups.remove(*known_groups.exclude(name="Owner"))
        owner_group = Group.objects.filter(name="Owner").first()
        if owner_group:
            instance.groups.add(owner_group)
    elif instance.role == User.Role.STAFF:
        if not instance.groups.filter(name__in=DASHBOARD_GROUPS).exists():
            support_group = Group.objects.filter(name="Support").first()
            if support_group:
                instance.groups.add(support_group)
    else:
        instance.groups.remove(*known_groups)
