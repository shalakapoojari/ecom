from datetime import datetime, time, timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db.models import Count, Sum
from django.utils import timezone as django_timezone
from apps.notifications.services import send_owner_alert
from apps.orders.models import Order


class Command(BaseCommand):
    help = "Email the owner a summary of yesterday's paid sales."

    def handle(self, *args, **options):
        today = django_timezone.localdate()
        yesterday = today - timedelta(days=1)
        current_tz = django_timezone.get_current_timezone()
        start = django_timezone.make_aware(datetime.combine(yesterday, time.min), current_tz)
        end = django_timezone.make_aware(datetime.combine(today, time.min), current_tz)
        paid_orders = Order.objects.filter(
            payment_status__in=[Order.PaymentStatus.PAID, Order.PaymentStatus.PARTIALLY_REFUNDED],
            paid_at__gte=start,
            paid_at__lt=end,
        )
        totals = paid_orders.aggregate(order_count=Count("id"), revenue=Sum("total_amount"))
        count = totals["order_count"] or 0
        revenue = totals["revenue"] or Decimal("0.00")
        average = revenue / count if count else Decimal("0.00")
        message = (
            f"Sales report for {yesterday}: {count} paid order(s), gross revenue INR {revenue:.2f}, "
            f"average order value INR {average:.2f}."
        )
        log = send_owner_alert(
            f"Daily sales report — {yesterday}",
            message,
            idempotency_key=f"DAILY_REPORT:{yesterday.isoformat()}",
        )
        self.stdout.write(self.style.SUCCESS("Queued daily report." if log else "Daily report already queued or owner email missing."))
