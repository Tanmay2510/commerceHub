# Concurrency: how the last unit is sold only once

Written for someone who knows Node but not PostgreSQL. The code is in `apps/inventory/services.py`.

## Why this is a problem at all

One Node process runs one piece of JavaScript at a time, so it is easy to think "my code cannot overlap". It can: every `await` lets
another request run, and production runs several processes anyway. Django is the same, with several gunicorn workers. The only
place all requests meet is the database, so the database has to settle who gets the last unit (D2).

## What goes wrong: read, check, write

```python
item = InventoryItem.objects.get(product_id=1)      # SELECT
if item.on_hand - item.reserved >= 1:               # check in Python
    item.reserved += 1
    item.save()                                     # UPDATE ... SET reserved = 1
```

One unit left, two buyers:

| Time | Buyer A | Buyer B |
|---|---|---|
| 1 | reads on_hand 1, reserved 0 | |
| 2 | | reads on_hand 1, reserved 0 |
| 3 | 1 available, continue | 1 available, continue |
| 4 | writes reserved = 1 | |
| 5 | | writes reserved = 1 |

Both buyers were told yes. The row even looks correct (`reserved = 1`), because B overwrote A's change. This is a *lost update*.

`transaction.atomic()` alone does not help. A transaction makes the writes all-or-nothing, but two transactions can still read the
same old value. Nor does a `CHECK` constraint: `reserved = 1` is a perfectly valid value.

I tried this version against the test suite: all ten buyers in `test_ten_buyers_one_last_unit` got the last unit.

## What I do: one conditional UPDATE (D11)

```python
updated = InventoryItem.objects.filter(
    product_id=product_id, on_hand__gte=F("reserved") + qty
).update(reserved=F("reserved") + qty)
```

`F("reserved")` means "the column", not a Python value, so this is one SQL statement:

```sql
UPDATE inventory_inventoryitem
SET reserved = reserved + 1
WHERE product_id = 1 AND on_hand >= reserved + 1;
```

It returns the number of rows changed: 1 means reserved, 0 means not enough stock. The Mongo equivalent is
`updateOne({ _id, available: { $gte: qty } }, { $inc: { available: -qty } })` followed by checking `modifiedCount`.

### Why it is safe under READ COMMITTED

READ COMMITTED is PostgreSQL's default isolation level: each statement sees the data that was committed when it started. Two
buyers, one unit:

1. A's UPDATE finds the row, locks it and sets `reserved = 1`. A has not committed yet.
2. B's UPDATE finds the same row. It is locked, so B **waits**.
3. A commits, and the lock is released.
4. B does not continue with the old values. PostgreSQL reads the **newest** version of the row and **checks the WHERE again**:
   `1 >= 1 + 1` is false.
5. B changes 0 rows, and the service raises `INSUFFICIENT_STOCK`.

If A rolls back in step 3, the row is unchanged, B's condition is true, and B gets the unit.

### How long the lock lasts

There is no gap between the check and the change. The row lock itself stays until the **transaction** ends, though, not just the
statement. If checkout reserves stock and then does more work, other buyers of that product wait for it. So transactions are kept short
and never call an outside service, such as a payment provider, while they are open.

## When `select_for_update()` is the better tool

A conditional UPDATE works when the rule fits in a WHERE clause and one statement does the job. Sometimes the current state has to be
read first, and Python decides what happens next:

```python
with transaction.atomic():
    order = Order.objects.select_for_update().get(pk=order_id)   # others wait here
    if order.status == ...:                                      # still true until we commit
        ...
```

`SELECT ... FOR UPDATE` locks the row while reading it, so nobody can change it before this transaction ends.

| | Conditional UPDATE | `select_for_update()` |
|---|---|---|
| Use when | The rule is a simple condition on one row | Several steps depend on what was read |
| Here | reserve, release, sell, adjust | moving a category, changing an order's status, payments and refunds |
| Queries | 1 | at least 2 |
| Easy to get wrong | Forgetting to check the number of rows | Using data that was read before the lock |

