"""Transactional & marketing email rendering, deduplication, OTP redaction, and retry handling."""

import logging
from datetime import timedelta
from django.conf import settings
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError
from django.db import connection, transaction
from django.template.loader import render_to_string
from django.utils import timezone
from apps.notifications.models import NotificationLog

logger = logging.getLogger(__name__)

UNSUBSCRIBE_SALT = "shivaniarts-email-unsubscribe"


def make_unsubscribe_token(user_id: int) -> str:
    return signing.dumps({"uid": user_id}, salt=UNSUBSCRIBE_SALT)


def verify_unsubscribe_token(token: str) -> int | None:
    try:
        data = signing.loads(token, salt=UNSUBSCRIBE_SALT, max_age=60 * 60 * 24 * 90)
        return int(data["uid"])
    except Exception:
        return None


def dispatch_notification(
    log: NotificationLog,
    extra_headers: dict | None = None,
    override_body_text: str | None = None,
    override_body_html: str | None = None,
) -> bool:
    """Attempt to send a logged notification via Django SMTP backend."""
    try:
        body_text = override_body_text if override_body_text is not None else log.body_text
        body_html = override_body_html if override_body_html is not None else log.body_html
        msg = EmailMultiAlternatives(
            subject=log.subject,
            body=body_text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[log.recipient_email],
            headers=extra_headers or {},
        )
        if body_html:
            msg.attach_alternative(body_html, "text/html")
        msg.send(fail_silently=False)
        log.status = NotificationLog.Status.SENT
        log.sent_at = timezone.now()
        log.last_error = ""
        log.save(update_fields=["status", "sent_at", "last_error", "updated_at"])
        return True
    except Exception as exc:
        logger.exception("Failed sending notification %s", log.id)
        log.retry_count += 1
        if log.retry_count >= log.max_retries:
            log.status = NotificationLog.Status.DEAD
            log.next_retry_at = None
        else:
            log.status = NotificationLog.Status.PENDING
            delay_minutes = min(5 * (2 ** (log.retry_count - 1)), 360)
            log.next_retry_at = timezone.now() + timedelta(minutes=delay_minutes)
        log.last_error = str(exc)[:1000]
        log.save(update_fields=["status", "retry_count", "next_retry_at", "last_error", "updated_at"])
        return False


def _create_and_send_email(
    recipient_email: str,
    event_type: str,
    subject: str,
    base_tpl: str,
    context: dict,
    order=None,
    idempotency_key: str | None = None,
    redact_stored_body: bool = False,
    extra_headers: dict | None = None,
    send_immediately: bool = False,
) -> NotificationLog | None:
    if idempotency_key and NotificationLog.objects.filter(idempotency_key=idempotency_key).exists():
        return None

    full_context = {
        "site_url": settings.SITE_URL.rstrip("/"),
        **context,
    }
    body_text = render_to_string(f"{base_tpl}.txt", full_context)
    body_html = render_to_string(f"{base_tpl}.html", full_context)

    stored_text = "[OTP redacted]" if redact_stored_body else body_text
    stored_html = "[OTP redacted]" if redact_stored_body else body_html

    try:
        log = NotificationLog.objects.create(
            recipient_email=recipient_email,
            event_type=event_type,
            order=order,
            subject=subject,
            body_text=stored_text,
            body_html=stored_html,
            status=NotificationLog.Status.PENDING,
            max_retries=1 if redact_stored_body else 3,
            idempotency_key=idempotency_key,
        )
    except IntegrityError:
        return None

    if send_immediately:
        dispatch_notification(
            log,
            extra_headers=extra_headers,
            override_body_text=body_text if redact_stored_body else None,
            override_body_html=body_html if redact_stored_body else None,
        )
    return log


def send_otp_email(user, otp_code: str, purpose: str = "Sign-In") -> NotificationLog | None:
    """Send 6-digit verification OTP to user's email without storing raw OTP in NotificationLog."""
    return _create_and_send_email(
        recipient_email=user.email,
        event_type=NotificationLog.EventType.OTP_LOGIN,
        subject=f"Your Shivani Arts {purpose} Verification Code",
        base_tpl="emails/otp_login",
        context={"user": user, "otp_code": otp_code, "purpose": purpose},
        redact_stored_body=True,
        send_immediately=True,
    )


def send_password_reset_email(user, reset_url: str) -> NotificationLog | None:
    """Send a password reset link while keeping the token out of stored notification content."""
    return _create_and_send_email(
        recipient_email=user.email,
        event_type=NotificationLog.EventType.PASSWORD_RESET,
        subject="Reset your Shivani Arts password",
        base_tpl="emails/password_reset",
        context={"user": user, "reset_url": reset_url},
        redact_stored_body=True,
        send_immediately=True,
    )


