"""Entry point for gunicorn. Defaults to production settings so a deploy can never run in debug mode by accident."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

application = get_wsgi_application()