## Lock ordering: avoiding deadlocks

Cart 1 holds a lamp and a bulb. Cart 2 holds the same two, the other way round:

| Time | Cart 1 | Cart 2 |
|---|---|---|
| 1 | locks lamp | locks bulb |
| 2 | waits for bulb | waits for lamp |

Neither can ever continue. PostgreSQL notices after about a second and kills one transaction, so a random customer gets an error.

A deadlock needs a circle of waiting. `reserve_many` always works in **ascending product id** (D12), so both carts lock the lamp first
and the second cart simply waits. Across tables the order is always Order, then Payment, then inventory rows (D34).

With the sorting removed, `test_carts_with_the_same_items_in_opposite_order_do_not_deadlock` failed in all three runs.

## All or nothing

`reserve_many` runs in one `transaction.atomic()`. If the third line has no stock, the exception rolls back the first two, along
with their ledger lines. Inside a bigger transaction, such as checkout, a nested `atomic()` is a *savepoint*: it can be undone alone.

## Exactly once

A cancel can arrive twice. The counters alone would not notice: if another order also has units reserved, a second release would
quietly give *that* order's units away. So every reserve, release and sale writes a `StockMovement` with a reference such as `order:12`,
and a partial unique constraint allows each combination of item, type and reference once. The second insert fails, and the counter
change made just before it is rolled back with it.

This does not check that `order:12` reserved as many units as it now releases, or that it is not both released and sold. The order's
status decides that, under a lock on the order row: `transition()` in `apps/orders/state_machine.py`.

Two cancels of the same order at the same moment:

1. A locks the order row, reads PENDING, sets CANCELLED, releases the stock and commits.
2. B was waiting for the lock. It now reads CANCELLED. No move out of CANCELLED is allowed, so B gets a 409 and touches nothing.

So there are two guards. The status, read under the lock, gives the clear answer. The unique constraint still holds if the first one
has a bug. Only the status guard stops an order from being both cancelled and shipped, because a RELEASE and a SALE are different rows.

## The last line of defence: constraints

| Constraint | Blocks |
|---|---|
| `inventory_on_hand_not_negative` | on_hand below 0 |
| `inventory_reserved_not_negative` | reserved below 0 |
| `inventory_reserved_within_on_hand` | promising more than exists |
| `movement_once_per_reference` | the same reserve, release or sale twice |

The services give the good error messages. The constraints also hold for code that skips the services: a shell session, a script, a
future bug. They cannot catch everything, as the lost update above shows, so both layers are needed (D9).

## The tests

In `apps/inventory/tests/test_concurrency.py`, real threads use separate database connections and are released together by a `Barrier`:

- ten buyers and one last unit: exactly one succeeds
- an admin removes stock while customers reserve: `reserved` never exceeds `on_hand`, and the counters match the ledger
- carts with the same items in opposite order: no deadlock
- the same release twice at once: it happens once

They use `@pytest.mark.django_db(transaction=True)`, because a normal test wraps everything in one transaction that other connections
cannot see. They need PostgreSQL; SQLite has no row locks (D4).

## How the tests prove it

The checkout scenarios from the brief are in `apps/orders/tests/test_checkout_scenarios.py`.

Starting threads at the same moment is not enough. One thread can simply finish before the other begins, and then the test passes
without ever reaching the dangerous moment. So where the order of events matters, the test **forces** it:

