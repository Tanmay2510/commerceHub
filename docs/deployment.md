# CommerceHub: deployment

Everything runs in two Docker images: Django (`Dockerfile`) and Nginx with the React app (`frontend/Dockerfile`).

| | Docker Compose (`docker-compose.yml`) | Live demo |
|---|---|---|
| Where | Any machine with Docker | Vercel, Neon and GitHub Actions (D41) |
| Sends `/api`, `/admin`, `/static`, `/health` to Django | Nginx (`nginx/django.conf`) | Vercel's router (`vercel.json`) |
| Serves React | Nginx | The same Nginx image |
| HTTPS | Not included. Put it in front of port 8080 | Vercel |
| PostgreSQL | Container `db` with a named volume | Neon |
| Migrations | One-off service `migrate` | A step in the `Release` workflow |
| Expired orders | Service `scheduler`, every 5 minutes | Workflow `Expire reservations`, every 30 minutes |
| Product images | Any S3-compatible bucket | Neon Object Storage |

**Live since 14 December 2026:** https://commercehub-orcin.vercel.app (API documentation: `/api/docs/`, health check: `/health/`). What was
checked there, and what was not, is listed at the end.

## Docker Compose

```
cp .env.example .env
docker compose up --build
```
Open http://localhost:8080. The order of starting is fixed: `db` is healthy, `migrate` succeeds, `web` is healthy, then `nginx`. If a
migration fails, `web` does not start.

Demo data and the first super admin (set `DEMO_USER_PASSWORD` and `SUPERADMIN_PASSWORD` in `.env` first, then `docker compose up -d`):
```
docker compose exec web python manage.py seed_demo_data
docker compose exec web python manage.py create_superadmin
```

Development and tests use the other file:
```
docker compose -f docker-compose.dev.yml up --build
docker compose -f docker-compose.dev.yml run --rm web pytest -q
```

Good to know:
- The two setups have different project names, so they never share a database.
- The cookies of Django admin are only sent over HTTPS. Chrome and Firefox make an exception for `localhost`; Safari may not.
- Before using this on a real server, change every `replace-me`. The repository is public, so with the example `DJANGO_SECRET_KEY` anybody
  could make a valid admin token.

## Why Vercel, Neon and GitHub Actions

I compared the current documentation on 14 December 2026. The goal was to use free plans wherever possible.

| Needed | Vercel Hobby (free) | Render free | Railway |
|---|---|---|---|
| Run a Dockerfile | Yes, **in beta** | Yes | Yes |
| When nobody visits | Stops after 5 minutes | Stops after 15 minutes, about 1 minute to wake | Hobby ($5 a month): always on |
| Nginx and Django on one address | Router in front of both | Free services cannot receive private traffic | Private network |
| PostgreSQL | No, use another provider | Deleted about 30 days later, no backups | Yes, backups must be switched on |
| Migration before the release | **No** | **No** (paid only) | Yes, pre-deploy command |
| Job every few minutes | **No**, once a day | **No** (from $1 a month) | Yes, but not on its free plan |
| Permanent files | Vercel Blob (not through our S3 code) | No | S3-compatible bucket |

**What the free plans cannot do, and what replaces it:**

1. **No release step for migrations.** The `Release` workflow in GitHub Actions runs the tests, then the migrations, then the deploy. Vercel's
   automatic deploys are switched off in `vercel.json`, so nothing can skip the migration.
2. **No frequent jobs.** A second workflow runs `expire_reservations` every 30 minutes. GitHub may start it late or skip a run when it is
   busy. An unpaid order then holds its stock a little longer, which is safe.
3. **No database and no disk.** Neon has both on its free plan: PostgreSQL 1 GB with `pg_trgm`, and 5 GB of S3-compatible storage.

**The cost is $0.** None of the three needs a paid plan or a trial for this demo. If a monthly limit is reached, the service
pauses instead of charging. The limits that matter: Vercel 4 hours of active CPU, Neon 100 compute hours and 1 GB per project.

**Limits to mention in the review:** running containers on Vercel is a beta feature. The first visit after a quiet time is slow, because Django and
the database both have to start. Uploads over 4.5 MB are refused by Vercel, although our own limit is 5 MB. The safest paid
alternative is Railway Hobby: one account with everything, and the same two images.

## First deployment, step by step

You need the repository on GitHub, and Node.js and Docker on your computer.

### 1. Neon: database and bucket
1. Create a project at https://neon.com. Choose **PostgreSQL 16** and **AWS Asia Pacific (Singapore)**. The region cannot be changed later, and not
   every region has Object Storage. Vercel is set to Singapore too (`sin1` in `vercel.json`), so the two are close together.
