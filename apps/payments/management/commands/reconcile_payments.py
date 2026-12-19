from django.core.management.base import BaseCommand
from apps.payments.services import reconcile_payment_attempts


class Command(BaseCommand):
    help = "Poll Razorpay for stale awaiting-payment attempts and reconcile captured/failed payments."

    def add_arguments(self, parser):
        parser.add_argument("--minutes", type=int, default=15)
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        result = reconcile_payment_attempts(minutes=options["minutes"], batch_size=options["batch_size"])
        self.stdout.write(self.style.SUCCESS(
            f"Reconciled {result['checked']} attempt(s): {result['captured']} captured, "
            f"{result['failed']} failed, {result['errors']} error(s)."
        ))