| Test | What is forced | What it proves |
|---|---|---|
| `test_two_simultaneous_purchases_for_last_unit` | A `Barrier` after the friendly stock check: both buyers have been told "1 available" before either reserves | Only the conditional UPDATE stops the second buyer |
| `test_coupon_usage_limit_under_concurrency` | A `Barrier` after the coupon check: both customers have been told the coupon is fine | The same for the last coupon use |
| `test_admin_removes_stock_between_the_check_and_the_reservation` | An admin's change is committed exactly between the two steps | An old check is never trusted |
| `test_admin_removes_stock_after_the_reservation_but_before_commit` | The admin starts while the reservation is not committed yet | The admin waits for the row lock, then is refused |
| `test_duplicate_checkout_concurrently` | Five threads released together | The cart lock: one order, four replays |
| `test_admin_adjust_during_checkout` | Four threads released together, wanting more than exists | Whatever the order, the counters stay valid and match the ledger |

Order status changes are tested the same way, in `apps/orders/tests/test_cancellation.py`:

| Test | What is forced | What it proves |
|---|---|---|
| `test_two_concurrent_cancels_release_stock_once` | A `Barrier` after both requests have read PENDING | One release, and the loser gets `INVALID_TRANSITION` |
| `test_cancel_and_ship_at_the_same_moment` | The same, with one admin cancelling and one shipping | The units are released or sold, never both |

Payments are tested the same way, in `apps/payments/tests/`:

| Test | What is forced | What it proves |
|---|---|---|
| `test_same_webhook_from_concurrent_threads` | A `Barrier` after all five have checked the signature | The unique `event_id`: one is processed, four are duplicates |
| `test_success_and_failure_events_at_the_same_moment` | A `Barrier` after both have found the payment | The locks: the second event sees a finished payment |
| `test_cancel_and_success_webhook_at_the_same_moment` | Two threads released together | No deadlock, one release, and the money goes back |
| `test_every_path_locks_the_order_before_the_payment` | Nothing: it reads the locks from the SQL | The lock order (D34), without needing unlucky timing |
| `test_two_expiry_runs_at_the_same_moment` | A `Barrier` after both have listed the order | One of them cancels it |
| `test_an_order_paid_after_the_list_was_made_is_not_cancelled` | The payment arrives between listing and locking | An old list is never trusted |

Any exception that is not a clean refusal, such as a deadlock or a broken constraint, fails the test.

### Checking the tests themselves

A concurrency test that cannot fail proves nothing, so I removed each safeguard in a copy of the code and ran the tests:

| Removed | Result |
|---|---|
| The stock condition in `reserve` (read first, then write) | `test_two_simultaneous_purchases_for_last_unit` fails |
| The stock condition in `adjust_stock` | `test_admin_removes_stock_after_the_reservation_but_before_commit` fails |
| The limit condition on the coupon | `test_coupon_usage_limit_under_concurrency` fails |
| `@transaction.atomic` on checkout | All three `test_server_error_midway_rolls_back` cases fail |
| The cart lock | `test_duplicate_checkout_concurrently` fails, 5 runs out of 5. The unique constraint still prevented a second order |
| `select_for_update()` in `transition` | Both tests in `test_cancellation.py` above fail, 3 runs out of 3. The loser got as far as the stock change and was stopped there |
| The unique `event_id` (a random one is stored) | Both `test_same_webhook_...` tests fail |
| Both locks in the webhook | The two "same moment" tests and the lock-order test fail |
| Order before payment in the webhook (locked the other way round) | The lock-order test and the cancel test for a paid order fail |
| `skip_locked` in the expiry command | `test_an_order_that_is_being_worked_on_is_skipped` fails |
| The second look under the lock in the expiry command | `test_an_order_paid_after_the_list_was_made_is_not_cancelled` fails |
| The order lock when starting a payment | `test_same_initiation_from_concurrent_threads_creates_one_payment` fails |
| The savepoint around the webhook event | **Nothing fails.** The handler runs no query after a duplicate, so it does not need it today. It protects later changes (D37) |

The payment rows were each tried once, not several times.

The cart lock was instructive. Removing only `select_for_update()` changed nothing, because `lock_cart` also updates `updated_at`, and every
UPDATE locks its row too. `select_for_update()` still matters: it takes the lock **before** reading, so the coupon on the cart cannot be
out of date.
