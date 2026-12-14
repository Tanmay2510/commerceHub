# CommerceHub: requirements checklist

Source: the assignment brief. `[S4]` is the slice that delivers the line (see `docs/plan.md`).
Tick a line only when a test or a manual check proves it.

## Still open (14 December 2026)

Everything that code and documentation can do is done. What is left needs a person:
- **The video** (section 9).
- **The submission message:** video link, and the evaluator logins sent privately (section 10).
- **Keep the live site up** during the review (section 6). It is up now. It stops if a free-plan limit is reached.
- **Be able to explain everything** without notes (section 4). `docs/decisions.md` ends with the likely questions.

Done, but with a known gap: on the live site, unpaid orders do not expire yet, because the GitHub workflow that calls the job has no secrets
(section 2.3). In Docker Compose and in the tests it works.

## 1. Interfaces
- [x] Customer application: browse, search, cart, checkout, simulated payment, track orders [S9b]
- [x] Admin dashboard: products, categories, inventory, customers, orders, coupons, payments, reports [S9, S9b]
- [x] REST APIs suitable for web or mobile clients [S2-S9]
- [x] Important rules enforced on the server and in the database, not only in the UI [S2-S8]

## 2.1 Authentication and user management
- [x] Registration [S2]
- [x] Login [S2]
- [x] Logout / session handling [S2]
- [x] Profile management [S2]
- [x] Password change [S2]
- [x] Password reset [S2]
- [x] Roles: Super Admin, Admin, Customer [S1, S2]
- [x] Role permissions on every protected endpoint [S2, S11]
- [x] Customers access only their own profile, cart, addresses, payments and orders [S2, S5, S6a, S8]
- [x] Account activation and deactivation [S2]
- [x] Meaningful validation and error responses [S1, S2]

## 2.2 Products and categories
- [x] Create, update and deactivate products [S3]
- [x] Manage categories and subcategories [S3]
- [x] Images, descriptions, SKU and price [S3]
- [x] Unique SKU [S3]
- [x] Non-negative price validation [S3]
- [x] Valid category relationships [S3]
- [x] Search, filters, sorting and pagination [S3]
- [x] Order history survives product deactivation or removal [S3, S6a]

## 2.3 Inventory (critical)
- [x] Track on-hand, reserved and available stock [S4]
- [x] Every adjustment records actor, timestamp, reason and quantity change [S4]
- [x] Stock additions and removals [S4]
- [x] Low-stock thresholds [S4]
- [x] Inventory movement history [S4]
- [x] Reserve stock during checkout [S6a]
- [x] Release on eligible cancellation [S7]
- [x] Release on payment failure [S8]
- [x] Release on reservation expiry [S8]
- [x] Prevent overselling of the last unit [S4, S6b]
- [x] Concurrency strategy explained and implemented [S4, S6b]

Required inventory scenarios:
- [x] Two simultaneous purchases for the final item [S6b]
- [x] Cart quantity exceeds current stock [S6b]
- [x] Payment fails after reservation [S8]
- [x] Order cancellation releases stock exactly once [S7]
- [x] Admin adjusts stock while checkout is in progress [S6b]

## 2.4 Cart and coupons
- [x] Add, update and remove cart items [S5]
- [x] Return item details, subtotal, discounts and final total [S5]
- [x] Coupon validity dates [S5]
- [x] Coupon usage limits [S5, S6b]
- [x] Coupon minimum order value [S5]
- [x] Coupon discount rules [S5]
- [x] Prices, discounts, tax, shipping and totals recalculated on the server [S5]
- [x] Client-submitted prices and totals never trusted [S5]
- [x] Product status and stock revalidated at checkout [S6a]

## 2.5 Orders
- [x] Order created from the cart with a unique order number [S6a]
- [x] Immutable item price and name snapshots [S6a]
- [x] Billing and shipping address snapshots [S6a]
- [x] Statuses: Pending, Confirmed, Processing, Shipped, Delivered, Cancelled, Payment Failed, Refunded [S6a, S7]
- [x] Status history with who, when and why [S6a, S7]
- [x] Valid status transitions enforced [S7]

Required order scenarios:
- [x] Product price changes after purchase [S6b]
- [x] Duplicate checkout request [S6a, S6b]
- [x] One cart item becomes unavailable [S6b]
- [x] Cancellation attempted after dispatch [S7]
- [x] Server error part-way through order creation [S6b]

## 3.1 Payments
- [x] Simulated gateway: initiation [S8]
- [x] Simulated gateway: success and failure [S8]
- [x] Transaction reference [S8]
- [x] Payment history [S8]
- [x] Repeated webhooks have no duplicate payment or inventory effect [S8]
- [x] Idempotency key for checkout [S6a]
- [x] Idempotency key for payment [S8]
- [x] Payment and refund states separate from order state [S8]
- [x] Real-provider integration documented (signature verification, webhook retries) [S8]

