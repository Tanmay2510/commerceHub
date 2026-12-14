# CommerceHub: deployment notes

The full deployment guide is written in Slice 12. This file records rules that earlier slices already depend on.

## Payments

| Variable | Meaning |
|---|---|
| `PAYMENT_WEBHOOK_SECRET` | Required: the app does not start without it. Use a long random value, different from development. |
| `ENABLE_PAYMENT_SIMULATOR` | `true` on the demo, so evaluators can pay (A24). Off unless set. |
| `RESERVATION_TTL_MINUTES` | Minutes before an unpaid order expires. 30 unless set. |

**Not done yet:** `python manage.py expire_reservations` must run every few minutes, or unpaid orders keep their stock for ever. How the
chosen host can schedule it is checked in Slice 12 (D23).

## Uploaded files (product images)

**Permanent uploads must never sit on a container's own filesystem.** On most hosting platforms that disk is ephemeral: a
redeploy, restart or move starts a fresh container, and every uploaded file is gone. Two replicas would also each see only
their own uploads (D31).

| Environment | Settings | Where uploads go |
|---|---|---|
| Development | `config.settings.dev` | The Docker volume `media`, mounted at `/app/media`. Django serves it at `/media/`. |
| Production | `config.settings.prod` | An S3-compatible bucket, through django-storages. The API returns bucket URLs. |

The database stores only the path (`products/12/<random>.png`), so the code is the same in both. Only the `STORAGES` setting
differs.

Production variables, with placeholders in `.env.example`:

| Variable | Meaning |
|---|---|
| `S3_BUCKET_NAME` | The bucket. Until it is set, the app runs but image uploads fail. They never fall back to local disk. |
| `S3_REGION_NAME` | The region, if the provider has one. |
| `S3_ENDPOINT_URL` | Only for providers other than AWS, such as Cloudflare R2 or MinIO. |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Credentials, read directly by boto3. |

Image URLs are signed and expire after one hour (the django-storages default), so the bucket can stay private.

**Not done yet:** no bucket exists, and an upload to a real one has not been tested. That is part of Slice 12.

## PostgreSQL extension

The migration `catalog/0003` enables `pg_trgm` for product search (D40). It comes with PostgreSQL, and since version 13 the
owner of a database may enable it without being a superuser.

**Not done yet:** check in Slice 12 that the chosen host allows it.

## Security

The reasons are in `docs/security.md`.

| Variable | Meaning |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod`. With `dev` the site would show its errors to everybody. |
| `DJANGO_SECRET_KEY` | Long and random, different from development. It also signs the login tokens. |
| `DJANGO_ALLOWED_HOSTS` | Required: the site's host names, separated by commas. `*` is refused. |
| `CSRF_TRUSTED_ORIGINS` | The site's address with `https://`, for the forms of Django admin. |
| `TRUST_PROXY_SSL_HEADER` | `true` if the proxy in front always sets `X-Forwarded-Proto` itself. Needed behind Nginx, or every page redirects to itself for ever. |
| `SECURE_SSL_REDIRECT` | `true` unless set. |
| `SECURE_HSTS_SECONDS` | 3600 unless set. Raise it to 31536000 once HTTPS works. |
| `NUM_PROXIES` | How many proxies stand in front of the app. 0 unless set. Wrong values break the login limits. |

**Not done yet:** which values `NUM_PROXIES` and `TRUST_PROXY_SSL_HEADER` need on the chosen host is checked in Slice 12.
