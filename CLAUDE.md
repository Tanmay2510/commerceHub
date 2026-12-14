# CommerceHub — rules for Claude Code

SDE-1 take-home: a production-oriented e-commerce backend (Django + DRF + PostgreSQL + Docker, deployed publicly).
Brief: `docs/brief.pdf` · Checklist: `docs/requirements.md` · Plan: `docs/plan.md` · Assumptions: `docs/assumptions.md`

Marks: Python quality 15 · Django/DRF architecture 15 · PostgreSQL & data modelling 15 · business logic & edge cases 15 ·
API security & reliability 10 · Docker & deployment 10 · tests 10 · admin dashboard 5 · docs & walkthrough 5.
A smaller, correct, well-tested system beats a bigger one I cannot explain.

## Who I am
I am a MERN developer, new to Python, Django and PostgreSQL. In a 45–60 minute live round I must explain and modify every line.
- Keep code simple and readable. No clever metaprogramming, no unnecessary abstractions, no extra libraries unless needed.
- Explain Django ideas using Express/Mongoose analogies in your reports.

## Working rules
1. One slice per session. Do only what the slice prompt asks. Never start the next slice and never "improve" earlier slices unasked.
2. Write tests first or alongside. Run the full suite before saying a slice is done. If something fails, fix it or tell me honestly.
   Never skip, xfail, or weaken a test to get green.
3. Never run `git commit`, `git push`, `git reset` or `git checkout .` unless I explicitly ask. Leave changes uncommitted for me to review.
4. If a requirement is ambiguous, ask me. Anything you assume goes into `docs/assumptions.md`.
5. No secrets in the repo. Only `.env.example` with placeholders.
6. Do not invent facts about hosting platforms or third-party APIs. Check current docs or say you could not verify.
7. Record design decisions. `docs/decisions.md` holds the decisions already made (D1, D2, ...). Follow them. If a slice needs a
   non-trivial new choice, or you want to deviate from an existing decision, stop and ask me first, then append an entry
   (Why / Rejected / Trade-off / Say it) using the template at the bottom of that file. Never silently contradict it.
8. `docs/plan.md` has a section "Changes to the slice prompts". Where it differs from a slice prompt, `docs/plan.md` wins.

## Commands (Docker is canonical)
These need `COMPOSE_FILE=docker-compose.dev.yml` in `.env`. Without it, `docker compose` uses the production setup (`docker-compose.yml`).
- Start: `docker compose up --build`
- Tests: `docker compose run --rm web pytest -q`
- Make migrations: `docker compose run --rm web python manage.py makemigrations`
- Migrate: `docker compose run --rm web python manage.py migrate`
- Shell: `docker compose run --rm web python manage.py shell`

## Stack
Python 3.12 · Django 5.2 LTS · Django REST Framework · djangorestframework-simplejwt (with token blacklist) · django-filter ·
drf-spectacular · psycopg 3 · PostgreSQL 16 · gunicorn · whitenoise · django-storages (prod media) · pytest + pytest-django ·
Docker + Docker Compose (services: `web`, `db`, `nginx`).
Frontend: React + Vite + React Router, plain `fetch`, Tailwind CSS. No Redux, no UI component library.

## Layout
- `config/` settings split into `base.py`, `dev.py`, `prod.py` (chosen by `DJANGO_SETTINGS_MODULE`), `urls.py`, `wsgi.py`
- `apps/core` (exceptions, error handler, pagination, permissions, health) · `apps/accounts` · `apps/catalog` · `apps/inventory` ·
  `apps/cart` · `apps/orders` · `apps/payments` · `apps/reports`
- AppConfig names are `apps.<name>`. Each app has `models.py`, `services.py`, `serializers.py`, `views.py`, `urls.py`, `tests/`.
- `frontend/` React app: customer shop plus the `/dashboard` page. It only calls the REST API and holds no business rules.
- `docs/` for brief, plan, assumptions, concurrency, idempotency, payments, indexes, deployment, video script.

