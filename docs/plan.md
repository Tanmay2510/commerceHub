# CommerceHub: plan

Read with `docs/decisions.md` (why) and `docs/assumptions.md` (interpretations). Due Monday 14 December 2026.

## Data model

All models have `id`. Money is `Decimal(12, 2)`. Timestamps are stored in UTC.

### accounts
| Model | Fields | Constraints and indexes |
|---|---|---|
| User | email, password, first_name, last_name, role, is_active, created_at, updated_at | unique lower(email); role in the three choices |
| Address | user FK CASCADE, label, line1, line2, city, state, postal_code, country, phone, is_default | one default per user (partial unique) |

### catalog
| Model | Fields | Constraints and indexes |
|---|---|---|
| Category | name, slug, parent FK self PROTECT (nullable), is_active | unique slug; parent != self; depth 2 checked in the service |
| Product | name, slug, sku, description, price, category FK PROTECT, is_active, created_at, updated_at | unique lower(sku); unique slug; price >= 0; list indexes chosen in S10 |
| ProductImage | product FK CASCADE, image, alt_text, position | index (product, position) |

### inventory
| Model | Fields | Constraints and indexes |
|---|---|---|
| InventoryItem | product 1-1 PROTECT, on_hand, reserved, low_stock_threshold | on_hand >= 0; reserved >= 0; reserved <= on_hand |
| StockMovement | inventory_item FK PROTECT, movement_type, on_hand_change, reserved_change, actor FK PROTECT (nullable), reason, reference, created_at | append-only; index (inventory_item, created_at); partial unique (inventory_item, movement_type, reference) for RESERVE, RELEASE, SALE |

### cart
| Model | Fields | Constraints and indexes |
|---|---|---|
| Cart | user, coupon FK SET_NULL (nullable), updated_at | unique user. One cart per user, emptied and reused, so checkout always has a row to lock |
| CartItem | cart FK CASCADE, product FK PROTECT, quantity | unique (cart, product); quantity >= 1. No prices stored |
| Coupon | code, discount_type, value, max_discount, min_order_value, valid_from, valid_to, usage_limit, per_user_limit, is_active, times_used | unique lower(code); value > 0; percent <= 100; valid_from < valid_to |
| CouponRedemption | coupon FK PROTECT, user FK PROTECT, order FK PROTECT (nullable), created_at | unique order; index (coupon, user) |

### orders
| Model | Fields | Constraints and indexes |
|---|---|---|
| Order | user FK PROTECT, order_number, status, idempotency_key, request_fingerprint, shipping_address JSON, billing_address JSON, subtotal, discount_total, tax_total, shipping_total, grand_total, coupon_code, coupon FK SET_NULL, created_at, updated_at | unique order_number; unique (user, idempotency_key); totals >= 0; index (user, created_at), (status, created_at) |
| OrderItem | order FK PROTECT, product FK PROTECT, product_name, sku, unit_price, quantity, line_total | quantity > 0; unit_price >= 0 |
| OrderStatusHistory | order FK PROTECT, from_status (nullable), to_status, actor FK PROTECT (nullable), reason, created_at | append-only; index (order, created_at) |

### payments
| Model | Fields | Constraints and indexes |
|---|---|---|
| Payment | order FK PROTECT, amount, currency, status, refund_status, refunded_amount, provider, transaction_ref, idempotency_key, failure_reason, created_at, updated_at | unique transaction_ref; unique (order, idempotency_key); one SUCCEEDED per order; one INITIATED per order (both partial unique) |
| WebhookEvent | event_id, payload JSON, received_at, processed_at, result | unique event_id |

## Order transitions

| From | To | Who | Stock effect |
|---|---|---|---|
| (new) | PENDING | customer checkout | reserve |
| PENDING | CONFIRMED | payment success | none, still reserved |
| PENDING | PAYMENT_FAILED | payment failure | release |
| PENDING | CANCELLED | customer, admin, expiry | release |
| CONFIRMED | PROCESSING | admin | none |
| CONFIRMED | CANCELLED | customer, admin | release, refund |
| PROCESSING | SHIPPED | admin | commit sale |
| PROCESSING | CANCELLED | admin | release, refund |
| SHIPPED | DELIVERED | admin | none |
| DELIVERED | REFUNDED | admin | none, refund |

## Endpoints

**Public:** `GET /health/` · `GET /api/categories/` · `GET /api/products/` · `GET /api/products/{id}/` ·
`/api/schema/` · `/api/docs/` · `/api/redoc/`

**Auth:** `POST /api/auth/` + `register/` · `login/` · `logout/` · `token/refresh/` · `change-password/` · `password-reset/` ·
`password-reset/confirm/` · `GET, PATCH /api/auth/me/`

**Customer (own data only)**
- `GET, POST /api/addresses/` · `GET, PATCH, DELETE /api/addresses/{id}/`
- `GET, DELETE /api/cart/` · `POST /api/cart/items/` · `PATCH, DELETE /api/cart/items/{id}/` · `POST, DELETE /api/cart/coupon/`
- `POST /api/checkout/` (Idempotency-Key)
- `GET /api/orders/` · `GET /api/orders/{id}/` · `POST /api/orders/{id}/cancel/`
- `GET, POST /api/payments/` (Idempotency-Key on POST) · `GET /api/payments/{id}/`
- `POST /api/payments/simulate/{transaction_ref}/` (only when the simulator is enabled)

**Webhook (signature, no login):** `POST /api/payments/webhook/`

