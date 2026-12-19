from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone
from apps.accounts.models import LoginOTP
from apps.cart.models import Cart
from apps.notifications.models import NotificationLog
from apps.payments.models import WebhookEvent


class Command(BaseCommand):
    help = "Purge expired OTPs, old inactive guest carts, and aged webhook/notification logs."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        now = timezone.now()
        otp_qs = LoginOTP.objects.filter(Q(is_used=True) | Q(expires_at__lt=now))
        guest_cart_qs = Cart.objects.filter(
            user__isnull=True, is_active=False, updated_at__lt=now - timedelta(days=30)
        )
        webhook_qs = WebhookEvent.objects.filter(
            created_at__lt=now - timedelta(days=settings.WEBHOOK_EVENT_RETENTION_DAYS)
        )
        notification_qs = NotificationLog.objects.filter(
            created_at__lt=now - timedelta(days=settings.NOTIFICATION_LOG_RETENTION_DAYS)
        ).exclude(status__in=[NotificationLog.Status.PENDING, NotificationLog.Status.SENDING])
        counts = {
            "login OTPs": otp_qs.count(),
            "inactive guest carts": guest_cart_qs.count(),
            "webhook events": webhook_qs.count(),
            "notification logs": notification_qs.count(),
        }
        if not options["dry_run"]:
            otp_qs.delete()
            guest_cart_qs.delete()
            webhook_qs.delete()
            notification_qs.delete()
        action = "Would purge" if options["dry_run"] else "Purged"
        summary = ", ".join(f"{count} {label}" for label, count in counts.items())
        self.stdout.write(self.style.SUCCESS(f"{action}: {summary}."))