def send_order_notification(
    order,
    event_type: str,
    extra_context: dict | None = None,
    idempotency_key: str | None = None,
) -> NotificationLog | None:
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
        idempotency_key=idempotency_key,
        send_immediately=event_type in {
            NotificationLog.EventType.ORDER_CONFIRMATION,
            NotificationLog.EventType.PAYMENT_FAILED,
        },
    )


def send_owner_alert(subject: str, message: str, order=None, idempotency_key: str | None = None) -> NotificationLog | None:
    """Send operational/security alert to OWNER_NOTIFICATION_EMAIL."""
    owner_email = getattr(settings, "OWNER_NOTIFICATION_EMAIL", "")
    if not owner_email:
        return None
    if idempotency_key and NotificationLog.objects.filter(idempotency_key=idempotency_key).exists():
        return None
    try:
        log = NotificationLog.objects.create(
            recipient_email=owner_email,
            event_type=NotificationLog.EventType.OWNER_ALERT,
            order=order,
            subject=f"[Shivani Arts Alert] {subject}"[:255],
            body_text=message,
            body_html="",
            status=NotificationLog.Status.PENDING,
            idempotency_key=idempotency_key,
        )
    except IntegrityError:
        return None
    dispatch_notification(log)
    return log


def notify_subscribers_new_product(product) -> int:
    """Send new-arrival announcement email to opted-in active customers."""
    if not product.is_active or product.is_archived:
        return 0
    from apps.accounts.models import User

    recipients = User.objects.filter(
        is_active=True,
        email_opt_in=True,
        email_verified=True,
        email_delivery_blocked=False,
    ).exclude(email="")

    site_url = settings.SITE_URL.rstrip("/")
    sent_count = 0
    for user in recipients:
        token = make_unsubscribe_token(user.id)
        unsub_url = f"{site_url}/accounts/unsubscribe/{token}/"
        log = _create_and_send_email(
            recipient_email=user.email,
            event_type=NotificationLog.EventType.NEW_PRODUCT,
            subject=f"New Arrival: {product.name} | Shivani Arts",
            base_tpl="emails/new_product",
            context={"user": user, "product": product, "unsubscribe_url": unsub_url},
            extra_headers={"List-Unsubscribe": f"<{unsub_url}>"},
            idempotency_key=f"NEW_PRODUCT:{product.pk}:{user.pk}",
        )
        if log:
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
            user__email_verified=True,
            user__email_delivery_blocked=False,
            abandoned_reminder_sent_at__isnull=True,
            updated_at__lte=cutoff,
        )
        .select_related("user")
        .prefetch_related("items__variant__product")
        .distinct()
    )

    site_url = settings.SITE_URL.rstrip("/")
    sent_count = 0
    for cart in carts:
        items = list(cart.items.all())
        if not items or not cart.user.email:
            continue
        token = make_unsubscribe_token(cart.user.id)
        unsub_url = f"{site_url}/accounts/unsubscribe/{token}/"
        log = _create_and_send_email(
            recipient_email=cart.user.email,
            event_type=NotificationLog.EventType.ABANDONED_CART,
            subject="You Left Something Special in Your Bag | Shivani Arts",
            base_tpl="emails/abandoned_cart",
            context={"user": cart.user, "cart": cart, "items": items, "unsubscribe_url": unsub_url},
            extra_headers={"List-Unsubscribe": f"<{unsub_url}>"},
            idempotency_key=f"ABANDONED_CART:{cart.pk}",
        )
        cart.abandoned_reminder_sent_at = timezone.now()
        cart.save(update_fields=["abandoned_reminder_sent_at", "updated_at"])
        if log:
            sent_count += 1
    return sent_count


def send_pending_notifications(batch_size: int = 100) -> tuple[int, int]:
    """Claim and send due notifications, recovering abandoned worker claims."""
    now = timezone.now()
    NotificationLog.objects.filter(
        status=NotificationLog.Status.SENDING,
        updated_at__lte=now - timedelta(minutes=15),
    ).update(status=NotificationLog.Status.PENDING, next_retry_at=now)

    with transaction.atomic():
        queryset = NotificationLog.objects.filter(
            status=NotificationLog.Status.PENDING,
            next_retry_at__lte=now,
        ).order_by("created_at", "id")
        if connection.features.has_select_for_update:
            queryset = queryset.select_for_update(
                skip_locked=connection.features.has_select_for_update_skip_locked
            )
        logs = list(queryset[: max(1, min(batch_size, 1000))])
        ids = [log.pk for log in logs]
        if ids:
            NotificationLog.objects.filter(pk__in=ids, status=NotificationLog.Status.PENDING).update(
                status=NotificationLog.Status.SENDING,
                updated_at=now,
            )

    sent = 0
    failed = 0
    for log in logs:
        log.status = NotificationLog.Status.SENDING
        if dispatch_notification(log):
            sent += 1
        else:
            failed += 1
    return sent, failed


def retry_failed_notifications() -> tuple[int, int]:
    """Compatibility wrapper; retryable failures are queued as PENDING."""
    return send_pending_notifications()
