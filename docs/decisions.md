# CommerceHub — engineering decisions

Every decision behind the project, with its reason. Before the live round, read each one and be able to say it in your own words. If you disagree with one, change it
(and the code) rather than defend something you do not believe.

Each entry: **Decision** · **Why** · **Rejected alternative** · **Trade-off** · **Say it like this**.
Nothing is left to decide. Every entry was compared with the code on 14 December 2026 (Slice 13).

---

## A. Architecture

### D1. One Django project, one app per domain, business logic in `services.py`
- Why: views stay thin and each rule lives in one testable function. Transactions and locks are visible in one place.
- Rejected: fat views or fat models/serializers (rules scatter and get duplicated); microservices (no need at this size).
- Trade-off: one extra layer of indirection to read.
- Say it: "Views parse and authorise, services decide, the database enforces."

### D2. PostgreSQL is the only datastore. No Redis, Celery or message queue.
- Why: every guarantee the brief asks for (no overselling, exactly-once, idempotency) can be a transaction, a row lock or a
  unique constraint. Fewer moving parts to deploy and explain.
- Rejected: Redis locks or a queue for stock and expiry (another system that can disagree with the database).
- Trade-off: no background workers, so reservation expiry is a management command run by a scheduler. At larger scale I would
  move it to a proper job runner.
- Say it: "The database is the source of truth, so I let it be the lock manager too."

### D3. One error format, raised through `DomainError` subclasses
- Why: clients get `{"error": {"code", "message", "details"}}` for every failure. Services never build a response: they raise an error
  class, and the only thing about HTTP in that class is its status code.
- Rejected: hand-built `Response(...)` in each view (inconsistent, easy to leak a trace).
- Say it: "Services raise domain errors; one handler turns them into the response."

### D4. Tests run on PostgreSQL, never SQLite
- Why: row locks, partial unique indexes and check constraints behave differently or do not exist in SQLite, so a green SQLite
  suite would prove nothing about concurrency.
- Trade-off: tests need the db container, so they run slower.

## B. Data modelling

### D5. Money is `Decimal` with one `ROUND_HALF_UP` helper. The server computes every price.
- Why: floats cannot represent 0.1 exactly. Anything sent by the client (price, total) is ignored.
- Say it: "The client can ask for items; it can never tell me what they cost."

### D6. Orders store snapshots (item name, SKU, unit price, addresses, coupon code)
- Why: history must not change when a product is repriced or an address is edited. Required by the brief.
- Rejected: joining order items to the live product price.
- Trade-off: some duplicated data, which is the point.

### D7. Products and categories are deactivated, never hard-deleted; foreign keys use `PROTECT`
- Why: orders reference products. A delete would either orphan history or silently cascade it away.

### D8. Role is a field on a custom user (SUPER_ADMIN, ADMIN, CUSTOMER), email is the login
- Why: three fixed roles do not justify Django Groups and permissions. A custom user model must exist before the first migration.
- Trade-off: less flexible if roles multiply. Then I would move to groups or permissions.

### D9. Database constraints back up every rule that matters
- `on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`, price >= 0, quantity > 0, unique SKU (case-insensitive),
  unique (user, idempotency_key), one SUCCEEDED and one INITIATED payment per order, unique webhook event id, one RESERVE, RELEASE
  and SALE per order and product.
- Why: validation in Python can be bypassed by a race, a bug or a shell. The constraint cannot.
- Say it: "Python validation gives good error messages; the constraint gives the guarantee."

## C. Inventory and concurrency

### D10. Stock model: `available = on_hand - reserved`. Reserve at checkout, hold through payment, commit the sale at SHIPPED
- Why: the overselling window is closed the moment the order is placed. Cancel, payment failure and expiry all do the same
  thing (release) in every state before shipping, so there is one rule to test.
- Rejected: decrement at order creation (cancel and "sold" get mixed up); decrement at payment success (two buyers can both
  reach payment for the last unit).
- Trade-off: unpaid orders hold stock until the TTL expires. That is why expiry exists.
- Say it: "Reserved means promised; on_hand only drops when it physically leaves."

### D11. Reserve with one conditional UPDATE, not read-then-write
- `UPDATE ... SET reserved = reserved + :qty WHERE product_id = :id AND on_hand >= reserved + :qty`, then check rows updated.
- Why: it is one atomic statement. Under READ COMMITTED a second writer waits for the row lock, then re-evaluates the WHERE
  against the new value, so only one buyer gets the last unit. There is no gap between the check and the change. The row lock
  itself lasts until the transaction ends, so transactions that reserve stock are kept short.
- Rejected: `SERIALIZABLE` everywhere (retries needed on serialisation failures); an optimistic version column (retry loop for a
  hot row); Redis lock (second source of truth).
