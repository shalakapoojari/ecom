# Deploying Shivani Arts on PythonAnywhere (Paid Hosting)

## 1. Clone & Virtual Environment
```bash
git clone https://github.com/<your-org>/ShivaniArts.git ~/ShivaniArts
cd ~/ShivaniArts
python3.12 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

## 2. Configure MySQL Database
1. In the PythonAnywhere **Databases** tab, set a MySQL password and create a database named `<username>$shivaniarts`.
2. Copy `.env.example` to `.env` and fill in production values:
   - `DJANGO_SETTINGS_MODULE=config.settings.production`
   - `SECRET_KEY=<strong-50+-char-random-string>`
   - `DEBUG=False`
   - `ALLOWED_HOSTS=<yourdomain.com>,www.<yourdomain.com>`
   - `CSRF_TRUSTED_ORIGINS=https://<yourdomain.com>,https://www.<yourdomain.com>`
   - `DB_NAME=<username>$shivaniarts`
   - `DB_USER=<username>`
   - `DB_PASSWORD=<mysql-password>`
   - `DB_HOST=<username>.mysql.pythonanywhere-services.com`
   - `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
   - `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` + SMTP credentials.
  - Or choose `EMAIL_PROVIDER=ses|brevo|resend|mailgun`; set `EMAIL_API_KEY` for Brevo/Resend/Mailgun and `EMAIL_PROVIDER_DOMAIN` for Mailgun. Amazon SES uses `EMAIL_PROVIDER_REGION` plus a PythonAnywhere IAM role or `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`. `django-anymail[amazon-ses]==15.3` is pinned in requirements and provides one provider switch over Django's mail API.
  - Set `ANYMAIL_WEBHOOK_SECRET` to two independently generated random strings separated by `:`. Configure your ESP tracking webhook to `https://<yourdomain.com>/anymail/<provider>/tracking/` using that Basic Auth secret. Anymail tracking events for hard bounces/rejections/complaints automatically disable marketing opt-in and flag the address; order, OTP, and password emails remain transactional.
- `django-anymail[amazon-ses]==15.3` provides the maintained provider adapters and authenticated delivery tracking; `sentry-sdk==3.1.0` enables optional error reporting when `SENTRY_DSN` is set. Both are pinned Python packages; Sentry is inactive without a DSN.

## 3. Migrations, Static Files & Owner Account
```bash
mkdir -p logs media staticfiles
python manage.py migrate --settings=config.settings.production
python manage.py collectstatic --noinput --settings=config.settings.production
python manage.py createsuperuser --settings=config.settings.production
```

Production static files use `ManifestStaticFilesStorage`; always run `collectstatic` after changing CSS or templates that reference static files. The shared file cache uses `CACHE_BACKEND` and `CACHE_LOCATION` from `.env`; set `CACHE_LOCATION` to a writable persistent directory such as `/home/<username>/.cache/shivaniarts` and create it before starting the web app. Do not point it into a temporary directory.

The session backend is `cached_db`: it needs the database table and uses the configured cache as a performance layer. Schedule Django's session cleanup weekly (see below). Product uploads create WebP derivatives; existing images can be converted once after deployment:
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py backfill_product_images --settings=config.settings.production
```

## Local MySQL parity

SQLite remains the default for quick development. To verify row locking and MySQL full-text search locally, start the dev-only service with `docker compose -f docker-compose.dev.yml up -d`, then set `DATABASE_URL=mysql://shivaniarts:shivaniarts@127.0.0.1:3306/shivaniarts` in your local `.env`. Run migrations and the suite with `python manage.py migrate` and `python manage.py test`. Docker is only for local development; production remains PythonAnywhere MySQL.

Optional development diagnostics are pinned separately: install them with `pip install -r requirements-dev.txt`. Django Debug Toolbar and `django-nplus1` are auto-enabled only in development when installed, and both are disabled during tests. They are not production dependencies.

## 4. PythonAnywhere Web Tab Configuration
- **Source code**: `/home/<username>/ShivaniArts`
- **Virtualenv**: `/home/<username>/ShivaniArts/venv`
- **WSGI file** (`/var/www/<domain>_wsgi.py`):
  ```python
  import os
  import sys

  path = "/home/<username>/ShivaniArts"
  if path not in sys.path:
      sys.path.insert(0, path)

  os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.production"

  from django.core.wsgi import get_wsgi_application
  application = get_wsgi_application()
  ```
- **Static Files Mappings**:
  - `/static/` -> `/home/<username>/ShivaniArts/staticfiles`
  - `/media/` -> `/home/<username>/ShivaniArts/media`
- **HTTPS**: Enable **Force HTTPS** in the PythonAnywhere Web tab.

