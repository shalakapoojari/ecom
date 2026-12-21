# Shivani Arts

Django storefront for women's handbags, accessories, and handcrafted fashion. Production uses MySQL, Razorpay, and PythonAnywhere; development defaults to SQLite. Templates use plain CSS and vanilla JavaScript.

## Local setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

Set a development `SECRET_KEY` in `.env`. Razorpay credentials must be test keys in development. Run tests with `python manage.py test`; see [PythonAnywhere deployment](docs/deployment_pythonanywhere.md) for production setup and scheduled tasks.
