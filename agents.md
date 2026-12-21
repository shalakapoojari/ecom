# AGENTS.md

Guidance for AI coding agents (Claude Code, Cursor, Codex, Copilot, etc.) working on **Shivani Arts**, a Django e-commerce store for women's fashion and handcrafted accessories in India. Read this fully before making changes. If this file conflicts with a user's explicit instruction, follow the user and mention the conflict.

---

## 1. Project at a glance

- **Stack (do not change):** Django, MySQL in production / SQLite in development, Razorpay payments, server-rendered Django templates, hand-written plain CSS, and minimal vanilla JavaScript, hosted on PythonAnywhere.
- **Allowed additions:** small progressive-enhancement libraries (htmx, Alpine) and pure-Python, PythonAnywhere-compatible packages. No React/Vue rewrite, no DB switch, no production dependency on Docker.
- **Settings:** `config/settings/{base,development,production}.py`. Default for `manage.py` is `development`. WSGI/ASGI use `production`.
- **Auth model:** `accounts.User` (roles `OWNER`, `STAFF`, `CUSTOMER`). Always use `settings.AUTH_USER_MODEL` / `get_user_model()` in new code, never import `User` into other apps' models.

## 2. Repository map

```
apps/
  core/          TimeStampedModel, SiteSettings singleton, decorators, template tags (inr, query_transform), context processors
  accounts/      User, Address, LoginOTP, 2-step email-OTP login, services.py for OTP logic
  catalog/       Category (tree), Collection, AttributeDefinition/Option, Product, ProductVariant, ProductImage
  cart/          Cart (guest session or user), CartItem, services.py (add/update), checkout form
  inventory/     StockMovement audit log, atomic deduct/restock/adjust (select_for_update)
  orders/        Order (payment_status + fulfillment_status + status), OrderItem snapshots, services.py
  payments/      Razorpay Payment, WebhookEvent, signature checks, idempotent confirm_payment_success
  shipping/      Shipment, ShipmentEvent, services.py
  notifications/ NotificationLog, email rendering/sending/retry, management commands
  storefront/    HeroBanner, HomepageSection, ContentPage, ContactInquiry, public views, sitemaps
  dashboard/     Owner dashboard at /dashboard/ (forms, views, urls)
config/          settings, root urls, wsgi/asgi
templates/       base.html, per-app folders, emails/ (paired .html + .txt), dashboard/
static/          css (plain CSS), js (vanilla JavaScript), images
docs/            deployment_pythonanywhere.md, backup_and_restore.md
```

## 3. Commands

Run from the repo root with the virtualenv active and a `.env` copied from `.env.example` (`SECRET_KEY` is required).

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
python manage.py test                          # run all tests
python manage.py test apps.payments            # one app
python manage.py check                         # always run after changes
python manage.py makemigrations --check --dry-run   # must be clean before finishing
python manage.py check --deploy --settings=config.settings.production   # for security/config changes
```

If `ruff`, `pre-commit`, or CI config exist in the repo, run them too. Don't assume a tool exists without checking.

## 4. Architecture rules

1. **Thin views, fat services.** Business logic lives in `apps/<app>/services.py`. Views parse input, call a service, and render or redirect. Don't put stock, payment, or status logic in views, forms, templates, or model `save()` overrides.
2. **Models** inherit `TimeStampedModel` (except small child tables like `AttributeOption`). Use `TextChoices` for statuses. Add `db_index` or composite `Meta.indexes` for fields used in filters and ordering.
3. **Money** is always `Decimal` with `DecimalField(max_digits=10, decimal_places=2)`. Never use float. Razorpay amounts are integer paise: `int((amount * Decimal("100")).quantize(Decimal("1")))`. Currency is INR.
4. **Order snapshots are immutable.** `OrderItem` copies name, SKU, price, and image at checkout. Never read live product data to display historical orders.
5. **Soft delete, don't hard delete** products and variants (`is_archived`, `is_active`). `OrderItem.variant` is `SET_NULL`; `StockMovement.variant` is `PROTECT`.
6. **Templates** extend `base.html` (storefront) or `dashboard/base_dashboard.html`. Load `core_tags` and use `{{ value|inr }}` for currency. Every transactional email needs both `.html` (extends `emails/base_email.html`) and `.txt`.
7. **Settings via environment.** Anything configurable or secret uses `env(...)` in settings and is documented in `.env.example`. Never hardcode keys, hosts, or emails.
8. **Style:** match surrounding code. Type hints on service functions, docstrings on services, `from __future__` not required. Brand colours: burgundy `#6B1D2F` / `#4B181E`, navy `#14213D`, gold `#C5A059`, ivory `#F6F1EA` / `#FAF7F2`. Headings use Cormorant Garamond, body uses Jost or Plus Jakarta Sans.

