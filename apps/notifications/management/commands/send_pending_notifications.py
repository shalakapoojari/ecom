from django.core.management.base import BaseCommand
from apps.notifications.services import send_pending_notifications


class Command(BaseCommand):
    help = "Send due pending notifications in a bounded batch."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        sent, failed = send_pending_notifications(batch_size=options["batch_size"])
        self.stdout.write(self.style.SUCCESS(f"Processed notifications: {sent} sent, {failed} failed."))
