from django.core.management.base import BaseCommand
from apps.orders.services import expire_unpaid_orders


class Command(BaseCommand):
    help = "Cancel unpaid AWAITING_PAYMENT orders older than N hours and release stock reservations."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=None, help="Age in hours before expiring unpaid orders.")

    def handle(self, *args, **options):
        count = expire_unpaid_orders(hours=options["hours"])
        self.stdout.write(self.style.SUCCESS(f"Expired {count} unpaid order(s)."))