2. Open **Connect**, switch **Connection pooling off**, and note the host, database, user and password. The host name must not contain `-pooler`:
   migrations need a direct connection, and the CSV export keeps a cursor open.
3. Create a private bucket and a credential with `storage:read` and `storage:write`, as described in
   https://neon.com/docs/storage/get-started. Note the bucket name, region, endpoint, access key and secret. The secret is shown only once.

### 2. Vercel: the project
1. Create a free account at https://vercel.com.
2. In the repository folder, run `npx vercel login` and then `npx vercel link`. Create a new project. This writes `.vercel/project.json`
   with the `orgId` and `projectId` needed in step 3. The folder is ignored by Git.
3. Under **Settings > Environment Variables**, add the variables from the table below for **Production**, and mark the secrets as sensitive.
4. Make an access token under **Account Settings > Tokens**.

| Variable | Value |
|---|---|
| `PORT` | `8080`. Vercel uses port 80 unless this is set, and both containers read it. |
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod` |
| `DJANGO_SECRET_KEY` | New and random, see below. It also signs the login tokens. |
| `DJANGO_ALLOWED_HOSTS` | The site's host name, such as `commercehub-xyz.vercel.app` |
| `CSRF_TRUSTED_ORIGINS` | The same with `https://` in front, for the forms of Django admin |
| `SECURE_SSL_REDIRECT` | `true` |
| `SECURE_HSTS_SECONDS` | `3600`. Raise it to `31536000` when everything works. |
| `TRUST_PROXY_SSL_HEADER` | `true`. Without it every page redirects to itself for ever. |
| `NUM_PROXIES` | `1`. Vercel replaces `X-Forwarded-For`, so visitors cannot fake it. |
| `GUNICORN_WORKERS` | `1`. Vercel starts more containers when it is busy. |
| `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | From Neon, the direct connection |
| `POSTGRES_PORT` | `5432` |
| `POSTGRES_SSLMODE` | `require` |
| `PAYMENT_WEBHOOK_SECRET` | New and random. The app does not start without it. |
| `ENABLE_PAYMENT_SIMULATOR` | `true`, so evaluators can pay (A24). Off unless set. |
| `RESERVATION_TTL_MINUTES` | `30` |
| `S3_BUCKET_NAME`, `S3_REGION_NAME`, `S3_ENDPOINT_URL` | From Neon |
| `S3_ADDRESSING_STYLE` | `path` (Neon reports `force_path_style: true`) |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | The Neon storage credential. Not under the usual `AWS_` names: on Vercel those did not reach the container. |

A random value, run twice for the two secrets:
```
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

### 3. GitHub: secrets for the workflows
Under **Settings > Secrets and variables > Actions**:
- **Secrets:** `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`.
- **Variable** (the other tab): `SITE_URL`, such as `https://commercehub-xyz.vercel.app`, without a slash at the end. It also switches the expiry
  job on.

### 4. Release
**Actions > Release > Run workflow.** It runs the tests, migrates, deploys, and then checks that `/health/` is answered by Django and the first page
by React. Do the same for every later release.

