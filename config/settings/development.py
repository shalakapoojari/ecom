"""Development settings for Shivani Arts."""

from .base import *  # noqa: F401, F403
import importlib.util
import sys

DEBUG = True

if not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

if env("DATABASE_URL", default=""):
    DATABASES = {"default": env.db("DATABASE_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

TESTING = "test" in sys.argv
if not TESTING and importlib.util.find_spec("debug_toolbar"):
    INSTALLED_APPS += ["debug_toolbar"]
    MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware", *MIDDLEWARE]
    INTERNAL_IPS = ["127.0.0.1"]

if not TESTING and importlib.util.find_spec("django_nplus1"):
    INSTALLED_APPS += ["django_nplus1"]
    MIDDLEWARE = [*MIDDLEWARE, "django_nplus1.NPlus1Middleware"]
