# CommerceHub

A production-oriented e-commerce backend with a customer shop and an admin dashboard: Django, Django REST Framework and PostgreSQL, with a
small React frontend that only uses the REST API.

The focus is on what must not go wrong: the last unit is sold once, a double click makes one order, and a repeated payment message changes
nothing.

| | |
|---|---|
| **Live shop** | https://commercehub-orcin.vercel.app |
| **Admin dashboard** | https://commercehub-orcin.vercel.app/dashboard (React) and [/admin/](https://commercehub-orcin.vercel.app/admin/) (Django admin) |
| **API base URL** | `https://commercehub-orcin.vercel.app/api/` |
| **API documentation** | [Swagger](https://commercehub-orcin.vercel.app/api/docs/) · [Redoc](https://commercehub-orcin.vercel.app/api/redoc/) · [OpenAPI file](https://commercehub-orcin.vercel.app/api/schema/) |
| **Health check** | https://commercehub-orcin.vercel.app/health/ |
| **Hosting** | Vercel (free Hobby plan, containers are a beta feature there) |
| **Database** | PostgreSQL 16 at Neon (free plan), stored outside the containers. [Persistence and backups](docs/deployment.md#data-that-must-not-be-lost) |

The first visit after a quiet time is slow, because the free plans start the app and the database on demand. Logins for evaluators are sent
with the submission, not published here.

**Contents:** [Overview](#overview) · [Architecture](#architecture) · [Database](#database) · [Run it locally](#run-it-locally) ·
[Environment variables](#environment-variables) · [Using the API](#using-the-api) · [Tests](#tests) · [Deployment](#deployment) ·
[Engineering decisions](#engineering-decisions) · [Limitations and next steps](#limitations-and-next-steps)

## Overview

**Customers** register, browse and search products, fill a cart, use a coupon, check out, pay (simulated), and follow or cancel their orders.

**Admins** manage products, categories, stock, orders, coupons, payments and refunds, and users. They see totals, sales reports and low
stock, and export orders as CSV. A super admin can also change roles.

### Technology choices

| Choice | Why |
|---|---|
| Python 3.12, Django 5.2 LTS, Django REST Framework | Transactions, migrations, validation and an admin site are built in |
| PostgreSQL 16, and no other datastore | Row locks, conditional updates and constraints give every guarantee the shop needs (D2) |
| JWT (simplejwt) with refresh tokens that can be revoked | Suits several clients, such as a later mobile app (D28) |
| React, Vite, Tailwind CSS | A thin client without business rules, on the same address as the API (D33) |
| Docker Compose, Nginx, Gunicorn, WhiteNoise | The same two images run locally and live (D30, D41) |
| pytest on a real PostgreSQL | SQLite has no row locks, so its tests would prove nothing about concurrency (D4) |

### Main assumptions

The brief leaves some things open. All 88 assumptions are in [docs/assumptions.md](docs/assumptions.md). The most important ones:

- Prices are in INR. Tax is 18% after the discount, shipping is ₹50 and free from ₹1,000.
- Stock is reserved at checkout and leaves the warehouse when the order is **shipped**. An unpaid order expires after 30 minutes.
- `CONFIRMED` means paid. Admins cannot set it by hand. Customers can cancel until the order is being processed, and nobody can after dispatch.
- A failed payment ends the order. The customer starts a new one.
- A payment that arrives after the order was cancelled is refunded. It does not bring the order back.
- **Revenue** is the grand total of orders with a successful payment, without cancelled and refunded orders. Report days are days in India.

## Architecture

```mermaid
flowchart LR
    Browser["Browser<br/>React shop and dashboard"]
    Provider["Payment provider<br/>(simulated)"]
    Scheduler["Scheduler<br/>expire_reservations"]

    subgraph Edge["One address"]
        Proxy["Reverse proxy<br/>Nginx in Docker Compose,<br/>Vercel's router on the live site"]
        Static["Nginx<br/>React files"]
    end

    subgraph Django["Django, run by Gunicorn"]
        Views["Views and serializers<br/>parse, check permissions"]
        Services["services.py<br/>rules, transactions, locks"]
        ORM["Models<br/>constraints"]
    end

    DB[("PostgreSQL")]
    Bucket[("S3-compatible bucket<br/>product images")]

    Browser -->|HTTPS| Proxy
    Provider -->|signed webhook| Proxy
    Proxy -->|everything else| Static
    Proxy -->|/api /admin /static /health| Views
    Views --> Services --> ORM --> DB
    Scheduler --> Services
    Services -->|uploads| Bucket
    Browser -.->|signed image links| Bucket
```

**One request, from top to bottom.** The view parses the request and checks who is asking. It calls a plain Python function in `services.py`,
which holds the rule and the transaction. The database constraints are the last line of defence. If a rule is broken, the service raises
an error class, and one handler turns it into `{"error": {"code", "message", "details"}}`.

| App | Responsible for |
|---|---|
| `apps/core` | Error format, permissions, pagination, idempotency header, health check, API documentation |
| `apps/accounts` | Users, roles, login, addresses, password reset |
| `apps/catalog` | Categories, products, images, search and filters |
| `apps/inventory` | Stock counters and the stock ledger. The only code that changes stock |
| `apps/cart` | Cart, coupons, and all price calculation (`pricing.py`) |
| `apps/orders` | Checkout, and `state_machine.py`, the only code that changes an order's status |
| `apps/payments` | Payments, webhook, refunds, expiry of unpaid orders |
| `apps/reports` | Dashboard numbers and reports |
| `frontend/` | The React app |

### How an order moves

```mermaid
stateDiagram-v2
    [*] --> PENDING: checkout reserves the stock
    PENDING --> CONFIRMED: payment succeeded
    PENDING --> PAYMENT_FAILED: payment failed, stock released
    PENDING --> CANCELLED: customer or expiry, stock released
    CONFIRMED --> PROCESSING: admin
    CONFIRMED --> CANCELLED: refunded, stock released
    PROCESSING --> SHIPPED: admin, stock leaves the warehouse
    PROCESSING --> CANCELLED: admin, refunded, stock released
    SHIPPED --> DELIVERED: admin
    DELIVERED --> REFUNDED: admin
```

## Database

The main columns only. Every table also has an `id`, and the full list of columns is in each app's `models.py`.

**Accounts, catalogue, stock and cart**

```mermaid
erDiagram
    USER ||--o{ ADDRESS : has
    USER ||--o| CART : has
    CART ||--o{ CART_ITEM : contains
    PRODUCT ||--o{ CART_ITEM : "is in"
    CATEGORY |o--o{ CATEGORY : "parent of"
    CATEGORY ||--o{ PRODUCT : contains
    PRODUCT ||--o{ PRODUCT_IMAGE : has
    PRODUCT ||--|| INVENTORY_ITEM : "stock of"
    INVENTORY_ITEM ||--o{ STOCK_MOVEMENT : "ledger of"

    USER {
        string email UK "ignoring case"
        string role "SUPER_ADMIN, ADMIN, CUSTOMER"
        bool is_active
    }
    ADDRESS {
        int user_id FK
        string line1
        bool is_default "at most one per user"
    }
    CART {
        int user_id FK, UK
        int coupon_id FK
    }
    CART_ITEM {
        int cart_id FK
        int product_id FK "once per cart"
        int quantity "at least 1"
    }
    CATEGORY {
        string slug UK
        int parent_id FK "empty for a top category"
        bool is_active
    }
    PRODUCT {
        string sku UK "ignoring case"
        string slug UK
        decimal price "not negative"
        int category_id FK
        bool is_active
    }
    PRODUCT_IMAGE {
        int product_id FK
        string image "path in the bucket"
        int position
    }
    INVENTORY_ITEM {
        int product_id FK, UK
        int on_hand "not negative"
        int reserved "0 to on_hand"
        int low_stock_threshold
    }
    STOCK_MOVEMENT {
        int inventory_item_id FK
        string movement_type "RESERVE, RELEASE, SALE, ADJUSTMENT"
        int on_hand_change
        int reserved_change
        int actor_id FK "empty for the system"
        string reason
        string reference "such as order 12"
    }
```

**Orders, coupons and payments**

```mermaid
erDiagram
    USER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    ORDER ||--|{ ORDER_STATUS_HISTORY : has
    ORDER ||--o{ PAYMENT : "paid by"
    COUPON |o--o{ ORDER : "used by"
    COUPON ||--o{ COUPON_REDEMPTION : "counted by"
    ORDER |o--o| COUPON_REDEMPTION : has

    USER {
        string email UK
    }
    ORDER {
        string order_number UK
        int user_id FK
        string status
        string idempotency_key "unique per user"
        string request_fingerprint
        json shipping_address "a copy"
        json billing_address "a copy"
        decimal grand_total
        string coupon_code "a copy"
    }
    ORDER_ITEM {
        int order_id FK
        int product_id FK
        string product_name "a copy"
        string sku "a copy"
        decimal unit_price "a copy"
        int quantity
    }
    ORDER_STATUS_HISTORY {
        int order_id FK
        string from_status
        string to_status
        int actor_id FK "empty for the system"
        string reason
    }
    PAYMENT {
        int order_id FK
        decimal amount
        string status "one SUCCEEDED, one INITIATED per order"
        string refund_status
        string transaction_ref UK
        string idempotency_key "unique per order"
    }
    COUPON {
        string code UK "ignoring case"
        string discount_type "PERCENT or FIXED"
        decimal value
        datetime valid_from
        datetime valid_to
        int usage_limit
        int times_used
    }
    COUPON_REDEMPTION {
        int coupon_id FK
        int user_id FK
        int order_id FK, UK
    }
    WEBHOOK_EVENT {
        string event_id UK
        json payload
        string result
    }
```

Links that are left out of the drawings to keep them readable: an order item also points to its product, a cart to its coupon, a coupon redemption
to its user, and a stock movement and a status change to the user who made them (empty when the system did it).

`WEBHOOK_EVENT` has no foreign key on purpose: it records what the provider sent, and finds its payment by `transaction_ref`. Products,
categories and everything an order refers to use `PROTECT`, so the database refuses to delete them.

## Run it locally

You need Docker with Compose. Nothing else has to be installed.

```bash
git clone https://github.com/Tanmay2510/commerceHub.git
cd commerceHub
cp .env.example .env
```

In `.env`, replace `DEMO_USER_PASSWORD` and `SUPERADMIN_PASSWORD` with passwords of your own. The commands below refuse weak ones.

**The production setup** (PostgreSQL, one-off migration, Gunicorn, Nginx with the React app, expiry job):

```bash
docker compose up --build -d
docker compose exec web python manage.py seed_demo_data
docker compose exec web python manage.py create_superadmin
```

Open http://localhost:8080. `seed_demo_data` adds 60 products with stock and the accounts `customer@demo.example` and
`admin@demo.example`. Uploading images needs a bucket (see the variables below); everything else works without one.

**For development**, with auto-reload, `DEBUG` and local image uploads:

```bash
docker compose -f docker-compose.dev.yml up --build -d
docker compose -f docker-compose.dev.yml exec web python manage.py migrate
docker compose -f docker-compose.dev.yml exec web python manage.py seed_demo_data
cd frontend && npm install && npm run dev
```

The API is then at http://localhost:8000 and the React app at http://localhost:5173. The two setups have separate databases.

| Task | Command (add `-f docker-compose.dev.yml` for the development setup) |
|---|---|
| Stop, and keep the data | `docker compose down` |
| Stop, and delete the data | `docker compose down -v` |
| Logs | `docker compose logs -f web` |
| Cancel unpaid orders now | `docker compose exec web python manage.py expire_reservations` |
| 5,000 products for speed tests | `docker compose exec web python manage.py seed_products --count 5000` |

## Environment variables

All of them are in [.env.example](.env.example) with a comment. Only placeholders are in the repository.

| Variable | Meaning | Default |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` or `config.settings.prod`. The Compose files set it | |
| `DJANGO_SECRET_KEY` | Signs sessions and login tokens | required |
| `DJANGO_ALLOWED_HOSTS` | Host names of the site, separated by commas | required in production |
| `CSRF_TRUSTED_ORIGINS` | Addresses that may send the forms of Django admin | empty |
| `SECURE_SSL_REDIRECT` | Send visitors from HTTP to HTTPS (production) | `true` |
| `SECURE_HSTS_SECONDS` | How long browsers refuse plain HTTP (production) | `3600` |
| `TRUST_PROXY_SSL_HEADER` | Believe the proxy's `X-Forwarded-Proto` (production) | `false` |
| `NUM_PROXIES` | Proxies in front of Django. The login limits need it | `0` |
| `PORT`, `GUNICORN_WORKERS` | Port and number of processes of Gunicorn | `8000`, `2` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST` | The database | required |
| `POSTGRES_PORT`, `POSTGRES_SSLMODE` | `require` insists on an encrypted connection | `5432`, `prefer` |
| `PAYMENT_WEBHOOK_SECRET` | Signs and checks payment webhooks | required |
| `ENABLE_PAYMENT_SIMULATOR` | Customers may decide the result of their own payment. Demos only | `false` |
| `RESERVATION_TTL_MINUTES` | Minutes before an unpaid order expires | `30` |
| `S3_BUCKET_NAME`, `S3_REGION_NAME`, `S3_ENDPOINT_URL`, `S3_ADDRESSING_STYLE` | The bucket for product images (production) | empty |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Keys for the bucket | empty |
| `SUPERADMIN_EMAIL`, `SUPERADMIN_PASSWORD` | Read by `create_superadmin` | |
| `DEMO_USER_PASSWORD` | Read by `seed_demo_data` and `seed_demo_users` | |

## Using the API

The full documentation with examples is in [Swagger](https://commercehub-orcin.vercel.app/api/docs/). These commands go through one purchase in
the local production setup. Run them in one Bash window (on Windows: Git Bash), in the project folder.

```bash
API=http://localhost:8080/api
JSON="Content-Type: application/json"

# Register, and log in. The access token works for 15 minutes.
curl -X POST $API/auth/register/ -H "$JSON" \
  -d '{"email": "asha@example.com", "password": "a-long-Passphrase-1", "first_name": "Asha"}'
TOKEN=$(curl -s -X POST $API/auth/login/ -H "$JSON" \
  -d '{"email": "asha@example.com", "password": "a-long-Passphrase-1"}' | sed 's/.*"access":"\([^"]*\)".*/\1/')
AUTH="Authorization: Bearer $TOKEN"

# Search, filter and sort products. No login needed.
curl "$API/products/?search=lamp&min_price=100&ordering=-price&page_size=5"

# Add an address, and two units of product 1 to the cart. The answer is the whole cart with all prices.
ADDRESS=$(curl -s -X POST $API/addresses/ -H "$AUTH" -H "$JSON" \
  -d '{"line1": "12 MG Road", "city": "Pune", "state": "Maharashtra", "postal_code": "411001",
       "country": "India", "phone": "+91 98765 43210"}' | sed 's/{"id":\([0-9]*\).*/\1/')
curl -X POST $API/cart/items/ -H "$AUTH" -H "$JSON" -d '{"product_id": 1, "quantity": 2}'
```

**Check out.** Make one key per purchase. Running the same command again returns the same order with 200 instead of 201.

```bash
KEY="checkout-$RANDOM-$RANDOM"
curl -i -X POST $API/checkout/ -H "$AUTH" -H "$JSON" -H "Idempotency-Key: $KEY" \
  -d "{\"shipping_address_id\": $ADDRESS}"
ORDER=$(curl -s $API/orders/ -H "$AUTH" | sed 's/.*"results":\[{"id":\([0-9]*\).*/\1/')
```

**Pay.** The server takes the amount from the order. The payment starts as `INITIATED`, and only the provider's signed message can finish it.

```bash
PAYMENT=$(curl -s -X POST $API/payments/ -H "$AUTH" -H "$JSON" -H "Idempotency-Key: pay-$KEY" \
  -d "{\"order_id\": $ORDER}")
echo "$PAYMENT"
REF=$(echo "$PAYMENT" | sed 's/.*"transaction_ref":"\([^"]*\)".*/\1/')
AMOUNT=$(echo "$PAYMENT" | sed 's/.*"amount":"\([^"]*\)".*/\1/')
```

**The webhook**, as the payment provider would send it. The signature is an HMAC-SHA256 over the exact body. Sending it a second time answers
`duplicate` and changes nothing.

```bash
SECRET=$(grep ^PAYMENT_WEBHOOK_SECRET= .env | cut -d= -f2)
BODY="{\"event_id\": \"evt-$REF\", \"transaction_ref\": \"$REF\", \"outcome\": \"success\", \"amount\": \"$AMOUNT\", \"currency\": \"INR\"}"
SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | sed 's/.* //')
curl -X POST $API/payments/webhook/ -H "$JSON" -H "X-Signature: $SIGNATURE" -d "$BODY"
curl -X POST $API/payments/webhook/ -H "$JSON" -H "X-Signature: $SIGNATURE" -d "$BODY"
```

In the demo, `POST /api/payments/simulate/<transaction_ref>/` with `{"outcome": "success"}` or `"failure"` plays the provider instead.

**Cancel.** The order was paid, so the money goes back and the stock is released. Cancelling again is a 409.

```bash
curl -X POST $API/orders/$ORDER/cancel/ -H "$AUTH" -H "$JSON" -d '{"reason": "Ordered by mistake"}'
```

## Tests

From a clean clone, with only Docker installed:

```bash
cp .env.example .env
docker compose -f docker-compose.dev.yml run --rm web pytest -q
```

This starts PostgreSQL and runs the whole suite in a separate database that is created for the run and deleted afterwards. It takes 10 to 20
minutes on a laptop, because the concurrency tests use real threads and commits, and passwords are hashed for real. For one part only:

```bash
docker compose -f docker-compose.dev.yml run --rm web pytest -q apps/orders/tests/test_checkout_scenarios.py
```

The frontend's API client has its own small tests: `cd frontend && npm install && npm test`.

| What | Where |
|---|---|
| Two buyers and one last unit, duplicate checkouts, a crash halfway through | `apps/orders/tests/test_checkout_scenarios.py` |
| Ten buyers at once, deadlocks, stock against its ledger | `apps/inventory/tests/test_concurrency.py` |
| Every pair of order statuses, cancelling twice | `apps/orders/tests/test_state_machine.py`, `test_cancellation.py` |
| Repeated, late and forged webhooks | `apps/payments/tests/test_webhook.py` |
| Who may call what: every URL and method, for five kinds of callers | `apps/core/tests/test_permission_matrix.py` |
| The product list with 5,000 products | `apps/catalog/tests/test_product_list_performance.py` |

I also removed each safeguard on purpose, to see that a test fails. The results are in [docs/concurrency.md](docs/concurrency.md#checking-the-tests-themselves).

## Deployment

The live site runs the same two images as Docker Compose, for $0: **Vercel** runs the containers, **Neon** has PostgreSQL and the image bucket.
No paid plan or trial is used. The step-by-step guide, the comparison with Render and Railway, and what is not verified are in
[docs/deployment.md](docs/deployment.md).

- **Migrations** are a separate step before the new code goes live, never part of starting a web process. In Compose that is the one-off service
  `migrate`. For the live site it is a step in the workflow `.github/workflows/release.yml`: tests, then migrations, then deploy. Its secrets
  are not set yet, so the first releases were done by hand in the same order.
- **Static files** of Django admin are collected while the image is built and served by WhiteNoise. The React files are served by Nginx.
- **Product images** go to an S3-compatible bucket, never to the container's own disk, which is lost on every deploy.
- **Database:** a named volume in Compose, and Neon's own storage live. Neon's free plan can go back 6 hours, so the guide also explains
  how to make a dump.

## Engineering decisions

The ten most important of the 41 entries in [docs/decisions.md](docs/decisions.md).

**1. Stock is reserved at checkout and sold at shipping** (D10). `available = on_hand - reserved`. The order is safe from the moment it is placed, and
cancelling, a failed payment and expiry all do the same thing: release. *Rejected:* taking the stock at payment, because two buyers could both
reach the payment page for the last unit. *Trade-off:* unpaid orders hold stock until they expire.

**2. One conditional UPDATE instead of read, check, write** (D11). `UPDATE ... SET reserved = reserved + 2 WHERE on_hand >= reserved + 2`, and then
look at the number of changed rows. The check and the change are one statement, so there is no gap between them. *Rejected:* `SERIALIZABLE`
or a version column, which both need retries on a popular product. *Trade-off:* the row stays locked until checkout ends, so checkout has to be short.
More in [docs/concurrency.md](docs/concurrency.md).

**3. Checkout needs an `Idempotency-Key`** (D15, D35). The key is stored on the order and is unique per user. The cart row is locked first, so
the second of two double clicks waits and then finds the first one's order. *Rejected:* disabling the button, which guarantees nothing, and a separate
table for keys, which is more general but more code. *Trade-off:* every client has to make a key. More in [docs/idempotency.md](docs/idempotency.md).

**4. Checkout is one transaction** (D16). Prices, coupon, order, items and reservation are all saved or none are. A crash halfway leaves nothing
behind, and the same key can be used again. *Rejected:* saving step by step and cleaning up after errors. *Trade-off:* no slow work, such
as calling a payment provider, may happen inside it.

**5. One function changes the order status** (D18). The allowed moves are a table, so one test checks all 64 pairs. The stock change, the refund
and the history row are in the same transaction as the new status. *Rejected:* setting the status where it is needed, where one forgotten rule loses
stock. *Trade-off:* every new status effect has to go through this one place.

**6. Only a signed webhook can finish a payment** (D21, D22). The HMAC is checked on the raw body, the unique `event_id` stops repeats, and the locks decide
between two different events. A payment for a cancelled order is marked for refund. *Rejected:* trusting the browser's return to the success page.
*Trade-off:* the order is only confirmed when the message arrives. More in [docs/payments.md](docs/payments.md).

**7. PostgreSQL only: no Redis, no Celery, no queue** (D2). Locks and constraints are in the same place as the data, so they cannot disagree with it.
*Rejected:* Redis locks, a second system that can fail on its own. *Trade-off:* no background workers. Unpaid orders are expired by a command
that a scheduler has to call (D23).

**8. Orders keep copies** (D6). Product name, SKU, price, addresses and coupon code are copied into the order, so later edits never change history.
*Rejected:* reading the current product when showing an old order. *Trade-off:* some data is stored twice, which is the point.

**9. Migrations are a release step** (D29). Several web processes starting at once would otherwise all try to migrate. If a migration fails, the old
version stays live. *Rejected:* migrating in the start command. *Trade-off:* a migration must also work with the old code, which is still running.

**10. The product list is measured, not guessed** (D26, D40). Three queries for any page size, one index per sort order, and trigram indexes for search. The main
query went from 19.6 ms to 0.4 ms with 5,000 products. *Rejected:* cursor pagination for now, because the shop shows page numbers and totals.
*Trade-off:* late pages get slower, about 20 ms for the last one. More in [docs/performance.md](docs/performance.md) and
[docs/indexes.md](docs/indexes.md).

**Security** in short: endpoints are closed unless they say otherwise, other people's orders are a 404, logins are limited, production refuses to start with a wrong
host list, and one test compares the list of endpoints with the list of permissions. More in [docs/security.md](docs/security.md).

## Limitations and next steps

**Known limitations**
- Payments and refunds are simulated. [docs/payments.md](docs/payments.md) describes what a real provider would change.
- Emails, such as password resets, are written to the server log, because no mail provider is connected.
- **On the live site, unpaid orders do not expire yet.** The job exists and is tested, but the workflow that calls it is waiting for its secrets.
- Product images can be uploaded but not edited or deleted, and Vercel refuses uploads over 4.5 MB. The demo products have no pictures.
- Login limits are counted per process, not in one shared place. Django admin's login page has no limit.
- The refresh token is in the browser's `localStorage`, which a script injection could read.
- Search finds exact pieces of text. It does not correct typing mistakes or rank results.
- Refunds are always for the whole order. Neon's free plan keeps only 6 hours of history.

**What I would change for many more users**
- Run the expiry as delayed jobs on a queue, one per order, instead of a command that looks for old orders.
- Use cursor pagination for long lists, and stop counting all rows on every page. At 100,000 products the count alone took 147 ms.
- Answer webhooks at once and process them on a queue.
- Calculate reports ahead of time, or on a read replica.
- Split the counter of a very popular product over several rows, because one row can only be changed by one transaction at a time.
- Share the login limits in Redis.

## Documents

[Decisions](docs/decisions.md) · [Assumptions](docs/assumptions.md) · [Concurrency](docs/concurrency.md) · [Idempotency](docs/idempotency.md) ·
[Payments](docs/payments.md) · [Security](docs/security.md) · [Performance](docs/performance.md) · [Indexes](docs/indexes.md) ·
[Deployment](docs/deployment.md) · [Requirements checklist](docs/requirements.md)