If the real host name is not the one you expected, correct `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `SITE_URL`, and release
again. Vercel uses changed variables only in a new deployment.

### 5. Demo data and accounts
Vercel has no shell in the running container, so run these once from your own computer, against the live database. Create the file
`.env.production` (ignored by Git) with the values from step 2, and add `SUPERADMIN_EMAIL`, `SUPERADMIN_PASSWORD` and `DEMO_USER_PASSWORD`.
Choose new, strong passwords.
```
docker build -t commercehub-django .
docker run --rm --env-file .env.production commercehub-django python manage.py seed_demo_data
docker run --rm --env-file .env.production commercehub-django python manage.py create_superadmin
```
Send the passwords to the evaluators privately. They do not belong in the README. Delete `.env.production` afterwards.

### 6. Check
- `/health/` shows `{"status":"ok","database":"ok"}`. This is the health check address: it also asks the database.
- `/api/docs/` opens, a customer can buy and pay, and an admin can upload an image that then shows in the shop.
- `/admin/` accepts the login of an admin.
- **Actions > Expire reservations > Run workflow** succeeds.

## What the platform does instead of Nginx

In Docker Compose, Nginx is the only way in. It serves React, passes the other addresses to Django, sets the proxy headers and limits the upload
size. On Vercel these jobs are split:

| Job | Who does it on Vercel |
|---|---|
| HTTPS certificates, redirect from HTTP | Vercel's edge |
| Deciding between Django and React | Vercel's router, with the rules in `vercel.json` |
| `X-Forwarded-For`, `X-Forwarded-Proto` | Vercel's edge |
| Upload limit | Vercel, 4.5 MB |
| Starting more containers, protection against floods | Vercel |
| Serving the React files, compression, caching headers, unknown page gives `index.html` | Our Nginx image, as in Compose |

## Migrations (D29)

Migrations never run when a web container starts. With several containers, all of them would try at once, and a failed one would be live already.

- **The old code is live while the migration runs,** and stays live if it fails. So a migration must fit both versions: add a column in one
  release, and remove the old one in a later release.
- **Going back:** in Vercel, promote the previous deployment. The database is not changed back, which is the second reason for the rule above.
- **Without GitHub Actions:** run `docker run --rm --env-file .env.production commercehub-django python manage.py migrate`, and if it
  succeeds `npx vercel deploy --prod`. From your own computer the tool uploads the folder and **does not skip `.env` files that
  Git ignores**. `.vercelignore` excludes them; check with `npx vercel deploy --prod --dry` after changing it.

## Data that must not be lost

**Database.** In Compose it is in the named volume `postgres_data`. It survives `docker compose down` and new images, but not
`docker compose down -v`. Neon stores it outside the containers.

**Backups are limited on the free plan:** Neon can go back 6 hours, and keeps one manual snapshot. So before each release that
changes tables, make a copy yourself and keep it somewhere else. This works for both setups:
```
docker run --rm -e PGPASSWORD -e PGSSLMODE=require postgres:16 pg_dump -h HOST -U USER -d DATABASE -Fc > backup.dump
```
In Windows PowerShell 5, `>` damages binary files, so run it in Git Bash. `pg_restore --clean --if-exists` puts it back. I tried it on 14 December 2026:
a dump of the live database restored completely into an empty PostgreSQL 16. For a real shop I would
use a paid plan with a longer history, plus an automatic daily dump to another provider, and practise the restore.

**Product images.** Permanent uploads must never sit on a container's own filesystem: a redeploy, restart or move starts a fresh container, and every
file is gone. Two containers would also each see only their own files (D31).

| Environment | Where uploads go |
|---|---|
| Development | The Docker volume `media`. Django serves it at `/media/`. |
| Production | An S3-compatible bucket through django-storages. The database stores only the path, and the API returns signed links that expire after one hour, so the bucket stays private. |

Until `S3_BUCKET_NAME` is set, the production setup works except for uploading images, which gives a 500. Uploads never fall back to local disk.
Do not remove the variable once there are images, or the product list fails too.

**Static files** (the CSS and JavaScript of Django admin) are collected while the image is built and served by WhiteNoise from inside Django. They
belong to the code, so they need no storage.

## What was checked on the live site

On 14 December 2026, after the first release (migrated and deployed from a computer, see "Without GitHub Actions"):
- `/health/` reports the database, React and Django answer on one address, and plain HTTP is redirected to HTTPS.
- All migrations ran on Neon, including the `pg_trgm` extension.
- With the demo accounts: log in, add to the cart, check out twice with the same key (one order), pay, and see the order CONFIRMED. The admin
  dashboard and the CSV export work, and a customer gets a 403 there.
- An admin uploaded a product image to Neon Object Storage, and it opens through its signed link.
- The eleventh wrong login in a minute is refused, also with made-up `X-Forwarded-For` addresses.
- A warm request for the product list takes about 0.2 seconds from India.

**Not checked yet:**
- The two GitHub workflows. Their secrets are not set, so the expiry job is off and unpaid orders keep their stock.
- How long the first visit takes after a quiet time.
- What Vercel charges for storing images on the free plan. Its price list says $0.10 per GB and names no free amount.

Sources, read on 14 December 2026: Vercel [containers](https://vercel.com/docs/functions/runtimes/container),
[services](https://vercel.com/docs/services), [limits](https://vercel.com/docs/functions/limitations), [Hobby plan](https://vercel.com/docs/plans/hobby) and
[cron jobs](https://vercel.com/docs/cron-jobs/usage-and-pricing); Neon [plans](https://neon.com/docs/introduction/plans) and
[storage](https://neon.com/docs/storage/get-started); Render [free plan](https://render.com/docs/free) and
[deploys](https://render.com/docs/deploys); Railway [free plan](https://docs.railway.com/pricing/free-plan) and [plans](https://docs.railway.com/pricing/plans).
