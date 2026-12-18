"""Transactional email rendering, logging, and retry handling."""

import logging
from datetime import timedelta
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone
from apps.notifications.models import NotificationLog

logger = logging.getLogger(__name__)


def dispatch_notification(log: NotificationLog) -> bool:
    """Attempt to send a logged notification via Django SMTP backend."""
    try:
        msg = EmailMultiAlternatives(
            subject=log.subject,
            body=log.body_text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[log.recipient_email],
        )
        if log.body_html:
            msg.attach_alternative(log.body_html, "text/html")
        msg.send(fail_silently=False)
        log.status = NotificationLog.Status.SENT
        log.sent_at = timezone.now()
        log.last_error = ""
        log.save(update_fields=["status", "sent_at", "last_error", "updated_at"])
        return True
    except Exception as exc:
        logger.exception("Failed sending notification %s to %s", log.id, log.recipient_email)
        log.status = NotificationLog.Status.FAILED
        log.retry_count += 1
        log.last_error = str(exc)[:1000]
        log.save(update_fields=["status", "retry_count", "last_error", "updated_at"])
        return False


def _create_and_send_email(
    recipient_email: str,
    event_type: str,
    subject: str,
    base_tpl: str,
    context: dict,
    order=None,
) -> NotificationLog:
    full_context = {
        "site_url": settings.SITE_URL.rstrip("/"),
        **context,
    }
    body_text = render_to_string(f"{base_tpl}.txt", full_context)
    body_html = render_to_string(f"{base_tpl}.html", full_context)

    log = NotificationLog.objects.create(
        recipient_email=recipient_email,
        event_type=event_type,
        order=order,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        status=NotificationLog.Status.PENDING,
    )
    dispatch_notification(log)
    return log


def send_otp_email(user, otp_code: str) -> NotificationLog:
    """Send 6-digit login verification OTP to user's email."""
    return _create_and_send_email(
        recipient_email=user.email,
        event_type=NotificationLog.EventType.OTP_LOGIN,
        subject="Your Shivani Arts Sign-In Verification Code",
        base_tpl="emails/otp_login",
        context={"user": user, "otp_code": otp_code},
    )


def send_order_notification(order, event_type: str, extra_context: dict | None = None) -> NotificationLog:
    """Render, log, and send an order-related transactional email."""
    template_map = {
        NotificationLog.EventType.ORDER_PLACED: (
            f"Order Placed — {order.order_number} | Shivani Arts",
            "emails/order_placed",
        ),
        NotificationLog.EventType.ORDER_CONFIRMATION: (
            f"Order Confirmed — {order.order_number} | Shivani Arts",
            "emails/order_confirmation",
        ),
        NotificationLog.EventType.ORDER_SHIPPED: (
            f"Your Order {order.order_number} Has Shipped | Shivani Arts",
            "emails/order_shipped",
        ),
        NotificationLog.EventType.ORDER_DELIVERED: (
            f"Order Delivered — {order.order_number} | Shivani Arts",
            "emails/order_delivered",
        ),
        NotificationLog.EventType.ORDER_CANCELLED: (
            f"Order Cancelled — {order.order_number} | Shivani Arts",
            "emails/order_cancelled",
        ),
        NotificationLog.EventType.ORDER_REFUNDED: (
            f"Refund Processed — {order.order_number} | Shivani Arts",
            "emails/order_refunded",
        ),
        NotificationLog.EventType.PAYMENT_FAILED: (
            f"Payment Incomplete for Order {order.order_number} | Shivani Arts",
            "emails/payment_failed",
        ),
    }

    subject, base_tpl = template_map.get(
        event_type,
        (f"Order Update — {order.order_number} | Shivani Arts", "emails/order_confirmation"),
    )

    return _create_and_send_email(
        recipient_email=order.customer_email,
        event_type=event_type,
        subject=subject,
        base_tpl=base_tpl,
        context={"order": order, **(extra_context or {})},
        order=order,
    )


def notify_subscribers_new_product(product) -> int:
    """Send new-arrival announcement email to opted-in active customers."""
    if not product.is_active or product.is_archived:
        return 0
    from apps.accounts.models import User

    recipients = User.objects.filter(
        is_active=True,
        email_opt_in=True,
    ).exclude(email="")

    sent_count = 0
    for user in recipients:
        log = _create_and_send_email(
            recipient_email=user.email,
            event_type=NotificationLog.EventType.NEW_PRODUCT,
            subject=f"New Arrival: {product.name} | Shivani Arts",
            base_tpl="emails/new_product",
            context={"user": user, "product": product},
        )
        if log.status == NotificationLog.Status.SENT:
            sent_count += 1
    return sent_count


def send_abandoned_cart_reminders(hours_threshold: int = 2) -> int:
    """Send reminder emails to logged-in users who left items in their active cart."""
    from apps.cart.models import Cart

    cutoff = timezone.now() - timedelta(hours=hours_threshold)
    carts = (
        Cart.objects.filter(
            is_active=True,
            user__isnull=False,
            user__is_active=True,
            user__email_opt_in=True,
            abandoned_reminder_sent_at__isnull=True,
            updated_at__lte=cutoff,
        )
        .select_related("user")
        .prefetch_related("items__variant__product")
        .distinct()
    )

    sent_count = 0
    for cart in carts:
        items = list(cart.items.all())
        if not items or not cart.user.email:
            continue
        log = _create_and_send_email(
            recipient_email=cart.user.email,
            event_type=NotificationLog.EventType.ABANDONED_CART,
            subject="You Left Something Special in Your Bag | Shivani Arts",
            base_tpl="emails/abandoned_cart",
            context={"user": cart.user, "cart": cart, "items": items},
        )
        cart.abandoned_reminder_sent_at = timezone.now()
        cart.save(update_fields=["abandoned_reminder_sent_at", "updated_at"])
        if log.status == NotificationLog.Status.SENT:
            sent_count += 1
    return sent_count


def retry_failed_notifications() -> tuple[int, int]:
    """Retry failed notifications that have not exceeded max_retries."""
    pending_logs = NotificationLog.objects.filter(
        status=NotificationLog.Status.FAILED,
        retry_count__lt=3,
    ).order_by("created_at")[:50]
    sent = 0
    failed = 0
    for log in pending_logs:
        if log.retry_count < log.max_retries:
            if dispatch_notification(log):
                sent += 1
            else:
                failed += 1
    return sent, failed
