from django.core.management.base import BaseCommand
from apps.notifications.services import retry_failed_notifications


class Command(BaseCommand):
    help = "Retry failed transactional email notifications."

    def handle(self, *args, **options):
        sent, failed = retry_failed_notifications()
        self.stdout.write(self.style.SUCCESS(f"Retried notifications: {sent} sent, {failed} failed."))