- Where I still use `select_for_update()`: read-modify-write cases such as cancel, state transitions, payment and webhook
  handling, where I must read the current state before deciding.

### D12. Multi-item operations touch rows in ascending id order, all-or-nothing
- Why: two checkouts with items A,B and B,A would otherwise deadlock. A failed line rolls the whole transaction back, so a
  partial reservation can never leak.

### D13. `StockMovement` is an append-only ledger with actor, reason, delta, time and a reference such as `order:12`
- Why: the brief wants every adjustment audited. It also lets me reconstruct on_hand and reserved and find any bug.
- Exactly-once: a partial unique constraint on (item, movement_type, reference) for RESERVE, RELEASE and SALE means a second
  release for the same order is rejected by the database even if the status guard has a bug.
- Rejected: only updating counters (no audit, nothing to check against).

### D14. The inventory row is created in the product service, not in a signal
- Why: explicit beats implicit. A signal does not fire for `bulk_create` or `update`, and it hides a write inside a `save()`.
- Say it: "Signals are fine for decoupled side effects. This is a required part of creating a product, so it is a function call."

## D. Checkout and orders

### D15. Idempotency: required `Idempotency-Key` header, unique (user, key) on the order, plus a request fingerprint
- Replay with the same key returns 200 and the same order. Same key with a different payload is 422. Missing key is 400.
- The user's cart row is locked first, so two simultaneous duplicates queue up instead of racing. The second then finds the
  order and returns it.
- Rejected: a separate IdempotencyKey table (more general, for example for non-order endpoints, but one more table and more code,
  compared in `docs/idempotency.md`); Redis (extra dependency); disabling the button in the UI (not a guarantee).

### D16. Checkout is one transaction in a fixed order
- Lock cart, check for an existing order, validate, reprice from current data, count the coupon use, create the order with its items,
  reserve stock, write the history, clear the cart.
- Why: the order exists before reservation so the RESERVE movement can reference it. Any failure rolls everything back, including
  coupon usage, which gives "server error part-way through order creation leaves nothing behind".

### D17. Coupon usage limit is enforced by a conditional UPDATE
- Same idea as D11: `times_used = times_used + 1 WHERE times_used < usage_limit`.

### D18. Order status changes only through one `transition()` function backed by a transition table
- Why: the allowed moves are data, so one parametrised test can check every status pair. Side effects (release, commit sale,
  refund) and the history row are in the same transaction as the status change, so they can not drift apart.
- Customers may cancel only PENDING or CONFIRMED. After dispatch, cancellation is refused with 409.
- Say it: "No code anywhere sets `order.status` directly."

### D19. Order status, payment status and refund status are separate fields
- Why: a cancelled order can have a paid payment with a refund pending. One status field cannot say that.

## E. Payments

### D20. Simulated gateway that talks to the real webhook handler
- The simulate endpoint signs a body and calls the same handler a real provider would. It exists only when
  `ENABLE_PAYMENT_SIMULATOR` is on, and is off in production unless I deliberately enable it for the demo.
- Why: the handler logic (signature, dedupe, state change) is what matters, and it is the part that gets tested.

### D21. Webhooks are verified, deduplicated and locked
- HMAC-SHA256 over the raw body, compared with `hmac.compare_digest`. The `WebhookEvent` row with a unique `event_id` is
  inserted inside the transaction. An integrity error means duplicate, and the handler answers 200 and does nothing.
  The Order row, then the Payment row, is locked (D34) and only INITIATED can change state.
- Why: providers deliver at least once and out of order, so the handler must be safe to run many times.
- Rejected: trusting the client's redirect as proof of payment; checking a body that was re-serialised after parsing.

### D22. Late success for an already cancelled or expired order marks the payment for refund, and does not resurrect the order
- Why: the stock was released and may be sold. Reviving the order could oversell. Assumption recorded in `assumptions.md`.

### D23. Reservation expiry is a management command with a TTL setting, run by a scheduler
- Finds old PENDING orders with no successful payment, locks each with `skip_locked`, cancels through the state machine.
- Safe to run twice or at the same time as another run.
- Trade-off: needs something to call it (platform cron or scheduler). With a queue and workers I would use delayed jobs.
  In Compose a small `scheduler` service calls it every 5 minutes. For the live demo there is a GitHub Actions workflow that runs every
  30 minutes (D41). **It is not switched on yet,** because its secrets are not set. Until then, unpaid orders there keep their stock.

## F. Reporting and performance

### D24. Reports are database aggregations (`Sum`, `Count`, `TruncDate`, `TruncMonth`), never Python loops
- Revenue = grand total of orders with a SUCCEEDED payment, excluding CANCELLED and REFUNDED orders. A refunded
  order keeps its SUCCEEDED payment, so it must be excluded explicitly. State the exact definition in the README.
