from .base import *  # noqa: F403

DEBUG = True

# Uploads go to local disk (a Docker volume) and are served by Django itself, see config/urls.py.
MEDIA_ROOT = BASE_DIR / "media"  # noqa: F405
MEDIA_URL = "/media/"
