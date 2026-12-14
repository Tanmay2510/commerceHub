"""Production settings. Every variable is explained in docs/deployment.md."""

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, env_bool, env_list

DEBUG = False  # Written here and never read from the environment, so no variable can turn it on.

if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must list the real host names of the site.")

# --- HTTPS ---

# The host or Nginx handles HTTPS and forwards plain HTTP. It says in this header how the visitor really connected.
# Only turn this on behind a proxy that always sets the header itself. Otherwise anybody could claim to be using HTTPS.
if env_bool("TRUST_PROXY_SSL_HEADER", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^health/$"]  # The host checks it from inside, over plain HTTP.

# HSTS: browsers refuse plain HTTP for this many seconds, and nobody can undo that for them. So it starts at one hour.
# Raise it to a year (31536000) when HTTPS has proved to work.
SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600"))

# --- Cookies. Only Django admin uses them: the API reads the Authorization header. ---

SESSION_COOKIE_SECURE = True  # Only sent over HTTPS.
CSRF_COOKIE_SECURE = True
# Where the forms of Django admin may be sent from, with the scheme: https://shop.example.com
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Uploads go to S3-compatible storage, because the container's own disk is lost on every deploy (D31).
# boto3 reads AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY from the environment by itself.
# There is no bucket yet, so a missing name does not stop the app: only image uploads fail until it is set.
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": os.environ.get("S3_BUCKET_NAME") or None,
            "region_name": os.environ.get("S3_REGION_NAME") or None,
            # Only for providers other than AWS, such as Cloudflare R2 or MinIO.
            "endpoint_url": os.environ.get("S3_ENDPOINT_URL") or None,
            # Image links are signed. Newer AWS regions and some other providers reject the old default, version 2.
            "signature_version": "s3v4",
        },
    },
    # Setting STORAGES replaces Django's whole default, so this entry has to be repeated.
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