- Indexes are added only for queries that need them, each with `EXPLAIN ANALYZE` before and after in `docs/indexes.md`.

### D25. CSV export streams through a generator and `iterator()`
- Why: memory stays flat for any number of orders. Text cells starting with `=`, `+`, `-`, `@`, a tab or a carriage return are
  neutralised against spreadsheet formula injection.

### D26. Product list is optimised with `select_related`, annotated `available`, a limited image prefetch and tested query counts
- Decided in Slice 10: page-number (offset) pagination with at most 100 rows per page. The shop shows totals and page numbers, and the
  last page of 5,000 products takes about 20 ms. With 100,000 products, skipping 99,000 rows took 490 ms against 0.2 ms with a
  cursor, so that is when I would switch. Numbers and plans are in `docs/performance.md`.
- One index per sort order. The first page's query went from 19.6 ms to 0.4 ms. A constant query count under
  `django_assert_max_num_queries` is the regression guard.

## G. Security and operations

### D27. Other users' objects return 404, not 403
- Why: 403 confirms the object exists. Object-level permission is checked in the queryset, so a customer can never even load it.

### D28. JWT with short-lived access tokens and blacklisted refresh tokens
- Rejected: server sessions (fine, but the brief is an API for several clients, including a possible mobile app).
- Trade-off: an access token cannot be revoked before it expires, so it lives only 15 minutes. A refresh token lives 7 days, and logout
  blacklists it. A deactivated user is locked out at once, because the user is loaded from the database on every request.

### D29. Migrations run as a controlled release step, not at web start
- Why: with several web workers or replicas, every start would race to migrate. The brief requires this explicitly.
- In Compose: the one-off service `migrate`, which `web` waits for. Live: a step in the GitHub Actions workflow `Release`, because
  Vercel has no release command (D41). The first releases were done by hand in the same order (migrate, then deploy), because the
  workflow's secrets are not set yet.

### D30. Nginx in front of gunicorn in Compose. On a managed platform the platform's edge does most of that job
- Why: the brief asks for a reverse proxy "where appropriate". State exactly what Nginx does (static files, proxying, headers)
  and what the platform does instead (TLS, routing).
- On the live demo Nginx still serves React, and Vercel does the rest (D41, table in `docs/deployment.md`).

### D31. Uploaded images go to S3-compatible storage in production; local disk only in development
- Why: container filesystems on most platforms are ephemeral, and uploads would vanish on redeploy.
- Live: a private bucket at Neon. The API hands out signed links that expire after one hour.

### D32. Containers run as a non-root user from a multi-stage image. Secrets only via environment variables
- `.env.example` has placeholders only. Evaluator credentials are shared privately and are not in the repo.

## H. Deliberately not done (say these as limitations, not as gaps)
- Real payment provider: simulated, with the real integration documented in `docs/payments.md`.
- Real email delivery: console backend, since no mail provider is wired.
- Full-text or fuzzy search: search finds exact pieces of text, with indexes to make that fast (D40). No ranking, no typo correction.
- Caching and rate-limit storage: none beyond DRF throttling defaults. At scale I would add Redis.
- The optional Flutter bonus.

## I. What I would change at much larger scale (use this in the video's trade-offs minute)
- Run reservation expiry as delayed jobs on a queue, not a periodic command.
- Switch large lists to cursor pagination and add read replicas or caching for reports.
- Move reports to pre-aggregated tables or a read replica, not live queries.
- Put the payment webhook behind a queue, acknowledge fast, and process asynchronously.
- Hot rows (a viral product) become a bottleneck for the single-row UPDATE; consider sharded stock counters.

## J. Added during planning

### D33. React + Vite frontend in `frontend/`, served from the same origin as the API
- Why: the brief requires a customer application as well as an admin dashboard. React is the frontend I already know, so my
  learning time goes to Django. One origin means no CORS setup between the app and the API.
- Rejected: Django templates (one build less, but two styles of client); a separate frontend host (CORS, a second deploy).
- Trade-off: a Node build step in the Docker image.
- Say it: "React is just one client of the API. Every rule is enforced on the server, so a mobile app could replace it."

### D34. One global lock order: Order, then Payment, then inventory rows by ascending product id
- Why: a cancel locks the order and then the payment to refund it. If the webhook locked the payment first and then the order,
  the two could wait for each other forever. The webhook therefore reads the payment without a lock to find its order,
  locks the order, locks the payment, and only then checks the state.
- Rejected: relying on Postgres to detect the deadlock and kill one transaction (a random request fails).
- Trade-off: every new code path must follow the order.
- Say it: "Deadlocks need a cycle. If everyone locks in the same order, there is no cycle."

