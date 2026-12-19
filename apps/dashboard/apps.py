from django.apps import AppConfig
from django.db.models.signals import post_migrate


class DashboardConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.dashboard"
    verbose_name = "Owner Dashboard"

    def ready(self):
        from apps.dashboard.permissions import ensure_dashboard_groups

        post_migrate.connect(ensure_dashboard_groups, sender=self, dispatch_uid="dashboard_provision_roles")
