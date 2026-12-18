from django.core.management.base import BaseCommand
from apps.notifications.services import send_abandoned_cart_reminders


class Command(BaseCommand):
    help = "Send abandoned cart reminder emails to users who left items in their bag."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=2, help="Minimum hours since cart was last updated.")

    def handle(self, *args, **options):
        sent = send_abandoned_cart_reminders(hours_threshold=options["hours"])
        self.stdout.write(self.style.SUCCESS(f"Sent {sent} abandoned cart reminder email(s)."))