## 5. High-risk areas (extra care, extra tests)

Changes touching any of these need thorough tests (success, failure, idempotency, concurrency) and a clear summary of risk in your final message.

### 5.1 Stock and inventory
- All stock changes go through `apps/inventory/services.py` (`deduct_stock_for_order`, `restock_for_order`, `adjust_variant_stock`). Never write `variant.stock_quantity = ...` elsewhere.
- Use `transaction.atomic` + `select_for_update()`, locking variants **ordered by id** to avoid deadlocks.
- Every change writes a `StockMovement`.
- `Order.stock_deducted` makes deduct/restock idempotent. Preserve that.
- `select_for_update` is a no-op on SQLite. Locking behaviour must be verified against MySQL.

### 5.2 Payments (Razorpay)
- Never trust the browser. The payment is confirmed only after **server-side HMAC signature verification** (`verify_razorpay_signature`) or a **verified webhook** (`verify_webhook_signature`).
- `confirm_payment_success` must stay **idempotent**: callback and webhook can both fire, repeatedly, in any order.
- Verify captured amount and currency against `order.total_amount` before confirming.
- Webhooks are stored in `WebhookEvent` (unique `event_id`) before processing.
- Use `RAZORPAY_*` env vars only. Never log keys, signatures, or full card data.
- Test with Razorpay **test** keys. Never run against live keys in dev or CI.

### 5.3 Order lifecycle
- Three separate fields: `payment_status`, `fulfillment_status`, `status`. Change them only via service functions that enforce allowed transitions, not by setting fields ad hoc.
- Cancelling must call `cancel_order` (restores stock). Refunds must go through a refund service and call the Razorpay API.
- Send customer emails with `transaction.on_commit`, never inside an open atomic block that may roll back.

### 5.4 Authentication and sessions
- Login is two-step: password check, then emailed 6-digit OTP (hashed in `LoginOTP`, 10-minute expiry, 5 attempts). Don't weaken or bypass this.
- Never store, log, or render raw OTPs, reset tokens, or `Order.access_token` anywhere except the intended email/URL.
- Redirect targets (`next`, etc.) must be validated with `django.utils.http.url_has_allowed_host_and_scheme`.
- `login()` rotates the session key. Anything keyed to the session (guest cart) must be captured before login.

### 5.5 Migrations
- Every model change ships with a migration. Never edit applied migrations.
- Make changes backwards-safe: add nullable or defaulted columns first; use a data migration plus a follow-up migration for destructive changes.
- Name migrations descriptively (`--name`). Run `makemigrations --check` before finishing.

## 6. Known pitfalls in this codebase

Check these before assuming code is correct, and don't copy the problematic patterns into new code.

- `Product.primary_image`, `display_price`, `in_stock`, `total_stock` and `Category.full_path_name` run queries on every access and bypass `prefetch_related`. This causes N+1 queries in lists. Prefer annotated or prefetched values in list views.
- `|safe` on JSON in templates is an XSS risk. Use `json_script`.
- Context processors (`site_context`, `cart_context`) run on **every** request. Keep them cheap and free of side effects.
- Email sends currently happen synchronously. Prefer enqueueing a `PENDING` `NotificationLog` where the architecture supports it.
- `SESSION_SAVE_EVERY_REQUEST = True` writes to the DB on every request. Don't add dependencies on it.
- Frontend styling uses hand-written plain CSS only. Do not add Node, npm, Tailwind, or frontend build tools.
- Form `<label>` elements are not linked to their inputs. New templates must use `for="{{ field.id_for_label }}"`.
- `OWNER` and `STAFF` currently have equal dashboard power. Don't assume fine-grained permissions exist yet.

## 7. Testing requirements

- Framework: Django `TestCase`. Tests live in each app's `tests.py` (or a `tests/` package if it grows).
- Override email in tests: `@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")`.
- Use `self.captureOnCommitCallbacks(execute=True)` when code uses `transaction.on_commit`.
- Mock Razorpay network calls (`unittest.mock.patch` on `get_razorpay_client`). Tests must never hit the network.
- Required for new behaviour: happy path, validation failure, permission/authorisation failure, and for money/stock/auth logic also idempotency (call twice) and concurrency where feasible.
- For list pages, add `assertNumQueries` tests so N+1 regressions are caught.
- Fix root causes. Don't delete, skip, or loosen a failing test to get green. If a test is wrong, explain why and fix it.

