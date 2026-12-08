"""
Django settings for Turma — the verified social platform for Boston College students.

Local development defaults live here. Anything secret or environment-specific is read
from environment variables (see .env.example for local development).
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Vercel supplies its own settings. Use an untracked .env for local development.
if os.environ.get("VERCEL") != "1":
    load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-dev-only-key-change-me-before-deploying-turma",
)
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver").split(",")

if os.environ.get("VERCEL") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = not DEBUG
    CSRF_COOKIE_SECURE = not DEBUG

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "core",  # before staticfiles, so core's runserver (applies new migrations first) is the one used
    "django.contrib.staticfiles",
    "accounts",
    "clubs",  # Clubs, memberships, join requests and announcements.
    "events",  # Events, RSVPs and waitlists (see docs/events-backend-handoff.txt).
    "feed",
    "market",  # Marketplace listings and their photos.
    "messaging",
    "analytics",  # Dashboards: yours (/dashboard) and club insights for officers. No models.
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.DemoModesMiddleware",
    "core.middleware.AuthGateMiddleware",
    "events.middleware.StripOldFlyersMiddleware",  # deletes flyers 30 days after events end
]

ROOT_URLCONF = "turma.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.shell",
            ],
            "builtins": ["core.templatetags.turma"],
        },
    },
]

WSGI_APPLICATION = "turma.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}
if database_url := os.environ.get("DATABASE_URL"):
    DATABASES["default"] = dj_database_url.parse(database_url, conn_max_age=0)
    # Managed Postgres URLs can use transaction pooling (for example, Neon).
    DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "/welcome"

AUTH_PASSWORD_VALIDATORS: list[dict[str, str]] = []  # Google sign-in only; no passwords.

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Uploads go to the database when one is configured (production on Vercel, whose disk is
# read-only), and to media/ locally. MEDIA_IN_DB=1 tries the database storage locally.
_media_in_db = bool(os.environ.get("DATABASE_URL")) or os.environ.get("MEDIA_IN_DB") == "1"
STORAGES = {
    "default": {"BACKEND": "core.storage.DatabaseStorage" if _media_in_db
                else "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
TEST_RUNNER = "core.test_runner.TempMediaRunner"  # tests write files to a temp folder, not media/
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30

# --- Turma ---------------------------------------------------------------

# Google sign-in (OAuth 2.0 / OpenID Connect). See docs/google-auth.md.
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")

# Notification emails (spec §8). By default they print to the runserver console. To really send
# them, set EMAIL_HOST (plus EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD) in .env.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")  # base for links in emails
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Turma <notifications@turma.local>")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Shared secret for /internal/cron/notifications (the scheduled email job). Unset = endpoint refuses all.
CRON_SECRET = os.environ.get("CRON_SECRET", "")

# Failed notification emails are logged here (and kept as "failed" EmailLog rows in the admin).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"turma.notifications": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}

# Real clock by default. With DEMO_CLOCK=on, "now" is Fri Oct 17, 2025, 5:30pm ET, advancing in
# real time from server start (spec §3.1). Tests always use the demo clock (core/test_runner.py).
DEMO_CLOCK = os.environ.get("DEMO_CLOCK", "off").strip().lower() in ("on", "1", "true")

# Dotted path to the clubs feature's events.hosting.ClubDirectory implementation: club officers and
# presidents can post events as their club. None = nobody can post events under a club.
EVENTS_CLUB_DIRECTORY = "clubs.event_directory.ClubDirectory"
