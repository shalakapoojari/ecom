"""Handle email-provider bounce and complaint tracking events."""

import logging
from apps.accounts.models import User

logger = logging.getLogger(__name__)
BAD_DELIVERY_EVENTS = {"bounced", "rejected", "failed", "complained"}


def disable_marketing_for_bad_email(email: str) -> int:
    """Stop marketing to addresses that hard-bounced or complained; keep transactional mail enabled."""
    if not email:
        return 0
    return User.objects.filter(email__iexact=email).update(email_opt_in=False, email_delivery_blocked=True)


def connect_anymail_tracking() -> None:
    """Connect to Anymail tracking if the optional provider package is installed."""
    try:
        from anymail.signals import tracking
    except ImportError:
        return

    def handle_tracking(sender, event, esp_name, **kwargs):
        if getattr(event, "event_type", "") in BAD_DELIVERY_EVENTS:
            changed = disable_marketing_for_bad_email(getattr(event, "recipient", ""))
            if changed:
                logger.info("Disabled marketing for a bad email address from %s tracking event", esp_name)

    tracking.connect(handle_tracking, dispatch_uid="notifications_anymail_bad_delivery")
