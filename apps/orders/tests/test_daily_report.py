from datetime import datetime, time, timedelta
from io import StringIO
from decimal import Decimal
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from apps.notifications.models import NotificationLog
from apps.orders.models import Order


class DailyReportCommandTests(TestCase):
    def test_daily_report_queues_once_for_yesterday(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        order = Order.objects.create(
            customer_name="Asha",
            customer_email="asha@example.com",
            customer_phone="9876543210",
            shipping_address_line_1="10 MG Road",
            shipping_city="Pune",
            shipping_state="Maharashtra",
            shipping_postal_code="411001",
            subtotal=Decimal("1200.00"),
            total_amount=Decimal("1200.00"),
            payment_status=Order.PaymentStatus.PAID,
            paid_at=timezone.make_aware(
                datetime.combine(yesterday, time.min), timezone.get_current_timezone()
            ),
        )
        output = StringIO()
        call_command("daily_report", stdout=output)
        call_command("daily_report", stdout=StringIO())
        logs = NotificationLog.objects.filter(idempotency_key=f"DAILY_REPORT:{yesterday.isoformat()}")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.get().status, NotificationLog.Status.SENT)
        self.assertIn("1 paid order", logs.get().body_text)
