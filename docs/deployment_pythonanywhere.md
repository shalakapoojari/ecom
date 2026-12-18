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

## 3. Migrations, Static Files & Owner Account
```bash
mkdir -p logs media staticfiles
python manage.py migrate --settings=config.settings.production
python manage.py collectstatic --noinput --settings=config.settings.production
python manage.py createsuperuser --settings=config.settings.production
```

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

## 6. Razorpay Webhook
In the Razorpay Dashboard -> Webhooks:
- URL: `https://<yourdomain.com>/payments/razorpay/webhook/`
- Secret: must match `RAZORPAY_WEBHOOK_SECRET` in `.env`
- Events: `payment.captured`, `order.paid`, `payment.failed`