## Code conventions
- Views and serializers are thin. Business rules live in `apps/<app>/services.py` as plain, type-hinted functions.
- Services raise `DomainError` subclasses (with `code`, `message`, `http_status`). One exception handler turns them into the error format.
  Never hand-build ad hoc error responses.
- Error format (all errors): `{"error": {"code": "INSUFFICIENT_STOCK", "message": "...", "details": {...}}}`
- Use where natural, they are assessed (do not force them): type hints, a decorator, a context manager, a generator
  (e.g. CSV streaming), comprehensions, dataclasses, `TextChoices`.
- No mutable default arguments. No bare `except:`. No `print`; use `logging`.
- Migrations are committed. Never edit an applied migration; add a new one.

## Data integrity (non-negotiable)
- Money: `DecimalField(max_digits=12, decimal_places=2)` and `Decimal` in Python, never float.
  One helper rounds with `ROUND_HALF_UP`.
- The server owns prices, discounts, tax, shipping and totals. Ignore any client-sent price or total.
- Orders store snapshots: item name, SKU, unit price, address snapshots, coupon snapshot.
  Order history never joins back to the current product price.
- Referenced products and categories are never hard-deleted (`PROTECT` + soft deactivate).
- Stock: `available = on_hand - reserved`.
  Reserve at checkout and hold the reservation through payment. Commit the sale (on_hand and reserved both decrease) when the order is SHIPPED.
  Release on cancellation, payment failure or reservation expiry. Each of these happens exactly once.
- Reserve with a single conditional UPDATE: `filter(on_hand__gte=F("reserved") + qty).update(reserved=F("reserved") + qty)`, then check the
  number of rows updated. Use `transaction.atomic()` for multi-step writes and `select_for_update()` for read-modify-write.
  When touching several rows, lock or update them in ascending id order to avoid deadlocks.
  Across tables the lock order is always Order, then Payment, then inventory rows by ascending product id (D34).
- Database constraints (CheckConstraint, UniqueConstraint, FKs) are the last line of defence, in addition to validation in Python.
- Anything that can arrive twice (checkout, payment initiation, webhook, cancellation) must be idempotent and tested twice.
- Order status changes only through `apps/orders/state_machine.py`. No direct `order.status = ...` anywhere else.

## Security
- Object-level permissions on every endpoint. Customers only reach their own profile, addresses, cart, orders and payments.
  Return 404 for other users' objects.
- Roles: SUPER_ADMIN, ADMIN, CUSTOMER. The client can never set a role.
- Never return stack traces, secrets, password hashes or payment credentials. `DEBUG` is off in production.
- Webhooks: verify an HMAC-SHA256 signature over the raw body with `hmac.compare_digest`.

## Testing
- Tests run on PostgreSQL in an isolated test database, never SQLite, never production data.
- Concurrency tests use `@pytest.mark.django_db(transaction=True)` with threads. Each thread must call `connection.close()` when done.
  Make tests deterministic with `threading.Barrier` or `Event`, not `sleep`.
- Query-count tests use `django_assert_max_num_queries` on list endpoints.
- Every brief scenario (sections 2.3, 2.5, 3.1, 7) gets a named test.

## Git
Conventional commits: `feat(scope):`, `fix(scope):`, `test(scope):`, `refactor(scope):`, `chore:`, `docs:`.
2–4 small, meaningful commits per slice. A commit contains one idea and its tests.

## End-of-slice report (always give this when you finish)
1. What was built (3–6 bullets), and tick the matching lines in `docs/requirements.md`.
2. Files to read, in the order I should read them.
3. How to verify manually (exact `curl` commands).
4. Django/Python concepts used, explained with Express/Mongoose analogies.
5. Five interview questions an assessor could ask about this slice, with short model answers.
6. Suggested commit split (groups of files + conventional commit messages). Do not commit.
7. Anything you assumed or left out.
8. Decisions: which entries in `docs/decisions.md` this slice implemented, and any new entries you appended.