### D35. The checkout fingerprint covers only what the client sent (address ids), never the cart contents
- Why: a successful checkout empties the cart. If the fingerprint included the cart, an honest retry would look different from
  the original request and get a 422 instead of its order.
- Rejected: hashing the cart lines.
- Trade-off: reusing an old key after refilling the cart returns the old order. The client must make a new key per purchase.
- Say it: "The key identifies the attempt; the fingerprint only catches a key reused for a different request."

### D36. At most one INITIATED payment per order, by partial unique constraint
- Why: two open payments could both succeed. The second would break the one-SUCCEEDED constraint inside the webhook, and the
  customer would have paid twice.
- Rejected: allowing several and refunding the extras (more states, more to test).
- Trade-off: a second initiation with a different key gets 409 until the first one finishes.
- Say it: "It is easier to prevent a double payment than to clean one up."

### D37. Inserts that are expected to collide run in a nested `atomic()` block
- Why: in Postgres an IntegrityError aborts the whole transaction, so every later query fails. A nested `atomic()` is a
  savepoint: only the failed insert is undone. Used for the duplicate webhook event and the order-number retry.
- Rejected: check-then-insert (a race between the check and the insert).
- Trade-off: one extra savepoint per insert.
- Say it: "I let the unique constraint decide, and a savepoint lets me survive the answer."

### D38. Only payment results move an order to CONFIRMED or PAYMENT_FAILED
- Why: if an admin could confirm by hand, an unpaid order could be shipped. The transition table allows the move, but the admin
  endpoint does not offer those two targets.
- Rejected: trusting admins to check the payment first.
- Trade-off: no offline or cash payments.
- Say it: "CONFIRMED means paid, with no exceptions."

### D39. Tailwind CSS for frontend styling, without a component library
- Why: styles sit next to the markup, so pages are quick to build and there are no separate CSS files to keep in step. The brief
  puts correctness ahead of visual polish, so styling should take little time.
- Rejected: plain CSS (more files and naming to manage); a component library (more code I did not write and would have to explain).
- Trade-off: long class lists in the JSX, and one more build dependency.
- Say it: "Tailwind keeps styling cheap, so the effort goes into the backend."

### D40. Product search uses trigram indexes (the `pg_trgm` extension)
- Why: search looks for text in the middle of the name, SKU and description, which a normal index cannot help with. Counting the
  matches of "lamp" in 5,000 products went from 23 ms to 1 ms. The search code and its results did not change.
- Rejected: reading the whole table each time (grows with the catalogue); PostgreSQL full-text search (matches whole words, so part
  of a SKU would not be found); a search engine such as Elasticsearch (a second datastore to keep in step, D2).
- Trade-off: three more indexes to update on every product edit, and the host must allow the extension. Searches of one or two letters
  still read the whole table.
- Say it: "The index stores every three-letter piece of the text, so the database can look up the middle of a word."

### D41. The live demo runs on Vercel, with Neon for PostgreSQL and images, and GitHub Actions for releases and the expiry job
- Why: it costs nothing and runs the same two Docker images as Docker Compose, on one address. Vercel's free plan has no database, no
  migration step and only daily jobs, so the other two fill those gaps. In the `Release` workflow, the tests and the migration must
  succeed before anything goes live.
- State on 14 December 2026: Vercel and Neon are live. The two workflows exist but are waiting for their secrets (D23, D29).
- Rejected: Render's free plan (a minute to wake up, a database that expires after 30 days, no private traffic between free services, and it
  would need Neon and GitHub Actions too); Railway Hobby (simpler, everything in one place, but $5 a month); Django serving React (the
  live setup would differ from Compose).
- Trade-off: three accounts, containers on Vercel are a beta feature, the first visit after a quiet time is slow, uploads stop at 4.5 MB, and
  an unpaid order can hold its stock up to about an hour instead of 35 minutes.
- Say it: "The images are ordinary Docker, so the host is replaceable. Only vercel.json and two workflows know about it."

---

## Template for a new decision (Claude Code appends these during each slice)
```
### D<n>. <one-line decision>
- Why:
- Rejected:
- Trade-off:
- Say it:
```

## Questions to expect about these decisions
1. Why a conditional UPDATE and not `select_for_update` for reserve? What does each cost?
2. What exactly happens if two requests reserve the last unit at the same moment, step by step, at READ COMMITTED?
3. Why hold stock until SHIPPED and not decrement at payment?
4. What stops a second release when cancel is called twice at once? (status guard, row lock, partial unique constraint)
5. Why lock the cart row? What if I remove that line?
6. Why return the same order with 200 instead of an error on a duplicate checkout?
7. What if the webhook arrives before your code has stored the payment? What if it arrives after the order is cancelled?
8. Why not SQLite for tests? Why not signals for inventory creation?
9. What would you change at 100x scale?