## 3.2 Admin dashboard
- [x] Totals from the database: customers, active products, orders, revenue, pending and cancelled orders, low stock [S9]
- [x] Recent orders and transactions [S9]
- [x] Daily or monthly sales summaries [S9]
- [x] Admins manage catalogue, inventory, orders, customers, coupons and payment records [S2-S9, S9b]
- [x] Order report: search, filter, sort and paginate [S9]
- [x] Order report: CSV export [S9]
- [x] No hardcoded numbers [S9]
- [x] No sensitive data exposed to unauthorised roles [S9, S11]

## 3.3 Reporting
- [x] Daily sales [S9]
- [x] Monthly revenue [S9]
- [x] Best-selling products [S9]
- [x] Top categories [S9]
- [x] Order status distribution [S9]
- [x] Customer purchase history [S9]
- [x] ORM aggregation used; reporting indexes explained [S9]

## 4. Engineering expectations
- [x] Python: type hints, comprehensions, generator, decorator, context manager, dataclass where natural [all]
- [x] Django/DRF: service layer, serializers, permissions, justified signal and middleware choices [all]
- [x] PostgreSQL: constraints, indexes, foreign keys, transactions, locking, migrations, query plans [S3-S10]
- [x] `select_related` / `prefetch_related`; no N+1 queries [S4, S9, S10]
- [x] Product list optimised for thousands of records [S10]
- [ ] Able to explain: duplicate orders, stock concurrency, webhook idempotency, snapshots, authorisation, list speed

## 5. REST API
- [x] Authentication endpoints [S2]
- [x] Products and categories endpoints [S3]
- [x] Cart and checkout endpoints [S5, S6a]
- [x] Orders endpoints [S6a, S7]
- [x] Payments endpoints [S8]
- [x] Admin inventory endpoints [S4]
- [x] Dashboard and report endpoints [S9]
- [x] Correct HTTP methods and status codes; consistent success and error formats [S1-S9]
- [x] Object-level permissions, pagination, filtering and sorting [S2-S9]
- [x] Interactive OpenAPI / Swagger documentation [S11]
- [x] No traces, secrets or payment credentials in responses [S1, S11]

## 6. Docker and deployment
- [x] Django container [S1, S12]
- [x] PostgreSQL database [S1, S12]
- [x] Nginx or equivalent reverse proxy [S12]
- [x] Production Dockerfile and docker-compose.yml [S12]
- [x] Configuration through environment variables; safe `.env.example` only [S1, S12]
- [x] Persistent database storage and backups [S12]
- [x] Static files handled [S12]
- [x] Media files not on an ephemeral filesystem [S3, S12]
- [x] Migrations as a controlled release step [S12]
- [x] Production WSGI/ASGI server [S12]
- [x] HTTPS and secure settings [S11, S12]
- [x] Health checks for application and database [S1, S12]
- [x] Any paid plan or trial disclosed [S12]
- [ ] Publicly accessible during the review window [S12]

## 7. Automated tests
- [x] Authentication, role permissions and customer data isolation [S2]
- [x] Product/SKU validation and catalogue filtering [S3]
- [x] Cart totals, coupon validity and server-side prices [S5]
- [x] Checkout, order creation and duplicate requests [S6a, S6b]
- [x] Reservation, release and concurrent purchase [S4, S6b]
- [x] Repeated payment/webhook callbacks and cancellation [S7, S8]
- [x] Admin-only endpoints and invalid order transitions [S7, S11]
- [x] Instructions to run tests from a clean environment [S13]
- [x] Isolated test database; no production data [S1]

## 8. README
- [x] Overview, assumptions and technology choices [S13]
- [x] Architecture diagram [S13]
- [x] Database ER diagram [S13]
- [x] Local setup, Docker commands and environment-variable reference [S13]
- [x] API documentation link and representative usage [S13]
- [x] Deployment, migrations, static/media and test instructions [S13]
- [x] Decisions: concurrency, transactions, idempotency, security, query optimisation [S13]
- [x] Known limitations, trade-offs and future improvements [S13]

## 9. Video (5-8 minutes, own voice)
- [ ] Architecture, 1 min
- [ ] Key implementation, 2 min
- [ ] Hard problem with code and tests, 1-2 min
- [ ] Deployment: live app, API docs, hosting platform, 1 min
- [ ] Trade-offs, 1 min
- [ ] Link opens without requesting access; no secrets visible

## 10. Submission
- [x] GitHub URL with meaningful commit history
- [x] Live application URL
- [x] Admin dashboard URL
- [x] API base URL
- [x] Swagger / OpenAPI URL
- [x] Hosting provider name
- [x] Database hosting and persistence note
- [ ] Evaluator credentials shared privately
- [x] README, architecture diagram and ER diagram
- [x] Dockerfile, docker-compose.yml and .env.example
- [x] Test suite and instructions
- [ ] Video link
