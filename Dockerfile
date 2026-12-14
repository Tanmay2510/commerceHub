# The Django app. Three stages: "build" installs the packages, "dev" adds the test tools, and "production" (the last one, so the
# default) takes only the finished packages. React has its own image, see frontend/Dockerfile.

FROM python:3.12-slim AS build
RUN python -m venv /venv
ENV PATH=/venv/bin:$PATH
WORKDIR /app
# Copied before the code, so the packages are only reinstalled when this file changes.
COPY requirements.txt .
# The longer timeout and extra retries are for slow connections.
RUN pip install --no-cache-dir --timeout 90 --retries 10 -r requirements.txt


FROM build AS dev
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-dev.txt .
RUN pip install --no-cache-dir --timeout 90 --retries 10 -r requirements-dev.txt
# A new Docker volume copies the owner of the folder it covers, so media/ must already belong to app.
RUN useradd --create-home app && mkdir media && chown app:app media
USER app
# The code is not copied: docker-compose.dev.yml mounts this folder, so changes show up at once.
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]


FROM python:3.12-slim AS production
# Do not write .pyc files; print logs immediately instead of buffering them.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/venv/bin:$PATH \
    DJANGO_SETTINGS_MODULE=config.settings.prod
WORKDIR /app
COPY --from=build /venv /venv
COPY manage.py gunicorn.conf.py ./
COPY config config
COPY apps apps
# Collects the CSS and JavaScript of Django admin into staticfiles/. Loading the settings needs these variables, but nothing here
# uses their values, and they are not kept in the image.
RUN DJANGO_SECRET_KEY=build DJANGO_ALLOWED_HOSTS=build PAYMENT_WEBHOOK_SECRET=build \
    POSTGRES_DB=build POSTGRES_USER=build POSTGRES_PASSWORD=build POSTGRES_HOST=build \
    python manage.py collectstatic --noinput
# Run as a normal user, not root (D32). The code still belongs to root, so the app cannot change it.
RUN useradd --create-home app
USER app
EXPOSE 8000
# Settings are in gunicorn.conf.py. No migrate here: that is a separate step (D29).
CMD ["gunicorn", "config.wsgi:application"]
