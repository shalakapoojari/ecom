# Operations runbook

## Stuck or unpaid order

1. Open the order in `/dashboard/orders/` and check payment attempts, webhook events, and the audit timeline.
2. Run `python manage.py reconcile_payments --minutes 1 --batch-size 100 --settings=config.settings.production` to poll stale Razorpay attempts. The command is idempotent; it only confirms captured payments after matching INR amount and currency.
3. If Razorpay shows a captured payment but the order remains unpaid, inspect the `WebhookEvent.processing_error` and owner alerts. Do not manually mark it paid. Re-send the signed webhook from Razorpay or run reconciliation after correcting configuration.
4. If the order is still unpaid after the expiry window, `expire_unpaid_orders` cancels it and releases its reservation. A later capture triggers the safety-net refund flow.

## Refund

1. Confirm the Razorpay payment is captured and identify the exact amount and item quantities to restock.
2. Use the order dashboard refund form. A refund request is stored before the API call and reserves remaining refundable value, so another request cannot exceed the original order total.
3. `PENDING` means Razorpay has accepted the request; the signed `refund.processed` webhook finalizes order payment state and any selected restock. `FAILED` means check the owner alert and Razorpay Dashboard before retrying with a fresh dashboard request.
4. Verify the `Refund`, `OrderEvent`, `StockMovement`, and customer notification records. Never change payment or inventory values directly in the database.

## Notifications

Inspect `/dashboard/notifications/`. `PENDING` records are retried by the scheduled worker with exponential backoff; `DEAD` records exhausted their retry limit. Fix provider credentials or template issues before manually retrying. OTP bodies are redacted in stored logs.
