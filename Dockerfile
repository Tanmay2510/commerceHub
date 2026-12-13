FROM python:3.12-slim

# Do not write .pyc files; print logs immediately instead of buffering them.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Copied before the code, so dependencies are only reinstalled when this file changes.
COPY requirements.txt .
# The cache mount keeps finished downloads between builds and is not part of the image.
# The longer timeout and extra retries are for slow connections.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 90 --retries 10 -r requirements.txt

COPY . .

# Run as a normal user, not root (D32).
# A new Docker volume copies the owner of the folder it covers, so media/ must already belong to app.
RUN useradd --create-home app && mkdir -p media && chown app:app media
USER app

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