## 8. Security checklist (apply to every change)

- [ ] Every dashboard view uses `@owner_required` (or its successor). Every state-changing view is `@require_POST` with CSRF.
- [ ] Object access is authorised (order access token, ownership, or staff), not just "is logged in". Prevent IDOR and order enumeration.
- [ ] No raw SQL with string formatting. Use the ORM or parameterised queries.
- [ ] User-supplied files are validated (type, size, content) before saving.
- [ ] Rate-limit or otherwise protect anything that sends email or checks credentials.
- [ ] No secrets, tokens, or PII in logs, error messages, or committed files.
- [ ] Production-only security flags stay in `production.py`.

## 9. Working agreement for AI agents

### Before coding
1. Read the relevant files (models, services, views, templates, tests). Don't guess at APIs that exist in this repo.
2. For anything larger than a small fix, post a short plan first: files to change, migrations, risks, and tests to add.
3. Verify framework features against the **installed** Django version's documentation. Don't assume an API exists or behaves like an older version.
4. If a requirement is ambiguous, choose the safest sensible default, state the assumption, and continue. Stop and ask only when a decision is irreversible or affects money, legal, or tax behaviour.

### While coding
- Make the **smallest change that solves the problem**. No drive-by refactors, renames, or reformatting of unrelated code.
- Work in small, reviewable steps; keep each commit to one logical change.
- Reuse existing services, helpers, and template partials before writing new ones.
- No dead code, commented-out blocks, `print` statements, or leftover debug settings.
- Add new dependencies only when necessary: pure-Python, maintained, pinned in `requirements.txt`, with a one-line justification in your summary.
- Don't modify `.env`, production settings behaviour, or migrations that are already applied without saying so explicitly.

### After coding (definition of done)
- [ ] `python manage.py test` passes (full suite, not just your tests)
- [ ] `python manage.py check` is clean
- [ ] `python manage.py makemigrations --check --dry-run` is clean
- [ ] Lint/format tools pass if configured
- [ ] New env vars added to `.env.example`
- [ ] Docs updated if behaviour, setup, scheduled tasks, or deployment changed
- [ ] Final message includes: what changed and why, files touched, migrations, new env vars, new management commands (with the scheduled-task line), manual QA steps, risks, and anything deliberately skipped

### Never do
- Never commit secrets, real keys, or customer data. Use `.env.example` placeholders.
- Never run destructive commands against a real database (`flush`, `reset`, `DROP`, mass `delete()`), and never touch production data or settings.
- Never disable CSRF, signature verification, or auth checks to make something work.
- Never bypass the service layer to change stock, payment, or order status.
- Never silently change pricing, tax, shipping, refund, or email-consent behaviour. Call it out clearly.
- Never claim something works if you haven't run it. Say what was and wasn't verified.

Tips:
- Work **one task or phase per session**; start a fresh session for unrelated work to keep context focused.
- Ask for a **plan first** on anything touching payments, stock, auth, or migrations, and review it before approving code.
- Use **one git branch per task** and review the diff before merging, especially for money, stock, and security changes.
- Test payment, refund, and webhook flows manually on staging with Razorpay **test** keys before going live.
- Tax (GST) rules and legal policy text need review by a qualified professional. The agent builds the mechanics; it is not the authority.

## 11. Environment variables

See `.env.example` for the authoritative list. Core ones: `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` or `DB_*`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `EMAIL_*`, `DEFAULT_FROM_EMAIL`, `OWNER_NOTIFICATION_EMAIL`, `SITE_URL`.

## 12. Deployment and operations (PythonAnywhere)

- Deployment and backup procedures: `docs/deployment_pythonanywhere.md`, `docs/backup_and_restore.md`.
- Scheduled tasks are plain management commands (`retry_notifications`, `send_abandoned_cart_emails`, and any added later). Each new command must ship with its exact scheduled-task line and recommended frequency in the docs.
- Uploaded media lives on local disk under `media/`. Plan for storage changes (e.g. S3-compatible) to be env-switchable, not hardcoded.
- Production web app is WSGI with `config.settings.production`; HTTPS is forced there.