**Admin (ADMIN or SUPER_ADMIN)**
- `GET /api/admin/users/` · `PATCH /api/admin/users/{id}/`
- `/api/admin/categories/` and `/api/admin/products/`: list, create, update, deactivate, reactivate, image upload
- `GET /api/admin/inventory/` · `GET .../{product_id}/movements/` · `POST .../{product_id}/adjust/`
- `/api/admin/coupons/`: list, create, update, deactivate
- `GET /api/admin/orders/` · `GET .../{id}/` · `POST .../{id}/transition/` · `GET /api/admin/orders/export/` (CSV)
- `GET /api/admin/payments/` · `POST .../{id}/refund/`
- `GET /api/admin/dashboard/`
- `GET /api/admin/reports/` + `daily-sales/` · `monthly-revenue/` · `best-sellers/` · `top-categories/` ·
  `order-status/` · `customers/{id}/purchases/`

**Pages:** React app at `/` with the admin dashboard at `/dashboard`; Django admin at `/admin/`.

## Slices, in build order

| Slice | Delivers | Requirement sections | Time |
|---|---|---|---|
| S1 | Scaffold, custom User, health, error format | 2.1 (roles), 5, 6 | 30 min |
| Early deploy | S1 running on the chosen host | 6 | 30 min |
| S2 | Auth, roles, addresses, user management | 2.1, 7 | 45 min |
| S3 | Categories, products, images, search | 2.2, 7 | 45 min |
| S4 | Inventory services, movements, concurrency | 2.3, 7 | 60 min |
| S5 | Cart, coupons, pricing | 2.4, 7 | 40 min |
| S6a | Checkout, snapshots, idempotency | 2.5, 3.1 | 60 min |
| S6b | Scenario and concurrency tests | 2.3, 2.5, 7 | 60 min |
| S7 | State machine and cancellation | 2.5, 7 | 40 min |
| S8 | Payments, webhooks, refunds, expiry | 2.3, 3.1, 7 | 75 min |
| S9 | Dashboard JSON, reports, CSV | 3.2, 3.3 | 40 min |
| S9b | React shop and dashboard | 1, 3.2 | 90 min |
| S10 + S11 (reduced) | Query-count test, indexes, Swagger, security, permission matrix | 4, 5, 7 | 45 min |
| S12 | Production Docker, Nginx, final deploy | 6 | 90 min |
| S13 | README, diagrams, audit, video | 8, 9, 10 | 105 min |

If time runs short, cut React styling and report variety first. Never cut the ten required scenarios, idempotency, webhook
de-duplication, tests, deployment, README or video.

## Changes to the slice prompts

These override the original prompts.

- **S4:** products created in S3 have no inventory row, so add a data migration that creates the missing ones. `seed_products` must
  also create inventory rows.
- **S5:** use one cart per user (unique user) instead of a cart status.
- **S6a:**
  - Add the nullable `order` foreign key and its unique constraint to `CouponRedemption`. S5 could not, because `Order` did not exist.
  - The fingerprint covers the address ids only (D35). Fill in the default billing address before computing it.
  - Before reserving, collect every problem line and report them together. Use 409 `ITEMS_UNAVAILABLE` if any product is inactive,
    otherwise 409 `INSUFFICIENT_STOCK`; `details.items` lists each product with its reason. This check only improves the
    message: the conditional UPDATE in `reserve_many` is still the guarantee.
  - Retry an order-number collision inside a savepoint (D37).
- **S7:** the admin transition endpoint offers PROCESSING, SHIPPED, DELIVERED and CANCELLED. CONFIRMED and PAYMENT_FAILED come only
  from payments (D38). REFUNDED is added in S8.
- **S8:**
  - Follow the lock order Order, then Payment, then inventory (D34), in the webhook, cancel, refund and expiry paths.
  - Payment initiation locks the order first. A second open payment is 409 `PAYMENT_IN_PROGRESS` (D36).
  - The webhook event insert uses a savepoint (D37). The webhook also checks that the amount matches.
  - The admin refund endpoint accepts DELIVERED orders, and CANCELLED or PAYMENT_FAILED orders with REFUND_PENDING.
    An order that has not shipped is cancelled instead.
  - Extra test: a cancel and a success webhook running at the same time never deadlock, and end in a valid state.
- **S9:** no Django template `/dashboard/` page; React replaces it. Revenue also excludes REFUNDED orders. In Django admin, stock
  quantities and order status are read-only, because editing them there would skip the services.
- **S10 and S11:** reduced to the query-count test, proven indexes, Swagger, throttling, secure settings and the permission matrix.
- **S12:** the Nginx image builds `frontend/` in a Node stage, serves it, and proxies `/api/`, `/admin/` and `/health/` to Django.
  Check how the chosen host can serve both from one origin.

## Prompt for S9b

```
Read CLAUDE.md, docs/plan.md and docs/decisions.md. Implement Slice S9b only: the React frontend in frontend/.

- Vite + React + React Router, plain fetch, Tailwind CSS. No other libraries unless you ask me first.
- One api.js helper: adds the access token, refreshes it once on a 401, and turns our error format into a readable message.
- Customer pages: product list (search, category filter, sort, pagination), product detail, login, register, cart (quantities and
  coupon), checkout (choose or add an address), payment (simulate success or failure), order list, order detail with status
  history and cancel.
- Admin page /dashboard: totals, low stock, recent orders and payments, daily sales, an order table with search, filter, status
  change and CSV download, and a stock adjustment form. Link to Django admin for everything else.
- Checkout and payment create one Idempotency-Key per attempt and reuse it on retry.
- The UI never calculates prices; it shows what the API returns. Hiding admin links is cosmetic; the API enforces roles.
- In development, the Vite dev server proxies /api to Django.

Verify in a browser: register, add to cart, apply a coupon, check out, pay, see CONFIRMED, cancel; then an admin ships an order.
```
