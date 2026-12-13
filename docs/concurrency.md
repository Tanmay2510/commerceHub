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
| Here | reserve, release, sell, adjust | moving a category; later: cancel, order status, payments |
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
status decides that, under a lock on the order row (Slice 7).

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
