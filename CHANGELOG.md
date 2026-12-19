# Changelog

## Unreleased

- Hardened login redirects and cart add redirects against external destinations.
- Merged guest carts after OTP login and registration verification, capping merged quantities to currently available stock.
- Required email OTP verification at registration and added an explicit unchecked marketing opt-in.
- Added request rate limits to login, OTP verification/resend, registration, order tracking, contact submissions, and cart additions.
- Required server-verified Razorpay capture amount and INR currency before confirming payment; kept mismatch and paid-without-stock paths committed so alerts/refunds are recorded.
- Replaced unsafe product variant JSON interpolation with Django's `json_script`.
- Documented the unpaid-order expiry scheduled task.
- Added shared product-card annotations/prefetches and reduced repeated catalog, cart, and homepage queries.
- Added cache invalidation for shared site settings, navigation, and homepage data; disabled per-request session writes and enabled cached database sessions.
- Added responsive WebP derivatives and the `backfill_product_images` command for existing catalog photos.
- Added MySQL FULLTEXT search with an SQLite `icontains` fallback and dashboard zero-result search insights.
- Added production manifest static storage, a MySQL CI service, and a dev-only local MySQL compose service.

### Phase 3 — Enterprise operations

- Added pending notification delivery with bounded batches, row-lock-aware claims, exponential backoff, dead-letter status, and retry scheduling.
- Added payment reconciliation, expired reservation release, stale data purge, and daily sales report commands with PythonAnywhere schedules.
- Made refund requests idempotent and asynchronous with webhook finalization, partial refunds, item-level restocking, and a dashboard refund history.
- Added immutable order timeline coverage, group-based dashboard permissions, and least-privilege Catalog Manager, Fulfillment, Support, and Owner roles.
- Added owner alerts for contact inquiries and low-stock threshold crossings, plus configurable Anymail providers and bounce/complaint suppression.
- Added request-ID JSON logging, off-site backup/restore steps, MySQL CI checks, dependency auditing, linting, and staging guidance.

### Phases 4–6 — Commerce, growth, and storefront accessibility
- Added inclusive GST rate and HSN configuration with per-order CGST/SGST or IGST snapshots, seller-state configuration, tax-focused tests, state selection, and Indian phone validation.
- Seeded editable policy drafts, linked them in the footer, and captured checkout terms acceptance. Added an optional analytics consent choice (no analytics scripts are currently enabled).
- Added coupon codes with fixed/percentage discounts, date/minimum/usage limits, serialized redemption, and order-linked redemption records.
- Added dynamic variant-axis selectors for catalog options, skip-to-content, focus visibility, reduced-motion handling, alert roles, and removed the Tailwind CDN reference.
- Limitation: history tracking, invoice generation/credit notes, remaining GST exports, profile data export/deletion, pincode autofill, courier integration, the remaining Phase 5 growth features, full dashboard/reporting bulk tools, and Lighthouse automation remain outstanding. `django-simple-history` could not be installed in this network-restricted environment, so it was not added.