## 5. Scheduled Tasks (PythonAnywhere Tasks Tab)
Add an hourly task to retry any transiently failed transactional emails:
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py retry_notifications --settings=config.settings.production
```

Run unpaid-order expiry daily (set the cutoff with `UNPAID_ORDER_EXPIRY_HOURS`, default 24):
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py expire_unpaid_orders --settings=config.settings.production
```

Add these scheduled tasks. PythonAnywhere tasks run at the selected frequency; each line below is the command field verbatim.

- Every 5 minutes, drain due notifications:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py send_pending_notifications --batch-size 100 --settings=config.settings.production`
- Hourly retry worker safety pass:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py retry_notifications --settings=config.settings.production`
- Every 5 minutes, release expired stock holds:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py release_expired_reservations --settings=config.settings.production`
- Every 15 minutes, reconcile stale Razorpay attempts:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py reconcile_payments --minutes 15 --batch-size 100 --settings=config.settings.production`
- Hourly, enqueue abandoned-cart reminders after two hours:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py send_abandoned_cart_emails --hours 2 --settings=config.settings.production`
- Weekly, purge stale operational records (review a dry run first):
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py purge_stale_data --settings=config.settings.production`
- Daily at 01:00 Asia/Kolkata, email yesterday's sales report:
  `/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py daily_report --settings=config.settings.production`

Clear expired Django sessions weekly:
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py clearsessions --settings=config.settings.production
```

Before enabling the purge task the first time, run this dry-run command manually and inspect counts:
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py purge_stale_data --dry-run --settings=config.settings.production
```

## 6. Razorpay Webhook
In the Razorpay Dashboard -> Webhooks:
- URL: `https://<yourdomain.com>/payments/razorpay/webhook/`
- Secret: must match `RAZORPAY_WEBHOOK_SECRET` in `.env`
- Events: `payment.captured`, `order.paid`, `payment.failed`, `refund.processed`, `refund.failed`

## 7. Email deliverability

Use the DNS values generated by the selected ESP for the sending domain. Publish its SPF include (merge it with any existing SPF record; keep exactly one SPF TXT record), enable DKIM using the ESP's provided CNAME/TXT selectors, then publish a DMARC TXT policy at `_dmarc.<domain>` starting with `p=none` and a monitored `rua` mailbox. Review aggregate reports and delivery logs before tightening to `quarantine`/`reject`. Verify SPF, DKIM, and DMARC pass on a delivered test message before enabling marketing sends. Set the ESP tracking URL to `/anymail/<provider>/tracking/` and use the same `ANYMAIL_WEBHOOK_SECRET` configured in `.env`.

## Staging and production workflow

Deploy each release to a staging web app and staging database first. Apply migrations on a copy of production-shaped data, run the MySQL test workflow and production deploy checks, use Razorpay test credentials, exercise email webhooks, and complete the refund/stuck-order QA checklist. Production uses its own `.env`, Razorpay live credentials, email-provider keys, webhook secrets, private media, and database; never copy those secrets into CI or staging. Promote the reviewed commit, apply migrations, collect static files, smoke-test `/healthz`, then monitor request-ID JSON logs and owner alerts.

## Logs and slow MySQL queries

Production writes JSON lines containing UTC timestamp, level, logger, message, and `request_id`; responses return the same value in `X-Request-ID`. Use that ID to correlate dashboard/payment requests with app logs, without logging OTPs, access tokens, Razorpay signatures, or card data. For a slow query, capture its SQL shape from staging, run `EXPLAIN` against the PythonAnywhere MySQL database, check the relevant composite indexes, and add a regression query-count test. PythonAnywhere account-level MySQL users may not have permission to enable server-wide slow-query logging; request that setting from the database host if needed rather than changing production server variables yourself.

### Tax and policy configuration
Configure each product's HSN and GST rate (or set a category fallback) and set the seller state in Site Settings. Existing prices remain gross/inclusive; the order stores the tax split at checkout. Have a qualified tax professional verify HSN codes, rates, place-of-supply treatment, and invoice requirements before using these values for filings. Review the seeded policy drafts and replace business-specific placeholders before publishing.

## Owner supplied launch assets and review

- Supply one hero model photograph, three collection banners, one promotion image, and five Instagram strip images. Use images the business owns or has licensed; the codebase uses CSS placeholders when optional slots are empty.
- Confirm the SA logo and favicon, image alt text, social profile URLs, business contact details, GST registration details, shipping charges, and Razorpay test-to-live configuration.
- Mark and obtain professional review of privacy, terms, shipping, returns/refunds, grievance, GST, HSN, and tax treatment before launch. Seeded policy copy is placeholder text.
- Complete the test-mode checklist: guest and account checkout, coupon, failed payment, paid cancellation/refund, refund webhooks, order tracking, and mobile accessibility.

Product image derivatives can be backfilled after deployment. Run monthly or after a bulk image import:
```bash
/home/<username>/ShivaniArts/venv/bin/python /home/<username>/ShivaniArts/manage.py backfill_product_images --settings=config.settings.production
```
