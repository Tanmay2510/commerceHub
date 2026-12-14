"""Settings shared by every environment. dev.py and prod.py import these and add their own.

Required variables use os.environ["NAME"], so a missing one stops the app at startup.
"""

import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_list(name: str) -> list[str]:
    """Turns "a.com, b.com" into ["a.com", "b.com"]."""
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).lower() == "true"


SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    # For Django admin, which logs in with a session cookie. The API itself accepts only JWTs.
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",  # For the search indexes in apps/catalog/models.py (D40).
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.accounts",
    "apps.catalog",
    "apps.inventory",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# Only Django admin renders HTML.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# The CSS and JavaScript of Django admin. `collectstatic` copies them to STATIC_ROOT when the production image is built.
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["POSTGRES_DB"],
        "USER": os.environ["POSTGRES_USER"],
        "PASSWORD": os.environ["POSTGRES_PASSWORD"],
        "HOST": os.environ["POSTGRES_HOST"],
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "OPTIONS": {
            # "require" for a database that is reached over the internet. "prefer" also accepts one without encryption.
            "sslmode": os.environ.get("POSTGRES_SSLMODE", "prefer"),
            # Seconds. Fail quickly when the database is unreachable instead of hanging the request.
            "connect_timeout": 5,
        },
    }
}

# Must be set before the first migration: every foreign key to a user points at this model.
AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_RESET_TIMEOUT = 60 * 60  # Seconds. A reset token works for one hour.

# Emails are printed to the server log, because no mail provider is connected (A26).
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "CommerceHub <no-reply@commercehub.example>"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
# Timestamps are stored in UTC. This is the calendar for dates people see, such as order numbers (A29).
BUSINESS_TIME_ZONE = "Asia/Kolkata"

# Pricing (A2, A3). Quoted, because Decimal(0.18) would copy the float's error.
TAX_RATE = Decimal("0.18")
SHIPPING_FEE = Decimal("50.00")
FREE_SHIPPING_FROM = Decimal("1000.00")

# Payments. The secret is shared with the payment provider, which signs every webhook with it.
PAYMENT_WEBHOOK_SECRET = os.environ["PAYMENT_WEBHOOK_SECRET"]
if not PAYMENT_WEBHOOK_SECRET:
    raise ImproperlyConfigured("PAYMENT_WEBHOOK_SECRET is empty, so anybody could sign a webhook.")
# Lets customers decide the outcome of their own payment. For demos only (D20, A24).
ENABLE_PAYMENT_SIMULATOR = env_bool("ENABLE_PAYMENT_SIMULATOR", default=False)
# How long an unpaid order keeps its stock (A10). Applied by `manage.py expire_reservations`.
RESERVATION_TTL_MINUTES = int(os.environ.get("RESERVATION_TTL_MINUTES", "30"))

REST_FRAMEWORK = {
    # Reads "Authorization: Bearer <access token>", then loads the user from the database on every request.
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    # Closed by default: a public endpoint has to say so explicitly.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.DefaultPagination",
    "EXCEPTION_HANDLER": "apps.core.error_handler.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "apps.core.schema.TaggedAutoSchema",
    # Requests per IP address. A view opts in with `throttle_scope`. Counted in each process's own memory, see
    # docs/security.md.
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        "register": "20/hour",
        "password_reset": "10/hour",
    },
    # How many proxies of ours stand in front of the app. Each adds the address it saw to X-Forwarded-For. With 0 that header
    # is ignored: otherwise a client could send a new made-up address with every request and never be throttled.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0")),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "CommerceHub API",
    "VERSION": "1.0.0",
    "DESCRIPTION": (
        "Log in with `POST /api/auth/login/`, press **Authorize** and paste the `access` token. It works for 15 minutes.\n\n"
        "Every error looks like this: `{\"error\": {\"code\": \"...\", \"message\": \"...\", \"details\": {}}}`. "
        "Money is sent as text, such as `\"499.00\"`, because JSON numbers may lose cents."
    ),
    "SERVE_INCLUDE_SCHEMA": False,
    # Separate request and response shapes, so a password is never listed as something the API returns.
    "COMPONENT_SPLIT_REQUEST": True,
    # Several models have a field called "status". These are the names of their lists of choices in the document.
    "ENUM_NAME_OVERRIDES": {
        "OrderStatus": "apps.orders.models.OrderStatus",
        "PaymentStatus": "apps.payments.models.PaymentStatus",
        "WebhookOutcome": "apps.payments.models.WebhookResult",
    },
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",  # The default one.
        "apps.core.schema.add_error_response",
    ],
    # The two pages load their JavaScript from a CDN. Fixed versions, so it cannot change without us noticing.
    "SWAGGER_UI_DIST": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0",
    "SWAGGER_UI_FAVICON_HREF": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.36.0/favicon-32x32.png",
    # Not version 3: that is an ES module, but drf-spectacular's page loads a plain script.
    "REDOC_DIST": "https://cdn.jsdelivr.net/npm/redoc@2.5.4",
}

SIMPLE_JWT = {
    # Short, because an access token cannot be blacklisted (D28).
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
}

# Without this, Django prints nothing to the console when DEBUG is off.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
